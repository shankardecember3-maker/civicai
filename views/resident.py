"""Resident dashboard: submit complaints, track them, read notifications."""
import streamlit as st

from config import MAX_FILES_PER_COMPLAINT
from services import complaints as cs
from services import notifications as nt
from services import triage
from services.auth import get_resident_profile
from services.uploads import save_upload
from ui.components import complaint_card, complaint_details


def render(user: dict) -> None:
    if user["role"] != "resident":  # safety check: wrong role never sees this page
        st.error("Access denied.")
        return

    profile = get_resident_profile(user["id"])
    unread = nt.unread_count(user["id"])
    bell = f"Notifications ({unread})" if unread else "Notifications"

    tab_new, tab_mine, tab_notif = st.tabs(["New complaint", "My complaints", bell])

    # ---------------- New complaint ----------------
    with tab_new:
        st.subheader("Report a problem")
        st.caption("Describe the issue in English. Add a photo if you can; it helps us fix it faster.")
        with st.form("new_complaint", clear_on_submit=True):
            description = st.text_area(
                "What is the problem?", height=120,
                placeholder="Example: Water is leaking from the bathroom ceiling and dripping onto the floor.",
            )
            c1, c2 = st.columns(2)
            building = c1.text_input("Building", value=profile["building"])
            block = c2.text_input("Block / Wing", value=profile["block"])
            c3, c4 = st.columns(2)
            floor = c3.text_input("Floor", value=profile["floor"])
            flat_no = c4.text_input("Flat number", value=profile["flat_no"])
            location_note = st.text_input("Exact location (optional)", placeholder="e.g. Master bathroom, near the window")
            files = st.file_uploader(
                f"Photos or short videos (up to {MAX_FILES_PER_COMPLAINT})",
                type=["jpg", "jpeg", "png", "mp4", "mov"], accept_multiple_files=True,
            )
            submitted = st.form_submit_button("Submit complaint")

        if submitted:
            if not all(x.strip() for x in (building, block, floor, flat_no)):
                st.error("Please fill in building, block, floor and flat number.")
            elif len(files) > MAX_FILES_PER_COMPLAINT:
                st.error(f"Please upload at most {MAX_FILES_PER_COMPLAINT} files.")
            else:
                saved, errors = [], []
                for f in files:
                    path, ftype, err = save_upload(f)
                    (errors if err else saved).append(err or (path, ftype))
                if errors:
                    st.error("\n\n".join(errors))
                else:
                    try:
                        cid, code = cs.create_complaint(
                            profile["resident_id"], user["id"], description,
                            building, block, floor, flat_no, location_note, saved,
                        )
                        with st.spinner("Analysing your complaint with AI..."):
                            analysis = triage.run_analysis(cid)  # never raises; falls back to rules
                        st.success(f"Complaint submitted. Your complaint ID is **{code}**.")
                        if analysis:
                            st.caption(f"Category: {analysis['category']} · Priority: {analysis['priority']}")
                    except ValueError as e:
                        st.error(str(e))

    # ---------------- My complaints ----------------
    with tab_mine:
        mine = cs.list_for_resident(profile["resident_id"])
        if not mine:
            st.info("You have not submitted any complaints yet.")
        for c in mine:
            complaint_card(c)
            with st.expander("View details and progress"):
                complaint_details(c)

    # ---------------- Notifications ----------------
    with tab_notif:
        items = nt.get_notifications(user["id"])
        if not items:
            st.info("No notifications yet.")
        else:
            for n in items:
                cls = "notif read" if n["is_read"] else "notif"
                st.markdown(
                    f'<div class="{cls}">{_esc(n["message"])}<div class="t">{n["created_at"][:16]}</div></div>',
                    unsafe_allow_html=True,
                )
            if unread and st.button("Mark all as read"):
                nt.mark_all_read(user["id"])
                st.rerun()


def _esc(text: str) -> str:
    from html import escape
    return escape(text)
