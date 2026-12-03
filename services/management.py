"""Admin tools: manage departments, workers, residents and read the activity log."""
import csv
import io
import re

from database.db import execute, get_conn, log_activity, query, query_one
from services.auth import EMAIL_RE, hash_password


# ---------------- Departments ----------------
def list_departments() -> list[dict]:
    return query(
        """SELECT d.*, (SELECT COUNT(*) FROM workers w WHERE w.department_id = d.id) AS workers,
                  (SELECT COUNT(*) FROM complaints c WHERE c.department_id = d.id) AS complaints
           FROM departments d ORDER BY d.name""")


def add_department(name: str, description: str, admin_id: int):
    name = name.strip()
    if len(name) < 2:
        return False, "Please enter a department name."
    if query_one("SELECT id FROM departments WHERE lower(name) = lower(?)", (name,)):
        return False, "That department already exists."
    dept_id = execute("INSERT INTO departments (name, description) VALUES (?,?)", (name, description.strip()))
    log_activity(admin_id, "department_added", "department", dept_id, name)
    return True, f"Department '{name}' added."


def update_department(dept_id: int, name: str, description: str, admin_id: int):
    name = name.strip()
    if len(name) < 2:
        return False, "Please enter a department name."
    clash = query_one("SELECT id FROM departments WHERE lower(name) = lower(?) AND id != ?", (name, dept_id))
    if clash:
        return False, "Another department already uses that name."
    execute("UPDATE departments SET name = ?, description = ? WHERE id = ?", (name, description.strip(), dept_id))
    log_activity(admin_id, "department_updated", "department", dept_id, name)
    return True, "Department updated."


def delete_department(dept_id: int, admin_id: int):
    """Only departments nobody uses can be deleted (keeps history intact)."""
    d = query_one("SELECT * FROM departments WHERE id = ?", (dept_id,))
    if not d:
        return False, "Department not found."
    used = query_one(
        """SELECT (SELECT COUNT(*) FROM workers WHERE department_id = ?) +
                  (SELECT COUNT(*) FROM complaints WHERE department_id = ?) AS n""", (dept_id, dept_id))
    if used["n"]:
        return False, "This department has workers or complaints, so it cannot be deleted."
    execute("DELETE FROM departments WHERE id = ?", (dept_id,))
    log_activity(admin_id, "department_deleted", "department", dept_id, d["name"])
    return True, "Department deleted."


# ---------------- Workers ----------------
def create_worker(full_name, email, password, department_id, skills, building, max_tasks, admin_id):
    full_name, email = full_name.strip(), email.strip().lower()
    if len(full_name) < 2:
        return False, "Please enter the worker's name."
    if not EMAIL_RE.match(email):
        return False, "Please enter a valid email."
    if len(password) < 8 or len(password.encode("utf-8")) > 72:
        return False, "Password must be 8 to 72 characters."
    if query_one("SELECT id FROM users WHERE email = ?", (email,)):
        return False, "An account with this email already exists."
    skills = ",".join(s.strip().lower() for s in skills.split(",") if s.strip())
    conn = get_conn()
    try:
        with conn:
            uid = conn.execute(
                "INSERT INTO users (email, password_hash, role, full_name) VALUES (?,?,?,?)",
                (email, hash_password(password), "worker", full_name)).lastrowid
            conn.execute(
                "INSERT INTO workers (user_id, department_id, skills, assigned_building, max_active_tasks) VALUES (?,?,?,?,?)",
                (uid, department_id, skills, building.strip() or None, int(max_tasks)))
    finally:
        conn.close()
    log_activity(admin_id, "worker_added", "user", uid, full_name)
    return True, f"Worker {full_name} added."


def update_worker(worker_id, department_id, skills, building, max_tasks, is_available, admin_id):
    skills = ",".join(s.strip().lower() for s in skills.split(",") if s.strip())
    execute(
        """UPDATE workers SET department_id = ?, skills = ?, assigned_building = ?,
                              max_active_tasks = ?, is_available = ? WHERE id = ?""",
        (department_id, skills, building.strip() or None, int(max_tasks), 1 if is_available else 0, worker_id))
    log_activity(admin_id, "worker_updated", "worker", worker_id, f"available={bool(is_available)}")
    return True, "Worker updated."


# ---------------- Accounts (residents and workers) ----------------
def set_account_active(user_id: int, active: bool, admin_id: int):
    u = query_one("SELECT role, full_name FROM users WHERE id = ?", (user_id,))
    if not u or u["role"] == "admin":
        return False, "You cannot change that account."
    execute("UPDATE users SET is_active = ? WHERE id = ?", (1 if active else 0, user_id))
    log_activity(admin_id, "account_enabled" if active else "account_disabled", "user", user_id, u["full_name"])
    return True, f"{u['full_name']} is now {'active' if active else 'disabled'}."


def list_residents() -> list[dict]:
    return query(
        """SELECT u.id AS user_id, u.full_name, u.email, u.is_active, r.membership_id, r.phone,
                  m.building, m.block, m.floor, m.flat_no,
                  (SELECT COUNT(*) FROM complaints c WHERE c.resident_id = r.id) AS complaints
           FROM residents r JOIN users u ON u.id = r.user_id
           JOIN society_members m ON m.membership_id = r.membership_id
           ORDER BY u.full_name""")


def unclaimed_members() -> list[dict]:
    return query("SELECT * FROM society_members WHERE claimed = 0 ORDER BY membership_id")


# ---------------- Activity log ----------------
def recent_activity(limit: int = 150) -> list[dict]:
    return query(
        """SELECT l.created_at, COALESCE(u.full_name, 'System') AS who, l.action, l.entity, l.entity_id, l.details
           FROM activity_logs l LEFT JOIN users u ON u.id = l.user_id
           ORDER BY l.id DESC LIMIT ?""", (limit,))


# ---------------- Society members (the list of valid membership IDs) ----------------
MEMBER_ID_RE = re.compile(r"^[A-Z0-9][A-Z0-9\-_/]{2,29}$")


def add_member(membership_id, building, block, floor, flat_no, admin_id):
    mid = (membership_id or "").strip().upper()
    building, block, floor, flat_no = (str(x or "").strip() for x in (building, block, floor, flat_no))
    if not MEMBER_ID_RE.match(mid):
        return False, f"'{mid}' is not a valid membership ID (3-30 letters, digits, - _ /)."
    if not all((building, block, floor, flat_no)):
        return False, "Building, block, floor and flat number are all required."
    if query_one("SELECT 1 FROM society_members WHERE membership_id = ?", (mid,)):
        return False, f"{mid} already exists."
    execute("INSERT INTO society_members (membership_id, building, block, floor, flat_no) VALUES (?,?,?,?,?)",
            (mid, building, block, floor, flat_no))
    log_activity(admin_id, "member_added", "society_member", None, mid)
    return True, f"{mid} added."


def import_members(csv_text: str, admin_id: int):
    """CSV columns: membership_id,building,block,floor,flat_no. Returns (added_count, list of problems)."""
    reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
    if not reader.fieldnames:
        return 0, ["The file is empty."]
    reader.fieldnames = [f.strip().lower() for f in reader.fieldnames]
    missing = {"membership_id", "building", "block", "floor", "flat_no"} - set(reader.fieldnames)
    if missing:
        return 0, [f"Missing column(s): {', '.join(sorted(missing))}"]
    added, problems = 0, []
    for i, row in enumerate(reader, start=2):
        if i > 501:
            problems.append("Only the first 500 rows were read.")
            break
        ok, msg = add_member(row.get("membership_id"), row.get("building"), row.get("block"),
                             row.get("floor"), row.get("flat_no"), admin_id)
        if ok:
            added += 1
        else:
            problems.append(f"Row {i}: {msg}")
    return added, problems
