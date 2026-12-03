"""Numbers and tables for the admin overview charts (uses pandas)."""
import pandas as pd

from config import PRIORITIES, STATUSES
from database.db import query


def complaints_df() -> pd.DataFrame:
    rows = query("""SELECT c.id, c.complaint_code, c.status, c.priority, c.category, c.building, c.created_at,
                           d.name AS department FROM complaints c LEFT JOIN departments d ON d.id = c.department_id""")
    df = pd.DataFrame(rows, columns=["id", "complaint_code", "status", "priority", "category", "building",
                                     "created_at", "department"])
    df["category"] = df["category"].fillna("Unclassified")
    df["created_at"] = pd.to_datetime(df["created_at"])
    return df


def resolution_hours() -> pd.DataFrame:
    """Hours from submission to completion, per completed complaint."""
    rows = query("""SELECT c.id, c.category, c.created_at, MIN(h.created_at) AS done_at
                    FROM complaints c JOIN complaint_status_history h
                      ON h.complaint_id = c.id AND h.new_status = 'Completed'
                    GROUP BY c.id""")
    if not rows:
        return pd.DataFrame(columns=["id", "category", "hours"])
    df = pd.DataFrame(rows)
    df["hours"] = (pd.to_datetime(df["done_at"]) - pd.to_datetime(df["created_at"])).dt.total_seconds() / 3600
    df["category"] = df["category"].fillna("Unclassified")
    return df


def kpis() -> dict:
    res = resolution_hours()
    asg = query("SELECT ai_recommended FROM assignments")
    ai_rate = round(100 * sum(a["ai_recommended"] for a in asg) / len(asg)) if asg else None
    gem = query("SELECT used_fallback FROM ai_analyses")
    escalations = query("SELECT COUNT(*) AS n FROM activity_logs WHERE action = 'escalation_escalated'")[0]["n"]
    dups = query("SELECT COUNT(*) AS n FROM duplicate_links WHERE review_status = 'pending'")[0]["n"]
    return {
        "avg_resolution_h": round(res["hours"].mean(), 1) if len(res) else None,
        "ai_assignment_rate": ai_rate,
        "ai_analyses": len(gem),
        "ai_gemini": sum(1 for g in gem if not g["used_fallback"]),
        "escalations": escalations,
        "duplicates_pending": dups,
    }


def counts(df: pd.DataFrame, column: str, order: list = None) -> pd.Series:
    s = df[column].value_counts()
    return s.reindex(order).fillna(0) if order else s


def by_status(df): return counts(df, "status", STATUSES)
def by_priority(df): return counts(df, "priority", PRIORITIES)
def by_category(df): return counts(df, "category")
def by_building(df): return counts(df, "building")


def daily_trend(df: pd.DataFrame) -> pd.Series:
    if df.empty:
        return pd.Series(dtype=float)
    days = df["created_at"].dt.date.value_counts().sort_index()
    full = pd.date_range(days.index.min(), days.index.max())
    return days.reindex(full.date).fillna(0).rename_axis("date")


def worker_load() -> pd.Series:
    rows = query("""SELECT u.full_name, (SELECT COUNT(*) FROM assignments a JOIN complaints c ON c.id = a.complaint_id
                       WHERE a.worker_id = w.id AND a.status IN ('pending','accepted') AND c.status != 'Completed') AS open_tasks
                    FROM workers w JOIN users u ON u.id = w.user_id WHERE u.is_active = 1 ORDER BY u.full_name""")
    return pd.Series({r["full_name"]: r["open_tasks"] for r in rows}, dtype=float)
