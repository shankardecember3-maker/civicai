"""Central settings. If you want to change a number or a list, do it here."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")  # reads GEMINI_API_KEY from the .env file

DB_PATH = BASE_DIR / "civicai.db"
UPLOAD_DIR = BASE_DIR / "uploads"

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")
# Used automatically when the main model is busy (503/429) or fails. A lighter model is usually less busy.
GEMINI_FALLBACK_MODEL = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite")

# DEMO_MODE=1 shows the fictional demo logins on the login page and creates demo data on first run.
# For real use set DEMO_MODE=0 in your .env file.
DEMO_MODE = os.getenv("DEMO_MODE", "1") == "1"

APP_NAME = "CivicAI"

CATEGORIES = [
    "Plumbing", "Electrical", "Cleaning and sanitation", "Security",
    "Lift maintenance", "Civil maintenance", "Gardening", "Water supply", "Other",
]

PRIORITIES = ["Critical", "High", "Medium", "Low"]

# How many hours a complaint may stay open before it counts as overdue.
SLA_HOURS = {"Critical": 4, "High": 24, "Medium": 72, "Low": 168}

STATUSES = [
    "Submitted", "Assigned", "Accepted", "In Progress",
    "Needs Inspection", "Completed", "Rejected",
]

# Upload rules
IMAGE_EXTENSIONS = {"jpg", "jpeg", "png"}
VIDEO_EXTENSIONS = {"mp4", "mov"}
MAX_IMAGE_MB = 5
MAX_VIDEO_MB = 25
MAX_FILES_PER_COMPLAINT = 4

# ---- Escalation rules (minutes). Change these to make the demo react faster or slower. ----
UNASSIGNED_ALERT_MIN = {"Critical": 15, "High": 60, "Medium": 240, "Low": 720}   # waiting for an admin to assign
WORKER_RESPONSE_MIN = {"Critical": 15, "High": 60, "Medium": 180, "Low": 480}    # waiting for worker accept/reject
ESCALATE_AFTER_OVERDUE_FRACTION = 0.5   # overdue by more than half the normal time limit -> raise priority one level

# ---- Duplicate detection ----
DUPLICATE_THRESHOLD = 0.45   # 0 to 1. Lower = flags more pairs.

# How long a phone stays signed in after the last visit (sliding window)
REMEMBER_DAYS = int(os.getenv("REMEMBER_DAYS", "30"))
