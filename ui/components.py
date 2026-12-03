"""Reusable pieces of interface: badges, complaint cards, stat boxes, notifications."""
from html import escape

import streamlit as st

from services import complaints as cs
from services import notifications as nt
from services import worker_tasks as wt
from services.uploads import full_path
from ui.styles import PRIORITY_COLORS, STATUS_COLORS


def status_badge(status: str) -> str:
    fg, bg = STATUS_COLORS.get(status, ("#334155", "#E2E8F0"))
    return f'<span class="badge" style="color:{fg};background:{bg}">{escape(status)}</span>'


def priority_badge(priority: str) -> str:
    fg, bg = PRIORITY_COLORS.get(priority, ("#334155", "#E2E8F0"))
    return f'<span class="badge" style="color:{fg};background:{bg}">{escape(priority)}</span>'


def stat_row(items: list) -> None:
    """A row of number boxes that stays on ONE line, even on a phone. items = [(value, label), ...]"""
    boxes = "".join(f'<div class="stat"><div class="n">{escape(str(n))}</div><div class="l">{escape(label)}</div></div>'
                    for n, label in items)
    st.markdown(f'<div class="stat-row">{boxes}</div>', unsafe_allow_html=True)


@st.fragment(run_every="10s")
def live_banner(user_id: int) -> None:
    """Checks for new notifications every 10 seconds WITHOUT redrawing the page (so nobody loses what they are typing).
    If something new arrived it shows a bar with a Refresh button."""
    current = nt.unread_count(user_id)
    seen = st.session_state.get("seen_unread", current)
    if current > seen:
        st.info(f"{current - seen} new update(s) for you.")
        if st.button("Refresh now", key="live_refresh"):
            st.rerun()


def complaint_card(c: dict, show_resident: bool = False) -> None:
    """Draws one complaint as a card. User text is escaped so it cannot inject HTML."""
    desc = c["description"]
    short = desc if len(desc) <= 140 else desc[:140] + "..."
    overdue = '<span class="badge overdue">Overdue</span>' if cs.is_overdue(c) else ""
    dept = escape(c["department_name"]) if c.get("department_name") else "Not assigned yet"
    who = f" · {escape(c['resident_name'])}" if show_resident else ""
    st.markdown(
        f"""<div class="card">
          <div class="top"><span class="code">{escape(str(c['complaint_code']))}</span>
            <span>{overdue}{priority_badge(c['priority'])}{status_badge(c['status'])}</span></div>
          <div class="desc">{escape(short)}</div>
          <div class="meta">{escape(c['building'])} · {escape(c['block'])} · Floor {escape(c['floor'])} · Flat {escape(c['flat_no'])}{who}<br>
            Department: {dept} · Submitted {escape(c['created_at'][:16])}</div>
        </div>""",
        unsafe_allow_html=True,
    )


def complaint_details(c: dict, audience: str = "resident") -> None:
    """Description, photos, work updates and timeline.
    audience='resident' shows friendly messages; 'staff' (admin/worker) shows the worker's own notes + AI summary."""
    st.write(c["description"])
    if c.get("location_note"):
        st.caption(f"Location note: {c['location_note']}")

    for a in cs.get_attachments(c["id"]):
        path = full_path(a["file_path"])
        if not path.exists():
            continue
        if a["file_type"] == "image":
            st.image(str(path), width="stretch")
        else:
            st.video(str(path))

    updates = wt.get_updates(c["id"])
    if updates:
        st.markdown("**Updates from the maintenance team**" if audience == "resident" else "**Work updates**")
        for u in updates:
            when = u["created_at"][:16]
            if audience == "resident":
                st.markdown(f"- `{when}` {u['resident_message']}")
            else:
                st.markdown(f"- `{when}` **{u['worker_name']}:** {u['comment']}")
                st.caption(f"AI summary: {u['ai_summary']} · Done: {u['ai_completed_work']} · "
                           f"Pending: {u['ai_pending_work']} · AI suggested status: {u['ai_suggested_status']}")
            if u.get("photo_path") and full_path(u["photo_path"]).exists():
                st.image(str(full_path(u["photo_path"])), width="stretch")

    st.markdown("**Progress timeline**")
    for h in cs.get_history(c["id"]):
        who = h.get("changed_by_name") or "System"
        reason = f" — {h['reason']}" if h.get("reason") else ""
        st.markdown(f"- `{h['created_at'][:16]}` **{h['new_status']}** by {who}{reason}")


def notifications_panel(user_id: int) -> None:
    """The inbox. Used by worker and admin (the resident screen has its own copy)."""
    items = nt.get_notifications(user_id)
    unread = nt.unread_count(user_id)
    if not items:
        st.info("No notifications yet.")
        return
    for n in items:
        cls = "notif read" if n["is_read"] else "notif"
        st.markdown(f'<div class="{cls}">{escape(n["message"])}<div class="t">{n["created_at"][:16]}</div></div>',
                    unsafe_allow_html=True)
    if unread and st.button("Mark all as read", key=f"readall_{user_id}"):
        nt.mark_all_read(user_id)
        st.rerun()
