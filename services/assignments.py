"""Workers' workload and assigning complaints to workers."""
import json

from database.db import execute, log_activity, query, query_one
from services import complaints as cs
from services.notifications import notify

# Subquery: how many open tasks does each worker currently have?
ACTIVE_TASKS_SQL = """(SELECT COUNT(*) FROM assignments a JOIN complaints c ON c.id = a.complaint_id
        WHERE a.worker_id = w.id AND a.status IN ('pending','accepted') AND c.status != 'Completed')"""


def list_workers(only_active_accounts: bool = True) -> list[dict]:
    sql = f"""SELECT w.id AS worker_id, w.user_id, u.full_name, u.email, u.is_active,
                     d.name AS department_name, w.department_id, w.skills, w.assigned_building,
                     w.is_available, w.max_active_tasks, {ACTIVE_TASKS_SQL} AS active_tasks
              FROM workers w JOIN users u ON u.id = w.user_id
              JOIN departments d ON d.id = w.department_id"""
    if only_active_accounts:
        sql += " WHERE u.is_active = 1"
    return query(sql + " ORDER BY d.name, u.full_name")


def current_assignment(complaint_id: int):
    """The latest assignment that is still live (pending / accepted / completed)."""
    return query_one(
        """SELECT a.*, u.full_name AS worker_name, d.name AS department_name
           FROM assignments a JOIN workers w ON w.id = a.worker_id
           JOIN users u ON u.id = w.user_id JOIN departments d ON d.id = w.department_id
           WHERE a.complaint_id = ? AND a.status IN ('pending','accepted','completed')
           ORDER BY a.id DESC LIMIT 1""",
        (complaint_id,),
    )


def assignment_history(complaint_id: int) -> list[dict]:
    return query(
        """SELECT a.*, u.full_name AS worker_name
           FROM assignments a JOIN workers w ON w.id = a.worker_id JOIN users u ON u.id = w.user_id
           WHERE a.complaint_id = ? ORDER BY a.id""",
        (complaint_id,),
    )


def assign_worker(complaint_id: int, worker_id: int, admin_user_id: int,
                  ai_recommended: bool = False, score_breakdown: dict = None):
    """Assign (or reassign) a complaint. Old assignments are kept as history, marked 'reassigned'.
    Returns (True, message) or (False, error)."""
    complaint = query_one("SELECT * FROM complaints WHERE id = ?", (complaint_id,))
    worker = query_one(
        """SELECT w.*, u.full_name, u.id AS uid FROM workers w JOIN users u ON u.id = w.user_id
           WHERE w.id = ? AND u.is_active = 1""", (worker_id,))
    if not complaint or not worker:
        return False, "Complaint or worker not found."
    if complaint["status"] == "Completed":
        return False, "This complaint is already completed."

    execute("UPDATE assignments SET status = 'reassigned' WHERE complaint_id = ? AND status IN ('pending','accepted')",
            (complaint_id,))
    execute(
        """INSERT INTO assignments (complaint_id, worker_id, assigned_by, status, score_breakdown,
                                    ai_recommended, is_override) VALUES (?,?,?,?,?,?,?)""",
        (complaint_id, worker_id, admin_user_id, "pending",
         json.dumps(score_breakdown) if score_breakdown else None,
         1 if ai_recommended else 0, 0 if ai_recommended else 1),
    )
    if complaint["department_id"] != worker["department_id"]:
        cs.set_department(complaint_id, worker["department_id"], admin_user_id)

    cs.change_status(complaint_id, "Assigned", admin_user_id,
                     f"Assigned to {worker['full_name']}", notify_resident=False)
    log_activity(admin_user_id, "worker_assigned", "complaint", complaint_id,
                 f"{worker['full_name']} ({'AI recommendation' if ai_recommended else 'manual choice'})")

    code = complaint["complaint_code"]
    notify(worker["uid"], f"New task assigned: {code} ({complaint['priority']} priority).", complaint_id)
    resident = query_one("SELECT user_id FROM residents WHERE id = ?", (complaint["resident_id"],))
    dept = query_one("SELECT name FROM departments WHERE id = ?", (worker["department_id"],))
    notify(resident["user_id"], f"Your complaint {code} has been assigned to the {dept['name']} team.", complaint_id)
    return True, f"Assigned to {worker['full_name']}."
