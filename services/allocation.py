"""Worker allocation engine. 100% deterministic Python, no AI involved in the choice.

The AI only tells us the department and the skills needed. This file scores the workers.

Score (max 100):
  Skills match ........ 40  (how many of the required skills the worker has)
  Current workload .... 25  (fewer open tasks = more points)
  Area ................ 20  (assigned to this building = 20, works anywhere = 10, other building = 0)
  Nearby open tasks ... 15  (already has an open task in the same building/block = less travel)
A worker is EXCLUDED (never recommended) if unavailable, at maximum workload, or already rejected this complaint.
"""
import re

from database.db import query
from services import assignments as asg

W_SKILL, W_LOAD, W_AREA, W_NEAR = 40, 25, 20, 15


def _words(text: str) -> set:
    return set(re.findall(r"[a-z]+", text.lower()))


def _skill_matches(required: str, worker_skills: list[str]) -> bool:
    """A required skill matches if a worker skill is the same or shares a meaningful word."""
    req_words = _words(required)
    for s in worker_skills:
        if required.lower() == s.lower() or (req_words & _words(s)):
            return True
    return False


def _nearby_open_tasks(worker_id: int, building: str, block: str) -> tuple[int, int]:
    """(open tasks in same building, open tasks in same building AND block)"""
    rows = query(
        """SELECT c.building, c.block FROM assignments a JOIN complaints c ON c.id = a.complaint_id
           WHERE a.worker_id = ? AND a.status IN ('pending','accepted') AND c.status != 'Completed'""",
        (worker_id,))
    same_b = sum(1 for r in rows if r["building"].strip().lower() == building.strip().lower())
    same_bb = sum(1 for r in rows if r["building"].strip().lower() == building.strip().lower()
                  and r["block"].strip().lower() == block.strip().lower())
    return same_b, same_bb


def rank_workers(complaint: dict, required_skills: list[str]) -> list[dict]:
    """Returns every worker in the complaint's department, best first.
    Each item has: worker, score, excluded (bool), reasons (list of text), breakdown (dict)."""
    if not complaint.get("department_id"):
        return []
    rejected_by = {r["worker_id"] for r in query(
        "SELECT worker_id FROM assignments WHERE complaint_id = ? AND status = 'rejected'", (complaint["id"],))}

    results = []
    for w in asg.list_workers():
        if w["department_id"] != complaint["department_id"]:
            continue
        reasons, breakdown, excluded = [], {}, False

        if not w["is_available"]:
            excluded = True
            reasons.append("Excluded: marked unavailable")
        if w["active_tasks"] >= w["max_active_tasks"]:
            excluded = True
            reasons.append(f"Excluded: at maximum workload ({w['active_tasks']}/{w['max_active_tasks']})")
        if w["worker_id"] in rejected_by:
            excluded = True
            reasons.append("Excluded: already rejected this complaint")

        # 1. Skills
        skills = [s.strip() for s in w["skills"].split(",") if s.strip()]
        if required_skills:
            matched = [r for r in required_skills if _skill_matches(r, skills)]
            pts = round(W_SKILL * len(matched) / len(required_skills), 1)
            detail = f"{len(matched)} of {len(required_skills)} required skills" + (f" ({', '.join(matched)})" if matched else "")
        else:
            pts, detail = W_SKILL / 2, "no specific skills required"
        breakdown["Skills"] = (pts, W_SKILL, detail)

        # 2. Workload
        pts = round(W_LOAD * max(0, 1 - w["active_tasks"] / max(w["max_active_tasks"], 1)), 1)
        breakdown["Workload"] = (pts, W_LOAD, f"{w['active_tasks']} of {w['max_active_tasks']} tasks in progress")

        # 3. Area
        area = (w["assigned_building"] or "").strip().lower()
        if area and area == complaint["building"].strip().lower():
            pts, detail = W_AREA, f"assigned to {complaint['building']}"
        elif not area:
            pts, detail = W_AREA / 2, "covers all buildings"
        else:
            pts, detail = 0, f"assigned to {w['assigned_building']}, not {complaint['building']}"
        breakdown["Area"] = (pts, W_AREA, detail)

        # 4. Existing assignments nearby
        same_b, same_bb = _nearby_open_tasks(w["worker_id"], complaint["building"], complaint["block"])
        if same_bb:
            pts, detail = W_NEAR, f"already has {same_bb} open task(s) in the same block"
        elif same_b:
            pts, detail = W_NEAR * 2 / 3, f"already has {same_b} open task(s) in the same building"
        else:
            pts, detail = 0, "no open tasks nearby"
        breakdown["Nearby work"] = (pts, W_NEAR, detail)

        total = round(sum(v[0] for v in breakdown.values()), 1)
        results.append({"worker": w, "score": total, "excluded": excluded, "reasons": reasons, "breakdown": breakdown})

    # Eligible workers first, then by score; ties -> fewer open tasks, then name (always the same order)
    results.sort(key=lambda r: (r["excluded"], -r["score"], r["worker"]["active_tasks"], r["worker"]["full_name"]))
    return results


def recommend(complaint: dict, required_skills: list[str]):
    """Best eligible worker or None. Returns (ranking, best)."""
    ranking = rank_workers(complaint, required_skills)
    best = next((r for r in ranking if not r["excluded"]), None)
    return ranking, best


def explain(entry: dict) -> list[str]:
    """Human-readable lines for the admin: why this worker?"""
    lines = [f"{name}: {pts:g}/{mx} — {detail}" for name, (pts, mx, detail) in entry["breakdown"].items()]
    return lines + entry["reasons"]


def breakdown_for_storage(entry: dict) -> dict:
    return {"total": entry["score"],
            "parts": {k: {"points": v[0], "max": v[1], "detail": v[2]} for k, v in entry["breakdown"].items()}}
