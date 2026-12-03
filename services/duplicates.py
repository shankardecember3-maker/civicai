"""Duplicate complaint detection. Plain Python, no AI needed.

Step 1 - two GATES (both must pass, otherwise the pair is ignored):
  * same building AND same block  (e.g. Tower A, Wing 1)
  * the descriptions share real wording (text similarity of at least 0.25)
Step 2 - a score from 0 to 1:
  text similarity (65%) + same category (15%) + closeness (20%: same block 0.5, +same floor, +same flat)
If the score reaches DUPLICATE_THRESHOLD the pair is FLAGGED for the admin.
Nothing is ever merged automatically: the admin decides.
"""
import re
from difflib import SequenceMatcher

from config import DUPLICATE_THRESHOLD
from database.db import execute, log_activity, query, query_one
from services.notifications import notify_admins

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "in", "on", "at", "of", "to", "from", "and", "or", "it", "its",
    "my", "our", "we", "i", "there", "this", "that", "has", "have", "had", "since", "for", "with", "near", "very",
    "please", "since", "not", "no", "be", "been", "by", "as", "up", "out", "some", "again", "still", "flat", "floor",
}


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def _tokens(text: str) -> set:
    return {_stem(w) for w in re.findall(r"[a-z]+", text.lower()) if w not in STOPWORDS and len(w) > 2}


def text_similarity(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    jaccard = len(ta & tb) / len(ta | tb)
    sequence = SequenceMatcher(None, " ".join(sorted(ta)), " ".join(sorted(tb))).ratio()
    return (jaccard + sequence) / 2


def _same(x, y) -> bool:
    return str(x).strip().lower() == str(y).strip().lower()


def location_score(a: dict, b: dict) -> float:
    """0 to 1. Only meaningful inside one building (we only compare complaints from the same building)."""
    if not _same(a["building"], b["building"]):
        return 0.0
    score = 0.0
    if _same(a["block"], b["block"]):
        score += 0.5
        if _same(a["floor"], b["floor"]):
            score += 0.25
            if _same(a["flat_no"], b["flat_no"]):
                score += 0.25
    return score


MIN_TEXT_SIMILARITY = 0.25


def similarity(a: dict, b: dict) -> tuple[float, dict]:
    """Returns (score 0-1, parts for explanation). Score is 0 if a gate fails."""
    t = text_similarity(a["description"], b["description"])
    cat = 1.0 if a.get("category") and a.get("category") == b.get("category") else 0.0
    loc = location_score(a, b)
    parts = {"text": round(t, 2), "category": cat, "location": loc}
    if loc < 0.5 or t < MIN_TEXT_SIMILARITY:   # different block, or nothing in common
        return 0.0, parts
    return round(0.65 * t + 0.15 * cat + 0.2 * loc, 3), parts


def find_duplicates(complaint_id: int) -> list[tuple[int, float]]:
    """Compare a complaint with recent ones from the same building and save any suspected duplicates."""
    c = query_one("SELECT * FROM complaints WHERE id = ?", (complaint_id,))
    if not c:
        return []
    others = query(
        """SELECT * FROM complaints WHERE id != ? AND lower(building) = lower(?)
           AND created_at >= datetime('now', '-14 days', 'localtime')""",
        (complaint_id, c["building"]))
    found = []
    for o in others:
        exists = query_one(
            """SELECT id FROM duplicate_links WHERE (complaint_id = ? AND possible_duplicate_of = ?)
               OR (complaint_id = ? AND possible_duplicate_of = ?)""",
            (complaint_id, o["id"], o["id"], complaint_id))
        if exists:
            continue
        score, _ = similarity(c, o)
        if score >= DUPLICATE_THRESHOLD:
            execute("INSERT INTO duplicate_links (complaint_id, possible_duplicate_of, similarity) VALUES (?,?,?)",
                    (complaint_id, o["id"], score))
            found.append((o["id"], score))
            notify_admins(f"Possible duplicate: {c['complaint_code']} looks similar to {o['complaint_code']} "
                          f"({round(score * 100)}% match). Please review.", complaint_id)
            log_activity(None, "duplicate_flagged", "complaint", complaint_id, f"similar to {o['complaint_code']} ({score})")
    return found


_PAIR_SQL = """
    SELECT l.id AS link_id, l.similarity, l.review_status,
           a.id AS a_id, a.complaint_code AS a_code, a.description AS a_desc, a.status AS a_status,
           a.block AS a_block, a.floor AS a_floor, a.flat_no AS a_flat, a.building AS a_building,
           b.id AS b_id, b.complaint_code AS b_code, b.description AS b_desc, b.status AS b_status,
           b.block AS b_block, b.floor AS b_floor, b.flat_no AS b_flat
    FROM duplicate_links l JOIN complaints a ON a.id = l.complaint_id JOIN complaints b ON b.id = l.possible_duplicate_of
"""


def pending_pairs() -> list[dict]:
    return query(_PAIR_SQL + " WHERE l.review_status = 'pending' ORDER BY l.similarity DESC")


def pairs_for_complaint(complaint_id: int) -> list[dict]:
    return query(_PAIR_SQL + " WHERE l.review_status = 'pending' AND (a.id = ? OR b.id = ?)", (complaint_id, complaint_id))


def review(link_id: int, decision: str, admin_id: int):
    """decision: 'confirmed' or 'dismissed'. Records the admin's decision; never merges or deletes anything."""
    if decision not in ("confirmed", "dismissed"):
        return False, "Unknown decision."
    row = query_one("SELECT * FROM duplicate_links WHERE id = ?", (link_id,))
    if not row:
        return False, "Not found."
    execute("UPDATE duplicate_links SET review_status = ? WHERE id = ?", (decision, link_id))
    log_activity(admin_id, f"duplicate_{decision}", "complaint", row["complaint_id"],
                 f"with complaint {row['possible_duplicate_of']}")
    return True, "Marked as a duplicate." if decision == "confirmed" else "Marked as not a duplicate."
