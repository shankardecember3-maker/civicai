"""In-app notifications (the bell/inbox)."""
from database.db import execute, query


def notify(user_id: int, message: str, complaint_id: int = None) -> None:
    execute(
        "INSERT INTO notifications (user_id, complaint_id, message) VALUES (?,?,?)",
        (user_id, complaint_id, message),
    )


def get_notifications(user_id: int, limit: int = 50) -> list[dict]:
    return query(
        "SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT ?",
        (user_id, limit),
    )


def unread_count(user_id: int) -> int:
    rows = query("SELECT COUNT(*) AS n FROM notifications WHERE user_id = ? AND is_read = 0", (user_id,))
    return rows[0]["n"]


def mark_all_read(user_id: int) -> None:
    execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (user_id,))


def notify_admins(message: str, complaint_id: int = None) -> None:
    """Send the same alert to every active administrator."""
    for a in query("SELECT id FROM users WHERE role = 'admin' AND is_active = 1"):
        notify(a["id"], message, complaint_id)
