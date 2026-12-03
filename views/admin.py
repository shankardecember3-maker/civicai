"""Administrator dashboard: overview, complaints + assignment, workers, departments, residents, activity."""
import pandas as pd
import streamlit as st

from config import GEMINI_MODEL, PRIORITIES, STATUSES
from services import allocation
from services import ai_service
from services import analytics as an
from services import duplicates as dup
from services import escalation
from services import assignments as asg
from services import complaints as cs
from services import management as mg
from services import notifications as nt
from services import triage
from ui.styles import CHART
from ui.components import complaint_card, complaint_details, notifications_panel, stat_row


def render(user: dict) -> None:
    if user["role"] != "admin":
        st.error("Access denied.")
        return

    # Message left by the previous action (shown once, then removed)
    flash = st.session_state.pop("flash", None)
    if flash:
        (st.success if flash[0] else st.error)(flash[1])

    unread = nt.unread_count(user["id"])
    t_over, t_comp, t_work, t_dept, t_res, t_act, t_alert = st.tabs(
        ["Overview", "Complaints", "Workers", "Departments", "Residents", "Activity",
         f"Alerts ({unread})" if unread else "Alerts"])
    with t_over:
        _overview()
    with t_comp:
        _complaints(user)
    with t_work:
        _workers(user)
    with t_dept:
        _departments(user)
    with t_res:
        _residents(user)
    with t_act:
        _activity()
    with t_alert:
        notifications_panel(user["id"])


def _done(result) -> None:
    """Remember the result message and redraw the page so tables show the new data."""
    st.session_state["flash"] = result
    st.rerun()


# ---------------------------------------------------------------- Overview
def _overview() -> None:
    allc = cs.list_all()
    df = an.complaints_df()
    k = an.kpis()
    pending = int(df["status"].isin(["Submitted", "Assigned"]).sum())
    ongoing = int(df["status"].isin(["Accepted", "In Progress", "Needs Inspection"]).sum())
    done = int((df["status"] == "Completed").sum())
    overdue = sum(1 for c in allc if cs.is_overdue(c))

    stat_row([(pending, "Pending"), (ongoing, "Ongoing"), (done, "Completed"), (overdue, "Overdue")])
    avg = f"{k['avg_resolution_h']} h" if k["avg_resolution_h"] is not None else "-"
    rate = f"{k['ai_assignment_rate']}%" if k["ai_assignment_rate"] is not None else "-"
    stat_row([(avg, "Avg fix time"), (rate, "AI picks used"), (k["escalations"], "Escalated"),
              (k["duplicates_pending"], "Duplicates")])
    if k["ai_analyses"]:
        st.caption(f"AI analyses so far: {k['ai_analyses']} ({k['ai_gemini']} by Gemini, "
                   f"{k['ai_analyses'] - k['ai_gemini']} by the rule-based fallback).")

    with st.expander("AI connection"):
        st.caption(f"Model: {GEMINI_MODEL} · API key found: {'yes' if ai_service.GEMINI_API_KEY else 'no'}")
        if st.button("Test Gemini connection", key="test_gemini"):
            with st.spinner("Contacting Gemini..."):
                ok, msg = ai_service.test_connection()
            (st.success if ok else st.error)(msg)

    st.markdown("#### Needs attention")
    items = escalation.attention_items()
    if not items:
        st.success("Nothing needs attention right now.")
    for item in items[:5]:
        complaint_card(item["complaint"])
        st.caption("  ·  ".join(item["reasons"]))
    if len(items) > 5:
        st.caption(f"... and {len(items) - 5} more. Use the Complaints tab filters.")

    if df.empty:
        st.info("No complaints yet. Log in as a resident to submit one.")
        return
    st.markdown("#### Complaints by category")
    st.bar_chart(an.by_category(df), color=CHART)
    st.markdown("#### Complaints by building")
    st.bar_chart(an.by_building(df), color=CHART)
    st.markdown("#### Complaints per day")
    st.line_chart(an.daily_trend(df), color=CHART)
    load = an.worker_load()
    if len(load):
        st.markdown("#### Worker workload (open tasks)")
        st.bar_chart(load, color=CHART)
    st.markdown("#### Complaints by priority")
    st.bar_chart(an.by_priority(df), color=CHART)


# ---------------------------------------------------------------- Complaints
def _duplicate_pair(p: dict, user: dict) -> None:
    st.markdown(f"**{p['a_code']}** and **{p['b_code']}** · {round(p['similarity'] * 100)}% similar")
    c1, c2 = st.columns(2)
    for col, code, desc, status, block, floor, flat in (
            (c1, p["a_code"], p["a_desc"], p["a_status"], p["a_block"], p["a_floor"], p["a_flat"]),
            (c2, p["b_code"], p["b_desc"], p["b_status"], p["b_block"], p["b_floor"], p["b_flat"])):
        col.caption(f"{code} · {status}\n\n{desc[:140]}\n\n{block}, floor {floor}, flat {flat}")
    b1, b2 = st.columns(2)
    if b1.button("Confirm duplicate", key=f"dupc_{p['link_id']}"):
        _done(dup.review(p["link_id"], "confirmed", user["id"]))
    if b2.button("Not a duplicate", key=f"dupd_{p['link_id']}"):
        _done(dup.review(p["link_id"], "dismissed", user["id"]))
    st.divider()


def _complaints(user: dict) -> None:
    allc = cs.list_all()
    pairs = dup.pending_pairs()
    if pairs:
        with st.expander(f"Suspected duplicates to review ({len(pairs)})", expanded=True):
            st.caption("Nothing is merged automatically. You decide.")
            for p in pairs:
                _duplicate_pair(p, user)
    c1, c2 = st.columns(2)
    f_status = c1.selectbox("Status", ["All"] + STATUSES, key="f_status")
    f_pri = c2.selectbox("Priority", ["All"] + PRIORITIES, key="f_pri")
    only_overdue = st.checkbox("Show overdue only")

    shown = [c for c in allc
             if (f_status == "All" or c["status"] == f_status)
             and (f_pri == "All" or c["priority"] == f_pri)
             and (not only_overdue or cs.is_overdue(c))]
    st.caption(f"{len(shown)} complaint(s)")
    if not shown:
        st.info("Nothing matches these filters.")

    for c in shown:
        complaint_card(c, show_resident=True)
        with st.expander("Details and assignment"):
            complaint_details(c, audience="staff")
            st.divider()
            _assignment_panel(c, user)


def _ai_panel(c: dict, user: dict):
    """Shows what the AI found. Returns the analysis (or None)."""
    cid = c["id"]
    a = triage.get_analysis(cid)
    if a:
        source = "Rule-based fallback" if a["used_fallback"] else f"Gemini AI ({a.get('model_used') or 'model not recorded'})"
        st.markdown(f"#### AI analysis  ·  _{source}_")
        st.markdown(
            f"**Problem:** {a['problem']}  \n"
            f"**Category:** {a['category']} › {a['subcategory']}  \n"
            f"**Location:** {a['location']}  \n"
            f"**Severity:** {a['severity']}  ·  **Recommended priority:** {a['priority']}  \n"
            f"**Skills needed:** {', '.join(a['skills_list']) or 'none specified'}  \n"
            f"**Summary:** {a['summary']}  \n"
            f"**Recommended action:** {a['recommended_action']}")
        st.caption(a["priority_note"])
        if a["used_fallback"] and a["fallback_reason"]:
            st.caption(f"Gemini was not used: {a['fallback_reason']}")
    else:
        st.warning("No AI analysis for this complaint yet.")
    label = "Re-run AI analysis (resets priority to the AI recommendation)" if a else "Run AI analysis"
    if st.button(label, key=f"ai_{cid}"):
        with st.spinner("Analysing..."):
            triage.run_analysis(cid, user["id"])
        _done((True, "AI analysis updated."))
    return a


def _recommendation_panel(c: dict, a: dict, user: dict) -> None:
    """Deterministic worker recommendation with a visible explanation."""
    cid = c["id"]
    if not c.get("department_id"):
        st.info("Choose a department below to get a worker recommendation.")
        return
    ranking, best = allocation.recommend(c, a["skills_list"] if a else [])
    st.markdown("#### Recommended worker")
    if not best:
        st.warning(f"No eligible worker in {c['department_name']} right now (all unavailable or at full workload). "
                   "Pick someone manually below or free up a worker.")
    else:
        w = best["worker"]
        st.success(f"**{w['full_name']}**  ·  score {best['score']:g} / 100")
        for line in allocation.explain(best):
            st.markdown(f"- {line}")
        cur = asg.current_assignment(cid)
        if not (cur and cur["worker_id"] == w["worker_id"] and cur["status"] != "rejected"):
            if st.button(f"Assign {w['full_name']} (recommended)", key=f"rec_{cid}", type="primary"):
                _done(asg.assign_worker(cid, w["worker_id"], user["id"], ai_recommended=True,
                                        score_breakdown=allocation.breakdown_for_storage(best)))
    if len(ranking) > 1:
        with st.expander("All candidates in this department"):
            rows = [{"Worker": r["worker"]["full_name"], "Score": r["score"],
                     "Status": "; ".join(r["reasons"]) or "Eligible"} for r in ranking]
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


def _assignment_panel(c: dict, user: dict) -> None:
    cid = c["id"]
    for p in dup.pairs_for_complaint(cid):
        other = p["b_code"] if p["a_id"] == cid else p["a_code"]
        st.warning(f"Possible duplicate of {other} ({round(p['similarity'] * 100)}% similar). Review it at the top of this tab.")
    a = _ai_panel(c, user)
    st.divider()
    cur = asg.current_assignment(cid)
    for h in asg.assignment_history(cid):
        if h["status"] == "rejected":
            st.error(f"Rejected by **{h['worker_name']}**: {h['reject_reason']}")
    if c["status"] == "Needs Inspection":
        st.warning("The worker has requested further inspection on this complaint.")
    if cur:
        st.info(f"Assigned to **{cur['worker_name']}** ({cur['department_name']}) · task status: {cur['status']}"
                + (" · chosen by AI recommendation" if cur["ai_recommended"] else " · chosen manually (override)"))
    if c["status"] == "Completed":
        st.success("This complaint is completed.")
        return

    _recommendation_panel(c, a, user)
    st.divider()

    # Priority override (admin always has the final word)
    st.markdown("#### Admin controls")
    p1, p2 = st.columns([3, 2])
    new_p = p1.selectbox("Priority", PRIORITIES, index=PRIORITIES.index(c["priority"]), key=f"pri_{cid}")
    p2.write("")
    p2.write("")
    if p2.button("Save priority", key=f"savepri_{cid}") and new_p != c["priority"]:
        cs.set_priority(cid, new_p, user["id"], "Changed by admin (override)")
        _done((True, f"Priority changed to {new_p}."))

    # Manual choice: department -> worker (outside a form so the worker list updates live)
    depts = mg.list_departments()
    names = [d["name"] for d in depts]
    default = names.index(c["department_name"]) if c.get("department_name") in names else 0
    dept_name = st.selectbox("Department", names, index=default, key=f"dept_{cid}")
    dept = next(d for d in depts if d["name"] == dept_name)

    workers = [w for w in asg.list_workers() if w["department_id"] == dept["id"]]
    if not workers:
        st.warning("No workers in this department yet. Add one in the Workers tab.")
        return

    def label(w):
        flag = "" if w["is_available"] else " [unavailable]"
        area = w["assigned_building"] or "all buildings"
        return f"{w['full_name']} · {w['active_tasks']}/{w['max_active_tasks']} tasks · {area}{flag}"

    labels = {label(w): w for w in workers}
    choice = st.selectbox("Worker (manual override)", list(labels), key=f"worker_{cid}")
    verb = "Reassign" if cur else "Assign"
    if st.button(f"{verb} manually", key=f"assign_{cid}"):
        ok, msg = asg.assign_worker(cid, labels[choice]["worker_id"], user["id"])
        _done((ok, msg))


# ---------------------------------------------------------------- Workers
def _workers(user: dict) -> None:
    workers = asg.list_workers(only_active_accounts=False)
    if workers:
        df = pd.DataFrame(workers)
        df["available"] = df["is_available"].map({1: "Yes", 0: "No"})
        df["account"] = df["is_active"].map({1: "Active", 0: "Disabled"})
        df["tasks"] = df["active_tasks"].astype(str) + "/" + df["max_active_tasks"].astype(str)
        st.dataframe(
            df[["full_name", "department_name", "skills", "assigned_building", "tasks", "available", "account"]]
            .rename(columns={"full_name": "Name", "department_name": "Department", "skills": "Skills",
                             "assigned_building": "Building", "tasks": "Open tasks",
                             "available": "Available", "account": "Account"}),
            hide_index=True, width="stretch")

    depts = mg.list_departments()
    dept_names = [d["name"] for d in depts]
    dept_id = {d["name"]: d["id"] for d in depts}

    with st.expander("Add a new worker"):
        with st.form("add_worker", clear_on_submit=True):
            name = st.text_input("Full name")
            email = st.text_input("Email")
            pw = st.text_input("Temporary password (min 8 characters)", type="password")
            dept = st.selectbox("Department", dept_names)
            skills = st.text_input("Skills (comma separated)", placeholder="pipe repair, leak detection")
            building = st.text_input("Assigned building (leave empty for all)", placeholder="Tower A")
            max_tasks = st.number_input("Maximum open tasks", 1, 20, 5)
            if st.form_submit_button("Add worker"):
                _done(mg.create_worker(name, email, pw, dept_id[dept], skills, building, max_tasks, user["id"]))

    if workers:
        with st.expander("Edit a worker"):
            by_label = {f"{w['full_name']} ({w['department_name']})": w for w in workers}
            w = by_label[st.selectbox("Choose worker", list(by_label))]
            with st.form(f"edit_worker_{w['worker_id']}"):
                dept = st.selectbox("Department", dept_names, index=dept_names.index(w["department_name"]))
                skills = st.text_input("Skills", value=w["skills"])
                building = st.text_input("Assigned building (empty = all)", value=w["assigned_building"] or "")
                max_tasks = st.number_input("Maximum open tasks", 1, 20, int(w["max_active_tasks"]))
                avail = st.checkbox("Currently available for new work", value=bool(w["is_available"]))
                if st.form_submit_button("Save changes"):
                    _done(mg.update_worker(w["worker_id"], dept_id[dept], skills, building, max_tasks, avail, user["id"]))
            if w["is_active"]:
                if st.button("Disable this account", key=f"dis_{w['user_id']}"):
                    _done(mg.set_account_active(w["user_id"], False, user["id"]))
            elif st.button("Re-enable this account", key=f"en_{w['user_id']}"):
                _done(mg.set_account_active(w["user_id"], True, user["id"]))


# ---------------------------------------------------------------- Departments
def _departments(user: dict) -> None:
    depts = mg.list_departments()
    st.dataframe(pd.DataFrame(depts)[["name", "description", "workers", "complaints"]]
                 .rename(columns=str.title), hide_index=True, width="stretch")

    with st.expander("Add a department"):
        with st.form("add_dept", clear_on_submit=True):
            name = st.text_input("Name")
            desc = st.text_input("Description")
            if st.form_submit_button("Add department"):
                _done(mg.add_department(name, desc, user["id"]))

    with st.expander("Edit or delete a department"):
        d = {x["name"]: x for x in depts}[st.selectbox("Choose department", [x["name"] for x in depts])]
        with st.form(f"edit_dept_{d['id']}"):
            name = st.text_input("Name", value=d["name"])
            desc = st.text_input("Description", value=d["description"] or "")
            if st.form_submit_button("Save changes"):
                _done(mg.update_department(d["id"], name, desc, user["id"]))
        if st.button("Delete this department", key=f"deldept_{d['id']}"):
            _done(mg.delete_department(d["id"], user["id"]))


# ---------------------------------------------------------------- Residents
def _residents(user: dict) -> None:
    residents = mg.list_residents()
    if residents:
        df = pd.DataFrame(residents)
        df["flat"] = df["building"] + ", " + df["block"] + ", floor " + df["floor"] + ", flat " + df["flat_no"]
        df["account"] = df["is_active"].map({1: "Active", 0: "Disabled"})
        st.dataframe(df[["full_name", "email", "membership_id", "flat", "complaints", "account"]]
                     .rename(columns={"full_name": "Name", "email": "Email", "membership_id": "Membership ID",
                                      "flat": "Flat", "complaints": "Complaints", "account": "Account"}),
                     hide_index=True, width="stretch")
        with st.expander("Enable or disable a resident account"):
            by_label = {f"{r['full_name']} ({r['membership_id']})": r for r in residents}
            r = by_label[st.selectbox("Choose resident", list(by_label))]
            if r["is_active"]:
                if st.button("Disable account", key=f"disr_{r['user_id']}"):
                    _done(mg.set_account_active(r["user_id"], False, user["id"]))
            elif st.button("Re-enable account", key=f"enr_{r['user_id']}"):
                _done(mg.set_account_active(r["user_id"], True, user["id"]))
    else:
        st.info("No residents registered yet.")

    with st.expander("Add society members (valid membership IDs)"):
        with st.form("add_member", clear_on_submit=True):
            mid = st.text_input("Membership ID", placeholder="SOC-C1-101")
            building = st.text_input("Building", placeholder="Tower C")
            block = st.text_input("Block / Wing", placeholder="Wing 1")
            floor = st.text_input("Floor", placeholder="1")
            flat = st.text_input("Flat number", placeholder="101")
            if st.form_submit_button("Add member"):
                _done(mg.add_member(mid, building, block, floor, flat, user["id"]))
        st.markdown("**Or import many at once from a CSV file**")
        st.caption("Columns: membership_id, building, block, floor, flat_no")
        st.download_button("Download CSV template",
                           data="membership_id,building,block,floor,flat_no\nSOC-C1-101,Tower C,Wing 1,1,101\n",
                           file_name="members_template.csv", mime="text/csv")
        upload = st.file_uploader("CSV file", type=["csv"], key="members_csv")
        if upload is not None and st.button("Import this file", key="import_csv"):
            added, problems = mg.import_members(upload.getvalue().decode("utf-8", errors="replace"), user["id"])
            note = f"{added} member(s) added."
            if problems:
                note += f" {len(problems)} problem(s): " + "; ".join(problems[:4])
            _done((added > 0 or not problems, note))

    with st.expander("Membership IDs not yet registered"):
        free = mg.unclaimed_members()
        st.write(", ".join(m["membership_id"] for m in free) if free else "All IDs are registered.")


# ---------------------------------------------------------------- Activity
def _activity() -> None:
    rows = mg.recent_activity()
    if not rows:
        st.info("No activity yet.")
        return
    df = pd.DataFrame(rows)
    df["created_at"] = df["created_at"].str[:16]
    st.dataframe(df.rename(columns={"created_at": "When", "who": "Who", "action": "Action",
                                    "entity": "On", "entity_id": "ID", "details": "Details"}),
                 hide_index=True, width="stretch")
