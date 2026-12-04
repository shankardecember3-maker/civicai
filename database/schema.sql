-- All tables for CivicAI. Run automatically by database/db.py (init_db).

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('resident','worker','admin')),
    full_name TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- Flat/membership IDs issued by the society. Residents must register against one.
CREATE TABLE IF NOT EXISTS society_members (
    membership_id TEXT PRIMARY KEY,
    building TEXT NOT NULL,
    block TEXT NOT NULL,
    floor TEXT NOT NULL,
    flat_no TEXT NOT NULL,
    claimed INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS residents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL UNIQUE REFERENCES users(id),
    membership_id TEXT NOT NULL UNIQUE REFERENCES society_members(membership_id),
    phone TEXT
);

CREATE TABLE IF NOT EXISTS departments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT
);

CREATE TABLE IF NOT EXISTS workers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL UNIQUE REFERENCES users(id),
    department_id INTEGER NOT NULL REFERENCES departments(id),
    skills TEXT NOT NULL DEFAULT '',          -- comma separated, e.g. "pipe repair,leak detection"
    assigned_building TEXT,                   -- NULL = works anywhere
    is_available INTEGER NOT NULL DEFAULT 1,
    max_active_tasks INTEGER NOT NULL DEFAULT 5
);

CREATE TABLE IF NOT EXISTS complaints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    complaint_code TEXT UNIQUE,               -- e.g. CIV-2026-0042
    resident_id INTEGER NOT NULL REFERENCES residents(id),
    description TEXT NOT NULL,
    building TEXT NOT NULL,
    block TEXT NOT NULL,
    floor TEXT NOT NULL,
    flat_no TEXT NOT NULL,
    location_note TEXT,
    status TEXT NOT NULL DEFAULT 'Submitted',
    priority TEXT NOT NULL DEFAULT 'Medium',
    category TEXT,
    department_id INTEGER REFERENCES departments(id),
    due_at TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS complaint_attachments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    complaint_id INTEGER NOT NULL REFERENCES complaints(id),
    file_path TEXT NOT NULL,
    file_type TEXT NOT NULL CHECK (file_type IN ('image','video')),
    uploaded_by INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- Every AI analysis is kept (history), the newest row is the current one.
CREATE TABLE IF NOT EXISTS ai_analyses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    complaint_id INTEGER NOT NULL REFERENCES complaints(id),
    raw_json TEXT,
    problem TEXT,
    category TEXT,
    subcategory TEXT,
    location TEXT,
    severity TEXT,
    priority TEXT,
    department TEXT,
    required_skills TEXT,
    summary TEXT,
    recommended_action TEXT,
    used_fallback INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS assignments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    complaint_id INTEGER NOT NULL REFERENCES complaints(id),
    worker_id INTEGER NOT NULL REFERENCES workers(id),
    assigned_by INTEGER REFERENCES users(id),
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','accepted','rejected','completed','reassigned')),
    reject_reason TEXT,
    score_breakdown TEXT,                     -- JSON explaining why this worker
    ai_recommended INTEGER NOT NULL DEFAULT 0,
    is_override INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS progress_updates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    complaint_id INTEGER NOT NULL REFERENCES complaints(id),
    worker_id INTEGER NOT NULL REFERENCES workers(id),
    comment TEXT NOT NULL,
    photo_path TEXT,
    ai_summary TEXT,
    ai_completed_work TEXT,
    ai_pending_work TEXT,
    ai_suggested_status TEXT,
    resident_message TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS complaint_status_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    complaint_id INTEGER NOT NULL REFERENCES complaints(id),
    old_status TEXT,
    new_status TEXT NOT NULL,
    changed_by INTEGER REFERENCES users(id),
    reason TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS duplicate_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    complaint_id INTEGER NOT NULL REFERENCES complaints(id),
    possible_duplicate_of INTEGER NOT NULL REFERENCES complaints(id),
    similarity REAL NOT NULL,
    review_status TEXT NOT NULL DEFAULT 'pending'
        CHECK (review_status IN ('pending','confirmed','dismissed')),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    complaint_id INTEGER REFERENCES complaints(id),
    message TEXT NOT NULL,
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS activity_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(id),
    action TEXT NOT NULL,
    entity TEXT,
    entity_id INTEGER,
    details TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE INDEX IF NOT EXISTS idx_complaints_resident ON complaints(resident_id);
CREATE INDEX IF NOT EXISTS idx_complaints_status ON complaints(status);
CREATE INDEX IF NOT EXISTS idx_assign_worker ON assignments(worker_id);
CREATE INDEX IF NOT EXISTS idx_notif_user ON notifications(user_id, is_read);

-- "Stay signed in" tokens. Only a SHA-256 hash of the token is stored, never the token itself.
CREATE TABLE IF NOT EXISTS auth_tokens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    token_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    expires_at TEXT NOT NULL,
    last_used_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_auth_tokens_user ON auth_tokens(user_id);
