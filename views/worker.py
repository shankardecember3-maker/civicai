"""Worker dashboard: respond to assignments, post progress, complete work."""
import streamlit as st

from services import notifications as nt
from services import worker_tasks as wt
from services.auth import get_worker_profile
from ui.components import complaint_card, complaint_details, notifications_panel, stat_row

ACTIONS = {
    "Progress update (work continues)": "progress",
    "I need further inspection": "inspection",
    "Work is completed": "complete",
}


def render(user: dict) -> None:
    if user["role"] != "worker":
        st.error("Access denied.")
        return

    flash = st.session_state.pop("flash", None)
    if flash:
        (st.success if flash[0] else st.error)(flash[1])

    profile = get_worker_profile(user["id"])
    tasks = wt.list_tasks(profile["id"])
    new = [t for t in tasks if t["assignment_status"] == "pending"]
    active = [t for t in tasks if t["assignment_status"] == "accepted"]
    done = [t for t in tasks if t["assignment_status"] == "completed"]
    unread = nt.unread_count(user["id"])

    stat_row([(len(new), "New"), (len(active), "In progress"), (len(done), "Completed")])
    st.caption(f"{profile['department_name']} · {profile['assigned_building'] or 'All buildings'}"
               + ("" if profile["is_available"] else " · currently marked unavailable"))

    tab_tasks, tab_done, tab_notif = st.tabs(
        [f"My tasks ({len(new) + len(active)})", "Completed", f"Notifications ({unread})" if unread else "Notifications"])

    with tab_tasks:
        if not new and not active:
            st.info("No open tasks. New assignments from the admin will appear here.")
        for t in new + active:
            _task(t, user)

    with tab_done:
        if not done:
            st.info("Nothing completed yet.")
        for t in done:
            complaint_card(t)
            with st.expander("View details"):
                complaint_details(t, audience="staff")

    with tab_notif:
        notifications_panel(user["id"])


def _done(result) -> None:
    st.session_state["flash"] = result
    st.rerun()


def _task(t: dict, user: dict) -> None:
    aid = t["assignment_id"]
    pending = t["assignment_status"] == "pending"
    complaint_card(t)
    with st.expander("New assignment: please respond" if pending else "Update this job", expanded=pending):
        complaint_details(t, audience="staff")
        if t.get("due_at"):
            st.caption(f"Target completion: {t['due_at'][:16]}")
        st.divider()

        if pending:
            reason = st.text_input("Reason (required only if you reject)", key=f"reason_{aid}")
            b1, b2 = st.columns(2)
            if b1.button("Accept task", key=f"accept_{aid}", type="primary"):
                _done(wt.accept(aid, user))
            if b2.button("Reject task", key=f"reject_{aid}"):
                _done(wt.reject(aid, user, reason))
            return

        with st.form(f"update_{aid}", clear_on_submit=True):
            note = st.text_area("What did you do or find?", key=f"note_{aid}", height=100,
                                placeholder="Example: Replaced the damaged pipe joint. Ceiling needs repainting after it dries.")
            photo = st.file_uploader("Photo of the work (optional)", type=["jpg", "jpeg", "png"], key=f"photo_{aid}")
            choice = st.radio("This update is...", list(ACTIONS), key=f"action_{aid}")
            confirm = st.checkbox("I confirm the work is fully completed (only needed for 'Work is completed')",
                                  key=f"confirm_{aid}")
            if st.form_submit_button("Post update"):
                with st.spinner("Posting..."):
                    result = wt.post_update(aid, user, note, ACTIONS[choice], photo, confirm)
                _done(result)
