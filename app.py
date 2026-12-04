"""CivicAI entry point. Start the app with:  streamlit run app.py"""
from html import escape

import streamlit as st

from config import APP_NAME, DEMO_MODE
from database.db import init_db, query
from database.seed import seed
from services import auth, escalation
from services import notifications as nt
from ui.components import live_banner
from ui import remember
from ui.styles import inject_css
from views import admin, resident, worker

st.set_page_config(page_title=APP_NAME, page_icon="🏢", layout="centered")
inject_css()

# Create tables. In demo mode the very first run also fills in demo data.
init_db()
if not query("SELECT id FROM users LIMIT 1"):
    if DEMO_MODE:
        # First start of a demo: accounts plus 14 fictional complaints so no screen looks empty.
        from services import ai_service
        _key = ai_service.GEMINI_API_KEY
        try:
            from database.demo_data import build      # importing it switches Gemini off while it builds...
            build()
        except Exception:
            init_db()
            if not query("SELECT id FROM users LIMIT 1"):
                seed()                                # ...fall back to accounts only if the full demo fails
        finally:
            ai_service.GEMINI_API_KEY = _key          # ...so switch it back on for the running app
    else:
        st.error("No administrator exists yet. Stop the app and run:  python -m database.seed --minimal")
        st.stop()


def login_screen() -> None:
    st.markdown(f'<div class="login-hero"><div class="brand">{APP_NAME}</div>'
                '<div class="tag">Residential society maintenance, handled intelligently.</div></div>',
                unsafe_allow_html=True)
    tab_login, tab_register = st.tabs(["Log in", "Register"])

    with tab_login:
        with st.form("login"):
            email = st.text_input("Email")
            password = st.text_input("Password", type="password")
            keep = st.checkbox("Keep me signed in on this phone", value=True)
            go = st.form_submit_button("Log in")
        if go:
            user = auth.login(email, password)
            if user:
                st.session_state["user"] = user
                if keep:   # the next run stores this token in the browser
                    token = auth.create_remember_token(user["id"])
                    st.session_state["token"] = token
                    st.session_state["pending_store"] = token
                st.rerun()
            else:
                st.error("Wrong email or password.")
        if DEMO_MODE:
            with st.expander("Demo accounts (fictional)"):
                st.markdown(
                    "- Resident: `priya@civicai.demo` / `Resident@123`\n"
                    "- Admin: `admin@civicai.demo` / `Admin@123`\n"
                    "- Worker: `ravi.plumber@civicai.demo` / `Worker@123`"
                )

    with tab_register:
        st.caption("For residents. Use the membership ID issued by your society.")
        with st.form("register"):
            name = st.text_input("Full name")
            email_r = st.text_input("Email", key="reg_email")
            phone = st.text_input("Phone (optional)")
            mid = st.text_input("Membership ID", placeholder="e.g. SOC-A1-102" if DEMO_MODE else "")
            pw = st.text_input("Password (min 8 characters)", type="password", key="reg_pw")
            reg = st.form_submit_button("Create account")
        if reg:
            ok, msg = auth.register_resident(name, email_r, pw, mid, phone)
            (st.success if ok else st.error)(msg)


def header(user: dict) -> None:
    st.markdown(
        f'<div class="app-header"><span class="brand">{APP_NAME}</span>'
        f'<span class="who">{escape(user["full_name"])}<br>{escape(user["role"].title())}</span></div>',
        unsafe_allow_html=True,
    )
    with st.popover("Menu"):
        st.caption(f"Signed in as {user['email']}")
        with st.form("change_password", clear_on_submit=True):
            old = st.text_input("Current password", type="password")
            new = st.text_input("New password (min 8 characters)", type="password")
            if st.form_submit_button("Change password"):
                ok, msg = auth.change_password(user["id"], old, new)
                if ok and st.session_state.get("token"):   # password change signs out other phones; keep this one
                    st.session_state["token"] = auth.create_remember_token(user["id"])
                    remember.save(st.session_state["token"])
                (st.success if ok else st.error)(msg)
        if st.button("Log out", key="logout"):
            auth.revoke_token(st.session_state.get("token", ""))
            st.session_state.clear()
            st.session_state["checked_storage"] = True   # do not auto-restore right after logging out
            st.session_state["wipe_store"] = True
            st.rerun()


def try_saved_login() -> None:
    """Ask the browser for a saved token. The answer arrives a moment later and re-runs the page."""
    if st.session_state.get("checked_storage"):
        return
    saved = remember.read()
    if saved is None:
        return                                   # browser has not answered yet
    st.session_state["checked_storage"] = True
    u = auth.user_from_token(saved) if saved else None
    if u:
        st.session_state["user"] = u
        st.session_state["token"] = saved
        st.rerun()
    elif saved:
        st.session_state["wipe_store"] = True    # token expired or revoked: forget it on this phone


user = st.session_state.get("user")
if not user:
    try_saved_login()
    if st.session_state.get("wipe_store"):
        remember.wipe()
    login_screen()
else:
    if st.session_state.get("pending_store"):
        remember.save(st.session_state.pop("pending_store"))
    try:
        escalation.run_checks()   # overdue / unassigned alerts (each fires only once)
    except Exception:
        pass
    header(user)
    st.session_state["seen_unread"] = nt.unread_count(user["id"])
    live_banner(user["id"])       # polls every 10 s and offers a Refresh button when something new arrives
    # Role-based routing: each role only ever reaches its own dashboard
    if user["role"] == "resident":
        resident.render(user)
    elif user["role"] == "admin":
        admin.render(user)
    elif user["role"] == "worker":
        worker.render(user)
