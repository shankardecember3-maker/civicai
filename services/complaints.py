"""Everything about complaints: create, list, status changes and history."""
from datetime import datetime, timedelta

from config import SLA_HOURS
from database.db import execute, log_activity, now_str, query, query_one
from services.notifications import notify

_BASE_SELECT = """
    SELECT c.*, d.name AS department_name, u.full_name AS resident_name, u.id AS resident_user_id
    FROM complaints c
    JOIN residents r ON r.id = c.resident_id
    JOIN users u ON u.id = r.user_id
    LEFT JOIN departments d ON d.id = c.department_id
"""


def due_time(priority: str) -> str:
    hours = SLA_HOURS.get(priority, 72)
    return (datetime.now() + timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")


def create_complaint(resident_id, user_id, description, building, block, floor, flat_no,
                     location_note="", attachments=None):
    """attachments = list of (filename, 'image'|'video'). Returns (complaint_id, complaint_code)."""
    description = description.strip()
    if len(description) < 10:
        raise ValueError("Please describe the problem in at least 10 characters.")

    priority = "Medium"  # placeholder until AI recommends one (Phase 3)
    complaint_id = execute(
        """INSERT INTO complaints (resident_id, description, building, block, floor, flat_no,
                                   location_note, status, priority, due_at, created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (resident_id, description, building.strip(), block.strip(), floor.strip(), flat_no.strip(),
         location_note.strip(), "Submitted", priority, due_time(priority), now_str(), now_str()),
    )
    code = f"CIV-{datetime.now().year}-{complaint_id:04d}"
    execute("UPDATE complaints SET complaint_code = ? WHERE id = ?", (code, complaint_id))

    for filename, ftype in (attachments or []):
        execute(
            "INSERT INTO complaint_attachments (complaint_id, file_path, file_type, uploaded_by) VALUES (?,?,?,?)",
            (complaint_id, filename, ftype, user_id),
        )

    execute(
        "INSERT INTO complaint_status_history (complaint_id, old_status, new_status, changed_by, reason) VALUES (?,?,?,?,?)",
        (complaint_id, None, "Submitted", user_id, "Complaint submitted by resident"),
    )
    log_activity(user_id, "complaint_created", "complaint", complaint_id, code)
    notify(user_id, f"Your complaint {code} was received. We will update you here.", complaint_id)
    return complaint_id, code


def list_for_resident(resident_id: int) -> list[dict]:
    """A resident can only ever see their own complaints (filtered by resident_id)."""
    return query(_BASE_SELECT + " WHERE c.resident_id = ? ORDER BY c.id DESC", (resident_id,))


def list_all() -> list[dict]:
    """Admin view. Only call this from admin screens."""
    return query(_BASE_SELECT + " ORDER BY c.id DESC")


def get_complaint(complaint_id: int, user: dict):
    """Fetch one complaint, but only if this user is allowed to see it."""
    row = query_one(_BASE_SELECT + " WHERE c.id = ?", (complaint_id,))
    if not row:
        return None
    if user["role"] == "admin":
        return row
    if user["role"] == "resident" and row["resident_user_id"] == user["id"]:
        return row
    if user["role"] == "worker":
        mine = query_one(
            """SELECT a.id FROM assignments a JOIN workers w ON w.id = a.worker_id
               WHERE a.complaint_id = ? AND w.user_id = ?
                 AND a.status IN ('pending','accepted','completed')""",
            (complaint_id, user["id"]),
        )
        return row if mine else None
    return None


def get_attachments(complaint_id: int) -> list[dict]:
    return query("SELECT * FROM complaint_attachments WHERE complaint_id = ? ORDER BY id", (complaint_id,))


def get_history(complaint_id: int) -> list[dict]:
    return query(
        """SELECT h.*, u.full_name AS changed_by_name
           FROM complaint_status_history h LEFT JOIN users u ON u.id = h.changed_by
           WHERE h.complaint_id = ? ORDER BY h.id""",
        (complaint_id,),
    )


def change_status(complaint_id: int, new_status: str, user_id: int, reason: str = "",
                  notify_resident: bool = True) -> None:
    """Change status AND keep the old one in the history table."""
    current = query_one("SELECT status, resident_id FROM complaints WHERE id = ?", (complaint_id,))
    if not current or current["status"] == new_status:
        return
    execute("UPDATE complaints SET status = ?, updated_at = ? WHERE id = ?", (new_status, now_str(), complaint_id))
    execute(
        "INSERT INTO complaint_status_history (complaint_id, old_status, new_status, changed_by, reason) VALUES (?,?,?,?,?)",
        (complaint_id, current["status"], new_status, user_id, reason),
    )
    log_activity(user_id, "status_changed", "complaint", complaint_id, f"{current['status']} -> {new_status}")
    owner = query_one(
        "SELECT r.user_id FROM residents r WHERE r.id = ?", (current["resident_id"],)
    )
    if owner and notify_resident:
        notify(owner["user_id"], f"Complaint status changed to '{new_status}'.", complaint_id)


def set_priority(complaint_id: int, priority: str, user_id: int, reason: str = "") -> None:
    """Admin override of priority. The due time is recalculated from when it was submitted."""
    row = query_one("SELECT priority, created_at FROM complaints WHERE id = ?", (complaint_id,))
    if not row or row["priority"] == priority or priority not in SLA_HOURS:
        return
    created = datetime.strptime(row["created_at"], "%Y-%m-%d %H:%M:%S")
    due = (created + timedelta(hours=SLA_HOURS[priority])).strftime("%Y-%m-%d %H:%M:%S")
    execute("UPDATE complaints SET priority = ?, due_at = ?, updated_at = ? WHERE id = ?",
            (priority, due, now_str(), complaint_id))
    log_activity(user_id, "priority_changed", "complaint", complaint_id,
                 f"{row['priority']} -> {priority}. {reason}".strip())


def set_department(complaint_id: int, department_id: int, user_id: int) -> None:
    execute("UPDATE complaints SET department_id = ?, updated_at = ? WHERE id = ?",
            (department_id, now_str(), complaint_id))
    log_activity(user_id, "department_set", "complaint", complaint_id, f"department_id={department_id}")


def is_overdue(complaint: dict) -> bool:
    if complaint["status"] == "Completed" or not complaint.get("due_at"):
        return False
    return datetime.now() > datetime.strptime(complaint["due_at"], "%Y-%m-%d %H:%M:%S")
