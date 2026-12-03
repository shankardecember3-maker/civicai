"""Builds a realistic FICTIONAL demo: residents, 14 complaints in many different states.

Run:   python -m database.demo_data

WARNING: this DELETES the current database and creates a fresh demo one.
It goes through the real app logic (same code the screens use), so everything is consistent.
The AI is switched off while building (rule-based triage) so the data is identical every time and
uses no Gemini quota. You can still press "Re-run AI analysis" on any complaint to see Gemini work.
"""
import io
import uuid

from PIL import Image, ImageDraw

from config import DB_PATH, SLA_HOURS, UPLOAD_DIR
from database.db import execute, init_db, query, query_one
from database.seed import seed
from services import ai_service
from services import allocation, auth, escalation, triage
from services import assignments as asg
from services import complaints as cs
from services import worker_tasks as wt

ai_service.GEMINI_API_KEY = ""   # demo data must not depend on (or spend) the Gemini quota

RESIDENTS = [  # name, email, membership id (all fictional)
    ("Rahul Mehta", "rahul@civicai.demo", "SOC-A1-201"),
    ("Anita Desai", "anita@civicai.demo", "SOC-A2-102"),
    ("Vikram Joshi", "vikram@civicai.demo", "SOC-B1-101"),
    ("Sneha Kulkarni", "sneha@civicai.demo", "SOC-B1-302"),
    ("Karan Malhotra", "karan@civicai.demo", "SOC-B2-201"),
    ("Divya Nair", "divya@civicai.demo", "SOC-A2-301"),
]


class _Upload:  # looks like a Streamlit uploaded file
    def __init__(self, name, data):
        self.name, self._d = name, data

    def getvalue(self):
        return self._d


def sample_photo(caption: str) -> bytes:
    """A plain placeholder picture so demo screens show an image. Clearly labelled as a sample."""
    img = Image.new("RGB", (640, 400), (226, 214, 197))
    d = ImageDraw.Draw(img)
    d.rectangle([20, 20, 619, 379], outline=(92, 64, 51), width=3)
    d.text((40, 160), "SAMPLE PHOTO (demo)", fill=(92, 64, 51))
    d.text((40, 190), caption, fill=(58, 43, 34))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def save_sample(caption: str) -> str:
    UPLOAD_DIR.mkdir(exist_ok=True)
    name = f"{uuid.uuid4().hex}.jpg"
    Image.open(io.BytesIO(sample_photo(caption))).convert("RGB").save(UPLOAD_DIR / name, "JPEG", quality=85)
    return name


def shift_hours(cid: int, hours: float, only_start: bool = False) -> None:
    """Make a complaint (and everything attached to it) look `hours` older."""
    mod = f"datetime(created_at, '-{hours} hours')"
    if only_start:  # move only the creation + first history row (gives a realistic time-to-fix)
        execute(f"UPDATE complaints SET created_at = {mod} WHERE id = ?", (cid,))
        execute(f"UPDATE complaint_status_history SET created_at = {mod} WHERE complaint_id = ? AND old_status IS NULL", (cid,))
        return
    execute(f"UPDATE complaints SET created_at = {mod}, updated_at = {mod} WHERE id = ?", (cid,))
    for table in ("complaint_status_history", "assignments", "progress_updates", "ai_analyses", "notifications"):
        execute(f"UPDATE {table} SET created_at = {mod} WHERE complaint_id = ?", (cid,))
    execute(f"UPDATE activity_logs SET created_at = {mod} WHERE entity = 'complaint' AND entity_id = ?", (cid,))


def build() -> None:
    if DB_PATH.exists():
        DB_PATH.unlink()
    for f in UPLOAD_DIR.glob("*"):
        if f.name != ".gitkeep":
            f.unlink()
    init_db()
    seed()
    admin = auth.login("admin@civicai.demo", "Admin@123")

    # ---- residents ----
    users = {"priya": auth.login("priya@civicai.demo", "Resident@123")}
    for name, email, mid in RESIDENTS:
        ok, msg = auth.register_resident(name, email, "Resident@123", mid)
        assert ok, msg
        users[name.split()[0].lower()] = auth.login(email, "Resident@123")

    def worker_user(email):
        return auth.login(email, "Worker@123")

    def file(who, text, hours_ago, photo=None):
        u = users[who]
        prof = auth.get_resident_profile(u["id"])
        att = [(save_sample(photo), "image")] if photo else []
        cid, _ = cs.create_complaint(prof["resident_id"], u["id"], text, prof["building"], prof["block"],
                                     prof["floor"], prof["flat_no"], "", att)
        triage.run_analysis(cid)
        return cid, hours_ago

    def assign_best(cid, manual_worker_id=None):
        c = cs.get_complaint(cid, admin)
        a = triage.get_analysis(cid)
        ranking, best = allocation.recommend(c, a["skills_list"])
        if manual_worker_id:
            asg.assign_worker(cid, manual_worker_id, admin["id"])
        else:
            asg.assign_worker(cid, best["worker"]["worker_id"], admin["id"], True, allocation.breakdown_for_storage(best))
        return query_one("SELECT a.id, u.email FROM assignments a JOIN workers w ON w.id = a.worker_id "
                         "JOIN users u ON u.id = w.user_id WHERE a.complaint_id = ? AND a.status = 'pending' ORDER BY a.id DESC", (cid,))

    shifts = []   # (complaint id, hours ago)

    # 1. COMPLETED: bathroom leak, fixed with photo evidence
    cid, h = file("priya", "Water is leaking from the bathroom ceiling and dripping onto the floor.", 50, "Bathroom ceiling leak")
    a = assign_best(cid); w = worker_user(a["email"]); wt.accept(a["id"], w)
    wt.post_update(a["id"], w, "Found a cracked pipe joint above the ceiling. Shut the valve and replaced the joint.", "progress")
    wt.post_update(a["id"], w, "Pipe joint replaced, tested for 30 minutes with no leak. Ceiling will be repainted separately.", "complete",
                   _Upload("done.png", sample_photo("Repaired pipe joint")), True)
    shifts.append((cid, 22, 26))

    # 2. IN PROGRESS: lift stopped (and a neighbour reports the same lift, see 8)
    cid, h = file("rahul", "The lift in our wing has stopped working since morning and residents are using the stairs.", 6)
    a = assign_best(cid); w = worker_user(a["email"]); wt.accept(a["id"], w)
    wt.post_update(a["id"], w, "Checked the control panel. The door sensor has failed. Spare part ordered, arrives tomorrow.", "progress")
    shifts.append((cid, h, None)); lift_cid = cid

    # 3. CRITICAL, waiting for the worker to respond
    cid, h = file("anita", "Wires are sparking from the switchboard near the main door and there is a burning smell.", 2, "Sparking switchboard")
    assign_best(cid); shifts.append((cid, h, None))

    # 4. IN PROGRESS: no water supply
    cid, h = file("vikram", "No water supply in our flat since last night. The overhead tank seems empty.", 20)
    a = assign_best(cid); w = worker_user(a["email"]); wt.accept(a["id"], w)
    wt.post_update(a["id"], w, "The pump motor is tripping. Checking the starter panel, pump may need rewinding.", "progress")
    shifts.append((cid, h, None))

    # 5. ACCEPTED, no update yet
    cid, h = file("sneha", "Garbage has not been collected from our floor for three days and it smells bad.", 30)
    a = assign_best(cid); wt.accept(a["id"], worker_user(a["email"])); shifts.append((cid, h, None))

    # 6. OVERDUE and unassigned for a long time -> the escalation rules fire
    cid, h = file("karan", "The street light in the parking area is not working, it is very dark at night.", 130)
    shifts.append((cid, h, None))

    # 7. REJECTED by one plumber, then reassigned manually by the admin
    cid, h = file("divya", "The kitchen sink is blocked and water is overflowing onto the floor.", 10, "Overflowing kitchen sink")
    a = assign_best(cid); first = worker_user(a["email"])
    wt.reject(a["id"], first, "On leave until Monday and cannot attend today")
    other = [x for x in asg.list_workers() if x["department_name"] == "Plumbing" and x["email"] != a["email"]][0]
    asg.assign_worker(cid, other["worker_id"], admin["id"])   # manual override
    shifts.append((cid, h, None))

    # 8. DUPLICATE of complaint 2 (same wing, same problem, different resident)
    cid, h = file("priya", "The lift stopped working this morning, please fix it as soon as possible.", 5)
    shifts.append((cid, h, None))

    # 9. brand new, Low priority
    cid, h = file("priya", "The light bulb in the corridor outside our flat is fused.", 1)
    shifts.append((cid, h, None))

    # 10. IN PROGRESS with a photo from the worker: gardening
    cid, h = file("rahul", "Overgrown branches near the Tower A entrance are blocking the walkway.", 12, "Branches blocking walkway")
    a = assign_best(cid); w = worker_user(a["email"]); wt.accept(a["id"], w)
    wt.post_update(a["id"], w, "Trimmed half of the branches. Remaining branches need a ladder and will be done tomorrow morning.", "progress",
                   _Upload("trim.png", sample_photo("Trimmed branches")), False)
    shifts.append((cid, h, None))

    # 11. High priority, unassigned (CCTV)
    cid, h = file("karan", "The CCTV camera near the Tower B gate is not working, cctv down since yesterday.", 5)
    shifts.append((cid, h, None))

    # 12. Low priority, old, unassigned (not yet overdue because Low has a long deadline)
    cid, h = file("anita", "Paint is peeling off the staircase wall.", 100)
    shifts.append((cid, h, None))

    # 13. new plumbing complaint
    cid, h = file("vikram", "The tap in the bathroom is dripping continuously.", 3)
    shifts.append((cid, h, None))

    # 14. NEEDS INSPECTION: noisy water pump
    cid, h = file("sneha", "The water pump motor makes a loud noise and the water supply is weak.", 15)
    a = assign_best(cid); w = worker_user(a["email"]); wt.accept(a["id"], w)
    wt.post_update(a["id"], w, "Could not open the pump housing safely. Needs inspection by the pump vendor.", "inspection")
    shifts.append((cid, h, None))

    # ---- make the timeline realistic ----
    for cid, hours, extra in shifts:
        shift_hours(cid, hours)
        if extra:
            shift_hours(cid, extra, only_start=True)
    # re-calculate due times from the new (older) creation times
    for c in query("SELECT id, created_at, priority FROM complaints"):
        execute("UPDATE complaints SET due_at = datetime(?, ?) WHERE id = ?",
                (c["created_at"], f"+{SLA_HOURS[c['priority']]} hours", c["id"]))
    escalation.run_checks()   # raises the overdue / unassigned alerts and escalates the very old complaint

    n = query("SELECT COUNT(*) AS n FROM complaints")[0]["n"]
    d = query("SELECT COUNT(*) AS n FROM duplicate_links WHERE review_status='pending'")[0]["n"]
    print(f"Demo ready: {n} complaints, {d} suspected duplicate(s) waiting for review.")
    print("Logins (password for residents Resident@123, workers Worker@123, admin Admin@123):")
    print("  admin@civicai.demo | priya@civicai.demo | rahul@civicai.demo | ravi.plumber@civicai.demo | kiran.lift@civicai.demo")


if __name__ == "__main__":
    build()
