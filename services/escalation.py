"""Escalation rules. No background jobs needed: the checks run whenever someone opens the app.

Rules (limits come from config.py), each fires ONCE per complaint so nobody gets spammed:
  1. Unassigned  - complaint still waiting for an admin to assign it     -> alert admins
  2. No response - assigned worker has not accepted/rejected in time      -> alert admins + remind worker
  3. Overdue     - past its due time and not completed                    -> alert admins + worker
  4. Escalated   - overdue by more than half its normal time limit        -> priority raised one level + alert
"""
from datetime import datetime

from config import (ESCALATE_AFTER_OVERDUE_FRACTION, PRIORITIES, SLA_HOURS, UNASSIGNED_ALERT_MIN,
                    WORKER_RESPONSE_MIN)
from database.db import log_activity, query, query_one
from services import complaints as cs
from services.notifications import notify, notify_admins

FMT = "%Y-%m-%d %H:%M:%S"


def _parse(ts: str) -> datetime:
    return datetime.strptime(ts, FMT)


def _already(action: str, complaint_id: int, detail: str = None) -> bool:
    sql = "SELECT id FROM activity_logs WHERE action = ? AND entity = 'complaint' AND entity_id = ?"
    params = [action, complaint_id]
    if detail is not None:
        sql += " AND details = ?"
        params.append(detail)
    return query_one(sql, tuple(params)) is not None


def _live_assignment(complaint_id: int):
    return query_one(
        """SELECT a.id, a.status, a.created_at, u.id AS worker_user_id, u.full_name AS worker_name
           FROM assignments a JOIN workers w ON w.id = a.worker_id JOIN users u ON u.id = w.user_id
           WHERE a.complaint_id = ? AND a.status IN ('pending','accepted') ORDER BY a.id DESC LIMIT 1""",
        (complaint_id,))


def _next_priority(priority: str) -> str:
    i = PRIORITIES.index(priority) if priority in PRIORITIES else 2
    return PRIORITIES[max(i - 1, 0)]  # PRIORITIES is ordered Critical..Low, so index-1 = more urgent


def run_checks(now: datetime = None) -> list[str]:
    """Evaluate all open complaints. Returns descriptions of the NEW events (also saved as alerts)."""
    now = now or datetime.now()
    events = []
    open_complaints = query("SELECT * FROM complaints WHERE status NOT IN ('Completed','Rejected')")
    for c in open_complaints:
        cid, code, prio = c["id"], c["complaint_code"], c["priority"]
        age_min = (now - _parse(c["created_at"])).total_seconds() / 60
        live = _live_assignment(cid)

        # 1. unassigned
        if live is None and c["status"] == "Submitted" and age_min > UNASSIGNED_ALERT_MIN.get(prio, 240) \
                and not _already("escalation_unassigned", cid):
            msg = f"{code} ({prio}) has been waiting {int(age_min)} min for assignment."
            notify_admins(msg, cid)
            log_activity(None, "escalation_unassigned", "complaint", cid, msg)
            events.append(msg)

        # 2. worker has not responded
        if live and live["status"] == "pending":
            waited = (now - _parse(live["created_at"])).total_seconds() / 60
            if waited > WORKER_RESPONSE_MIN.get(prio, 180) and not _already("escalation_noresponse", cid, f"assignment {live['id']}"):
                msg = f"{live['worker_name']} has not responded to {code} ({prio}) for {int(waited)} min."
                notify_admins(msg, cid)
                notify(live["worker_user_id"], f"Reminder: please accept or reject {code} ({prio} priority).", cid)
                log_activity(None, "escalation_noresponse", "complaint", cid, f"assignment {live['id']}")
                events.append(msg)

        # 3 + 4. overdue / escalated
        if c["due_at"]:
            overdue_h = (now - _parse(c["due_at"])).total_seconds() / 3600
            if overdue_h > 0 and not _already("escalation_overdue", cid):
                msg = f"{code} ({prio}) is overdue."
                notify_admins(msg, cid)
                if live:
                    notify(live["worker_user_id"], f"{code} is overdue. Please update or complete it.", cid)
                log_activity(None, "escalation_overdue", "complaint", cid, msg)
                events.append(msg)
            limit_h = SLA_HOURS.get(prio, 72)
            if overdue_h > limit_h * ESCALATE_AFTER_OVERDUE_FRACTION and not _already("escalation_escalated", cid):
                new_p = _next_priority(prio)
                log_activity(None, "escalation_escalated", "complaint", cid, f"{prio} -> {new_p}")
                if new_p != prio:
                    cs.set_priority(cid, new_p, None, "Auto-escalation: badly overdue")
                msg = f"{code} escalated: priority {prio} -> {new_p} (badly overdue)." if new_p != prio \
                    else f"{code} is badly overdue and already Critical. Immediate attention needed."
                notify_admins(msg, cid)
                events.append(msg)
    return events


def attention_items(now: datetime = None) -> list[dict]:
    """Live list for the admin dashboard: complaints that need a human right now, with the reasons."""
    now = now or datetime.now()
    items = []
    for c in query("""SELECT c.*, d.name AS department_name FROM complaints c
                      LEFT JOIN departments d ON d.id = c.department_id
                      WHERE c.status NOT IN ('Completed','Rejected')"""):
        reasons = []
        live = _live_assignment(c["id"])
        if c["due_at"] and now > _parse(c["due_at"]):
            hours = int((now - _parse(c["due_at"])).total_seconds() / 3600)
            reasons.append(f"Overdue by {hours} h" if hours else "Overdue")
        if live is None and c["status"] == "Submitted":
            reasons.append("Not assigned")
        if live and live["status"] == "pending":
            reasons.append(f"Waiting for {live['worker_name']} to respond")
        if c["status"] == "Needs Inspection":
            reasons.append("Inspection requested")
        if reasons:
            items.append({"complaint": c, "reasons": reasons})
    rank = {p: i for i, p in enumerate(PRIORITIES)}
    items.sort(key=lambda x: (rank.get(x["complaint"]["priority"], 9), x["complaint"]["created_at"]))
    return items
