"""Glue code: run AI on a complaint, save the result, update the complaint."""
import json

from database.db import execute, log_activity, query_one
from services import ai_service
from services import complaints as cs
from services import duplicates
from services.notifications import notify_admins


def get_analysis(complaint_id: int):
    """Latest analysis for a complaint (or None), with the stored priority note unpacked."""
    row = query_one("SELECT * FROM ai_analyses WHERE complaint_id = ? ORDER BY id DESC LIMIT 1", (complaint_id,))
    if not row:
        return None
    extra = {}
    try:
        extra = json.loads(row["raw_json"] or "{}")
    except ValueError:
        pass
    row["priority_note"] = extra.get("priority_note", "")
    row["fallback_reason"] = extra.get("fallback_reason", "")
    row["model_used"] = extra.get("model_used", "")
    row["skills_list"] = [s for s in (row["required_skills"] or "").split(",") if s]
    return row


def run_analysis(complaint_id: int, user_id=None):
    """Analyse one complaint. Never raises: a failure here must not break complaint submission."""
    try:
        c = query_one("SELECT * FROM complaints WHERE id = ?", (complaint_id,))
        if not c:
            return None
        photos = [a["file_path"] for a in cs.get_attachments(complaint_id) if a["file_type"] == "image"]
        result = ai_service.analyze_complaint(
            c["description"], c["building"], c["block"], c["floor"], c["flat_no"], c["location_note"] or "", photos)

        final_priority, note = ai_service.apply_priority_rules(c["description"], result["priority"])

        execute(
            """INSERT INTO ai_analyses (complaint_id, raw_json, problem, category, subcategory, location, severity,
                                        priority, department, required_skills, summary, recommended_action, used_fallback)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (complaint_id,
             json.dumps({"priority_note": note, "fallback_reason": result["fallback_reason"], "model_output": result["raw"],
                         "model_used": result.get("model_used", "")}),
             result["problem"], result["category"], result["subcategory"], result["location"], result["severity"],
             final_priority, result["category"], ",".join(result["required_skills"]),
             result["summary"], result["recommended_action"], result["used_fallback"]),
        )

        # Apply to the complaint (the admin can still override all of this)
        dept = query_one("SELECT id FROM departments WHERE name = ?", (result["category"],))
        execute("UPDATE complaints SET category = ? WHERE id = ?", (result["category"], complaint_id))
        if dept:
            cs.set_department(complaint_id, dept["id"], user_id)
        cs.set_priority(complaint_id, final_priority, user_id, f"AI triage. {note}")
        notify_admins(f"New {final_priority} complaint {c['complaint_code']}: {result['category']}.", complaint_id)
        try:
            duplicates.find_duplicates(complaint_id)   # flags suspects for the admin; never merges
        except Exception:
            pass
        log_activity(user_id, "ai_analysis", "complaint", complaint_id,
                     f"{result['category']} / {final_priority} / {'rule-based fallback' if result['used_fallback'] else 'Gemini'}")
        return get_analysis(complaint_id)
    except Exception as e:  # safety net
        log_activity(user_id, "ai_analysis_failed", "complaint", complaint_id, f"{type(e).__name__}: {e}"[:200])
        return None
