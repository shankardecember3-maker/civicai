"""The worker's side: see tasks, accept/reject, post progress, complete.
Every function checks that the task really belongs to the logged-in worker."""
from database.db import execute, log_activity, query, query_one
from services import ai_updates
from services import complaints as cs
from services.notifications import notify, notify_admins
from services.uploads import save_upload

PRIORITY_ORDER = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}
STATE_ORDER = {"pending": 0, "accepted": 1, "completed": 2}


def list_tasks(worker_id: int) -> list[dict]:
    """This worker's live tasks: new ones first, then accepted, then completed; urgent before minor."""
    rows = query(
        """SELECT c.*, d.name AS department_name, a.id AS assignment_id, a.status AS assignment_status,
                  a.created_at AS assigned_at
           FROM assignments a JOIN complaints c ON c.id = a.complaint_id
           LEFT JOIN departments d ON d.id = c.department_id
           WHERE a.worker_id = ? AND a.status IN ('pending','accepted','completed')""",
        (worker_id,))
    rows.sort(key=lambda r: (STATE_ORDER[r["assignment_status"]], PRIORITY_ORDER.get(r["priority"], 9), r["due_at"] or ""))
    return rows


def _own_assignment(assignment_id: int, user_id: int, allowed: tuple):
    """The assignment, but only if it belongs to this user's worker account and is in an allowed state."""
    return query_one(
        """SELECT a.*, w.id AS wid, u.full_name AS worker_name, c.complaint_code, c.description, c.resident_id,
                  c.status AS complaint_status
           FROM assignments a JOIN workers w ON w.id = a.worker_id JOIN users u ON u.id = w.user_id
           JOIN complaints c ON c.id = a.complaint_id
           WHERE a.id = ? AND w.user_id = ? AND a.status IN ({})""".format(",".join("?" * len(allowed))),
        (assignment_id, user_id, *allowed))


def _resident_user_id(resident_id: int) -> int:
    return query_one("SELECT user_id FROM residents WHERE id = ?", (resident_id,))["user_id"]


def accept(assignment_id: int, user: dict):
    a = _own_assignment(assignment_id, user["id"], ("pending",))
    if not a:
        return False, "This task is not waiting for your response."
    execute("UPDATE assignments SET status = 'accepted' WHERE id = ?", (assignment_id,))
    cs.change_status(a["complaint_id"], "Accepted", user["id"], f"Accepted by {a['worker_name']}", notify_resident=False)
    notify(_resident_user_id(a["resident_id"]),
           f"{a['worker_name']} from the maintenance team has accepted your complaint {a['complaint_code']}.", a["complaint_id"])
    log_activity(user["id"], "task_accepted", "complaint", a["complaint_id"], a["worker_name"])
    return True, "Task accepted."


def reject(assignment_id: int, user: dict, reason: str):
    reason = reason.strip()
    if len(reason) < 5:
        return False, "Please give a reason (at least 5 characters) when rejecting a task."
    a = _own_assignment(assignment_id, user["id"], ("pending",))
    if not a:
        return False, "This task is not waiting for your response."
    execute("UPDATE assignments SET status = 'rejected', reject_reason = ? WHERE id = ?", (reason, assignment_id))
    cs.change_status(a["complaint_id"], "Submitted", user["id"],
                     f"Worker declined ({reason}). Waiting for reassignment.", notify_resident=False)
    notify_admins(f"{a['worker_name']} rejected {a['complaint_code']}: {reason}. Please reassign.", a["complaint_id"])
    log_activity(user["id"], "task_rejected", "complaint", a["complaint_id"], reason)
    return True, "Task rejected. The admin has been told."


def post_update(assignment_id: int, user: dict, note: str, action: str, photo=None, confirmed: bool = False):
    """action: 'progress' | 'inspection' | 'complete'. Completion needs an explicit confirmation tick."""
    if action not in ai_updates.ACTION_STATUS:
        return False, "Unknown action."
    note = note.strip()
    if len(note) < 5:
        return False, "Please write what you did or found (at least 5 characters)."
    if action == "complete" and not confirmed:
        return False, "Please tick the box to confirm the work is fully completed."
    a = _own_assignment(assignment_id, user["id"], ("accepted",))
    if not a:
        return False, "Accept the task first (or it is no longer yours)."

    photo_name = None
    if photo is not None:
        photo_name, ftype, err = save_upload(photo)
        if err:
            return False, err
        if ftype != "image":
            return False, "Please attach a photo (jpg or png), not a video."

    result = ai_updates.analyze_update(a["description"], a["complaint_code"], note, action)
    execute(
        """INSERT INTO progress_updates (complaint_id, worker_id, comment, photo_path, ai_summary, ai_completed_work,
                                         ai_pending_work, ai_suggested_status, resident_message)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (a["complaint_id"], a["wid"], note, photo_name, result["summary"], result["completed_work"],
         result["pending_work"], result["suggested_status"], result["resident_message"]))

    # The status follows what the WORKER chose, never what the AI suggested.
    new_status = ai_updates.ACTION_STATUS[action]
    cs.change_status(a["complaint_id"], new_status, user["id"], f"Worker update: {note[:80]}", notify_resident=False)
    if action == "complete":
        execute("UPDATE assignments SET status = 'completed' WHERE id = ?", (assignment_id,))

    notify(_resident_user_id(a["resident_id"]), result["resident_message"], a["complaint_id"])
    if action == "inspection":
        notify_admins(f"{a['worker_name']} requests further inspection on {a['complaint_code']}.", a["complaint_id"])
    elif action == "complete":
        notify_admins(f"{a['worker_name']} marked {a['complaint_code']} as completed.", a["complaint_id"])
    log_activity(user["id"], f"worker_{action}", "complaint", a["complaint_id"], note[:100])
    return True, {"progress": "Update posted.", "inspection": "Inspection requested. The admin has been told.",
                  "complete": "Marked as completed. Well done!"}[action]


def get_updates(complaint_id: int) -> list[dict]:
    return query(
        """SELECT p.*, u.full_name AS worker_name FROM progress_updates p
           JOIN workers w ON w.id = p.worker_id JOIN users u ON u.id = w.user_id
           WHERE p.complaint_id = ? ORDER BY p.id""", (complaint_id,))
