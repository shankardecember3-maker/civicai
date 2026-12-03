"""Passwords, login and registration."""
import re

import bcrypt

from database.db import execute, get_conn, log_activity, query_one

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def login(email: str, password: str):
    """Returns a user dictionary if the login is correct, otherwise None."""
    user = query_one("SELECT * FROM users WHERE email = ? AND is_active = 1", (email.strip().lower(),))
    if user and verify_password(password, user["password_hash"]):
        log_activity(user["id"], "login", "user", user["id"])
        user.pop("password_hash")  # never keep the hash in the session
        return user
    return None


def register_resident(full_name, email, password, membership_id, phone=""):
    """Create a resident account linked to a society-issued membership ID.
    Returns (True, message) or (False, error message)."""
    full_name, email = full_name.strip(), email.strip().lower()
    membership_id = membership_id.strip().upper()

    if len(full_name) < 2:
        return False, "Please enter your full name."
    if not EMAIL_RE.match(email):
        return False, "Please enter a valid email address."
    if len(password) < 8 or len(password.encode("utf-8")) > 72:
        return False, "Password must be 8 to 72 characters."
    member = query_one("SELECT * FROM society_members WHERE membership_id = ?", (membership_id,))
    if not member:
        return False, "That membership ID was not found. Check the ID issued by your society."
    if member["claimed"]:
        return False, "That membership ID is already registered."
    if query_one("SELECT id FROM users WHERE email = ?", (email,)):
        return False, "An account with this email already exists."

    conn = get_conn()
    try:
        with conn:  # all three steps succeed together or not at all
            cur = conn.execute(
                "INSERT INTO users (email, password_hash, role, full_name) VALUES (?,?,?,?)",
                (email, hash_password(password), "resident", full_name),
            )
            user_id = cur.lastrowid
            conn.execute(
                "INSERT INTO residents (user_id, membership_id, phone) VALUES (?,?,?)",
                (user_id, membership_id, phone.strip()),
            )
            conn.execute("UPDATE society_members SET claimed = 1 WHERE membership_id = ?", (membership_id,))
    finally:
        conn.close()
    log_activity(user_id, "register", "user", user_id, f"Resident registered ({membership_id})")
    return True, "Account created! You can log in now."


def get_resident_profile(user_id: int):
    """Resident row plus flat details (building, block, floor, flat)."""
    return query_one(
        """SELECT r.id AS resident_id, r.membership_id, r.phone,
                  m.building, m.block, m.floor, m.flat_no
           FROM residents r JOIN society_members m ON m.membership_id = r.membership_id
           WHERE r.user_id = ?""",
        (user_id,),
    )


def get_worker_profile(user_id: int):
    return query_one(
        """SELECT w.*, d.name AS department_name
           FROM workers w JOIN departments d ON d.id = w.department_id
           WHERE w.user_id = ?""",
        (user_id,),
    )


def create_user(full_name, email, password, role) -> int:
    """Used by seed data and (later) the admin screens."""
    return execute(
        "INSERT INTO users (email, password_hash, role, full_name) VALUES (?,?,?,?)",
        (email.strip().lower(), hash_password(password), role, full_name),
    )


def change_password(user_id: int, old_password: str, new_password: str):
    """Returns (True, message) or (False, error)."""
    row = query_one("SELECT password_hash FROM users WHERE id = ?", (user_id,))
    if not row or not verify_password(old_password, row["password_hash"]):
        return False, "Your current password is wrong."
    if len(new_password) < 8 or len(new_password.encode("utf-8")) > 72:
        return False, "New password must be 8 to 72 characters."
    if new_password == old_password:
        return False, "The new password must be different."
    execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(new_password), user_id))
    log_activity(user_id, "password_changed", "user", user_id)
    return True, "Password changed."
