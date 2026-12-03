"""Fictional demo data.
  python -m database.seed            adds demo data if the database is empty
  python -m database.seed --reset    deletes everything and starts fresh with demo data
  python -m database.seed --minimal  REAL USE: creates only the departments and ONE admin account (asks for email + password)
All demo names, emails and IDs are made up."""
import sys

from config import DB_PATH
from database.db import execute, init_db, query
from services.auth import create_user

DEPARTMENTS = [
    ("Plumbing", "Pipes, taps, drainage and leaks"),
    ("Electrical", "Wiring, lights, power faults"),
    ("Cleaning and sanitation", "Garbage, cleaning, pest control"),
    ("Security", "Gates, CCTV, safety concerns"),
    ("Lift maintenance", "Lifts and escalators"),
    ("Civil maintenance", "Walls, roofs, cracks, paint, doors"),
    ("Gardening", "Gardens, trees, landscaping"),
    ("Water supply", "Water tanks, pumps and supply issues"),
    ("Other", "General maintenance not covered elsewhere"),
]

# (name, email, department, skills, assigned building or None)
WORKERS = [
    ("Ravi Kumar", "ravi.plumber@civicai.demo", "Plumbing", "pipe repair,leak detection,drainage", "Tower A"),
    ("Sunil Yadav", "sunil.plumber@civicai.demo", "Plumbing", "pipe repair,tap fitting,bathroom fittings", "Tower B"),
    ("Imran Sheikh", "imran.electric@civicai.demo", "Electrical", "wiring,short circuit,lighting,switchboard", "Tower A"),
    ("Deepak Nair", "deepak.electric@civicai.demo", "Electrical", "wiring,generator,lighting,switchboard", "Tower B"),
    ("Meena Devi", "meena.cleaning@civicai.demo", "Cleaning and sanitation", "garbage collection,deep cleaning,pest control", None),
    ("Arjun Singh", "arjun.security@civicai.demo", "Security", "cctv,gate control,patrolling", None),
    ("Kiran Patil", "kiran.lift@civicai.demo", "Lift maintenance", "lift repair,lift inspection", None),
    ("Mohan Das", "mohan.civil@civicai.demo", "Civil maintenance", "wall repair,waterproofing,painting,door repair", None),
    ("Lakshmi Rao", "lakshmi.garden@civicai.demo", "Gardening", "lawn care,tree trimming,irrigation", None),
    ("Faisal Khan", "faisal.water@civicai.demo", "Water supply", "pump repair,tank cleaning,pressure issues", None),
]


def seed() -> None:
    init_db()
    if query("SELECT id FROM users LIMIT 1"):
        print("Database already has data. Use --reset to start fresh.")
        return

    dept_ids = {}
    for name, desc in DEPARTMENTS:
        dept_ids[name] = execute("INSERT INTO departments (name, description) VALUES (?,?)", (name, desc))

    # Society-issued membership IDs: SOC-<building letter><wing>-<flat>, e.g. SOC-A1-101
    for b in ("A", "B"):
        for wing in ("1", "2"):
            for floor in range(1, 5):
                for n in (1, 2):
                    flat = f"{floor}0{n}"
                    execute(
                        "INSERT INTO society_members (membership_id, building, block, floor, flat_no) VALUES (?,?,?,?,?)",
                        (f"SOC-{b}{wing}-{flat}", f"Tower {b}", f"Wing {wing}", str(floor), flat),
                    )

    create_user("Society Admin", "admin@civicai.demo", "Admin@123", "admin")

    for name, email, dept, skills, building in WORKERS:
        uid = create_user(name, email, "Worker@123", "worker")
        execute(
            "INSERT INTO workers (user_id, department_id, skills, assigned_building) VALUES (?,?,?,?)",
            (uid, dept_ids[dept], skills, building),
        )

    # One ready-made resident for demos (SOC-A1-101 is now claimed)
    uid = create_user("Priya Sharma", "priya@civicai.demo", "Resident@123", "resident")
    execute("INSERT INTO residents (user_id, membership_id, phone) VALUES (?,?,?)", (uid, "SOC-A1-101", "9000000001"))
    execute("UPDATE society_members SET claimed = 1 WHERE membership_id = 'SOC-A1-101'")
    print("Demo data created.")


def create_minimal(email: str, password: str, name: str = "Society Admin"):
    """Real-use setup: default departments and a single administrator. No fictional people."""
    init_db()
    if query("SELECT id FROM users LIMIT 1"):
        return False, "The database already has users. Delete civicai.db first if you really want to start over."
    if len(password) < 8 or "@" not in email:
        return False, "Use a valid email and a password of at least 8 characters."
    for dname, desc in DEPARTMENTS:
        execute("INSERT INTO departments (name, description) VALUES (?,?)", (dname, desc))
    create_user(name, email, password, "admin")
    return True, f"Admin account created for {email}. Now run the app, log in, and add workers and membership IDs."


if __name__ == "__main__":
    if "--minimal" in sys.argv:
        import getpass
        if DB_PATH.exists() and "--reset" in sys.argv:
            DB_PATH.unlink()
        mail = input("Admin email: ").strip()
        pw = getpass.getpass("Admin password (min 8 characters, hidden while typing): ")
        print(create_minimal(mail, pw)[1])
    else:
        if "--reset" in sys.argv and DB_PATH.exists():
            DB_PATH.unlink()
            print("Old database deleted.")
        seed()
