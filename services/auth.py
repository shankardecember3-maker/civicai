"""Passwords, login and registration."""
import hashlib
import re
import secrets
from datetime import datetime, timedelta

import bcrypt

from config import REMEMBER_DAYS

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
    revoke_all_tokens(user_id)   # a password change signs the user out of every other phone
    log_activity(user_id, "password_changed", "user", user_id)
    return True, "Password changed."


# ---------------------------------------------------------------- "stay signed in"
def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _stamp(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def create_remember_token(user_id: int) -> str:
    """Make a long random token for this device. Only its hash is stored in the database."""
    token = secrets.token_urlsafe(32)
    execute(
        "INSERT INTO auth_tokens (user_id, token_hash, expires_at) VALUES (?,?,?)",
        (user_id, _hash_token(token), _stamp(datetime.now() + timedelta(days=REMEMBER_DAYS))),
    )
    return token


def user_from_token(token: str):
    """Returns the user dictionary for a valid, unexpired token (and extends its life), else None."""
    if not token or len(token) > 200:
        return None
    th = _hash_token(token)
    row = query_one("SELECT * FROM auth_tokens WHERE token_hash = ?", (th,))
    if not row:
        return None
    now = datetime.now()
    if row["expires_at"] < _stamp(now):
        execute("DELETE FROM auth_tokens WHERE id = ?", (row["id"],))
        return None
    user = query_one("SELECT * FROM users WHERE id = ? AND is_active = 1", (row["user_id"],))
    if not user:
        return None
    execute("UPDATE auth_tokens SET last_used_at = ?, expires_at = ? WHERE id = ?",
            (_stamp(now), _stamp(now + timedelta(days=REMEMBER_DAYS)), row["id"]))
    user.pop("password_hash")
    return user


def revoke_token(token: str) -> None:
    if token:
        execute("DELETE FROM auth_tokens WHERE token_hash = ?", (_hash_token(token),))


def revoke_all_tokens(user_id: int) -> None:
    execute("DELETE FROM auth_tokens WHERE user_id = ?", (user_id,))
