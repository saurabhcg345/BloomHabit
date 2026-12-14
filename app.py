"""BloomHabit Streamlit entry point."""

from html import escape
import logging
import sqlite3

import streamlit as st

from bloomhabit.auth import AuthError, login_user, register_user
from bloomhabit.database import initialize_database
from bloomhabit.security import (
    get_authenticated_user,
    logout,
    set_authenticated_user,
)
from pages.habits import render_habits_page
from pages.analytics import render_analytics_page
from pages.reminders import render_reminders_page
from pages.profile import render_profile_page
from pages.settings import render_settings_page
from bloomhabit.ui import dashboard_greeting
from bloomhabit.preferences import LANDING_PAGES, get_user_preferences


st.set_page_config(page_title="BloomHabit", page_icon="🌱", layout="wide")
try:
    initialize_database()
except sqlite3.Error:
    logging.getLogger("bloomhabit.app").exception("Database initialization failed")
    st.error("BloomHabit could not open its database. Check the configured database path and try again.")
    st.stop()

st.markdown(
    """
    <style>
    .stApp { background: #fbf8f0; color: #26372f; }
    [data-testid="stHeader"] { background: transparent; }
    .block-container { max-width: 1120px; padding-top: 2rem; padding-bottom: 3rem; }
    [data-testid="stSidebar"] { background: #eef2e8; }
    div[data-testid="stForm"] { background: #fffefa; padding: 1.5rem;
        border: 1px solid #e7e9df; border-radius: 18px; box-shadow: 0 5px 18px rgba(49,71,52,.045); }
    :root {
        --sage-700: #49674f;
        --sage-800: #3c5842;
        --sage-100: #e8efe5;
        --cream: #fffefa;
        --ink: #26372f;
        --sage-soft: #DDEBDD;
        --sunshine: #F9E2A7;
        --coral: #F4C9C4;
        --lavender: #D9D2F0;
        --warm-cream: #FFF4DF;
        --card-border: #e7e5da;
    }
    .stApp [data-testid="stVerticalBlockBorderWrapper"] {
        border-radius: 18px; border-color: var(--card-border);
        box-shadow: 0 4px 16px rgba(49,71,52,.045);
    }
    .stApp [data-testid="stMetric"] {
        background: linear-gradient(145deg, #fffefa 18%, #f8f7ef 100%);
        border: 1px solid var(--card-border); border-radius: 16px;
        padding: .8rem 1rem; box-shadow: 0 4px 14px rgba(49,71,52,.045);
        min-height: 5.4rem;
    }
    .stApp [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(4n+1) [data-testid="stMetric"] { border-top: 3px solid #9bb99b; }
    .stApp [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(4n+2) [data-testid="stMetric"] { border-top: 3px solid #e8ca73; }
    .stApp [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(4n+3) [data-testid="stMetric"] { border-top: 3px solid #d99c94; }
    .stApp [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(4n+4) [data-testid="stMetric"] { border-top: 3px solid #a99dd4; }
    .stApp button[kind="primary"],
    .stApp button[data-testid="stBaseButton-primary"],
    .stApp [data-testid="stFormSubmitButton"] button {
        border: 1px solid var(--sage-700) !important;
        border-radius: 12px !important;
        background: var(--sage-700) !important;
        color: #ffffff !important;
        font-weight: 650 !important;
        transition: background-color .16s ease, border-color .16s ease,
                    box-shadow .16s ease, transform .16s ease;
    }
    .stApp button[kind="secondary"],
    .stApp button[data-testid="stBaseButton-secondary"] {
        border: 1px solid #aab9a8 !important;
        border-radius: 12px !important;
        background: var(--cream) !important;
        color: #354d3b !important;
        font-weight: 600 !important;
        transition: background-color .16s ease, border-color .16s ease,
                    box-shadow .16s ease, color .16s ease, transform .16s ease;
    }
    .stApp button[kind="primary"]:hover,
    .stApp button[data-testid="stBaseButton-primary"]:hover,
    .stApp [data-testid="stFormSubmitButton"] button:hover {
        background: var(--sage-800) !important;
        border-color: var(--sage-800) !important;
        color: #ffffff !important;
        box-shadow: 0 4px 12px rgba(48, 75, 54, .20);
    }
    .stApp button[kind="secondary"]:hover,
    .stApp button[data-testid="stBaseButton-secondary"]:hover {
        background: var(--sage-100) !important;
        border-color: var(--sage-700) !important;
        color: #263c2c !important;
    }
    .stApp button[kind="primary"]:focus-visible,
    .stApp button[kind="secondary"]:focus-visible,
    .stApp [data-testid="stFormSubmitButton"] button:focus-visible {
        outline: 3px solid #c3a76c !important;
        outline-offset: 3px !important;
        box-shadow: 0 0 0 2px #fffefa !important;
    }
    .stApp button[kind="primary"]:active,
    .stApp button[kind="secondary"]:active,
    .stApp [data-testid="stFormSubmitButton"] button:active {
        transform: translateY(1px);
        filter: brightness(.92);
    }
    .stApp button:disabled,
    .stApp button[disabled] {
        background: #e6e8e1 !important;
        border-color: #d0d5cb !important;
        color: #687168 !important;
        opacity: 1 !important;
        cursor: not-allowed !important;
    }
    .stApp [role="tab"] {
        color: #526257 !important;
        border-radius: 10px 10px 0 0;
    }
    .stApp [role="tab"]:hover {
        color: #263c2c !important;
        background: #edf1e9 !important;
    }
    .stApp [role="tab"]:focus-visible {
        outline: 3px solid #c3a76c !important;
        outline-offset: 2px !important;
    }
    .stApp [role="tab"][aria-selected="true"] {
        color: #354d3b !important;
        border-bottom-color: var(--sage-700) !important;
        font-weight: 700 !important;
    }
    [data-testid="stSidebar"] [role="radiogroup"] label {
        border-radius: 10px;
        padding: .35rem .55rem;
    }
    [data-testid="stSidebar"] [role="radiogroup"] label:hover {
        background: #e7ece1;
    }
    [data-testid="stSidebar"] [role="radiogroup"] [aria-checked="true"] {
        color: #304a36;
        font-weight: 700;
    }
    .dashboard-greeting {
        margin: .35rem 0 .75rem;
        padding: 1.05rem 1.3rem;
        border: 1px solid #dbe5d7;
        border-left: 5px solid #6f8b72;
        border-radius: 18px;
        background: linear-gradient(110deg, var(--sage-soft) 0%, var(--warm-cream) 58%, #fffefa 100%);
        box-shadow: 0 5px 18px rgba(49, 71, 52, .06);
        color: #304a36;
        font-size: clamp(1.65rem, 4vw, 2.45rem);
        line-height: 1.2;
        font-weight: 750;
        letter-spacing: -.025em;
    }
    @media (max-width: 640px) {
        .block-container { padding: 1.2rem 1rem 2rem; }
        [data-testid="stForm"] { padding: 1rem !important; }
        .dashboard-greeting { padding: .9rem 1rem; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("🌱 BloomHabit")

user = get_authenticated_user(st.session_state)
if user:
    preferences = get_user_preferences(user["id"])
    navigation_key = f"main_navigation_{user['id']}"
    pending_landing_page = st.session_state.pop("pending_landing_page", None)
    if pending_landing_page in LANDING_PAGES:
        st.session_state[navigation_key] = pending_landing_page
    greeting = dashboard_greeting(st.session_state)
    if greeting:
        st.markdown(f'<div class="dashboard-greeting">{escape(greeting)}</div>',
                    unsafe_allow_html=True)
    st.caption("Small steps, grown with care.")
    with st.sidebar:
        st.markdown("### Your space")
        st.caption(f"Signed in as {user['display_name']}")
        destination = st.radio(
            "Navigate", LANDING_PAGES,
            index=LANDING_PAGES.index(preferences["dashboard_landing_page"]),
            key=navigation_key, label_visibility="collapsed",
        )
        st.divider()
        if st.button("Log out", use_container_width=True):
            logout(st.session_state)
            st.rerun()
    try:
        if destination == "Analytics":
            render_analytics_page(user)
        elif destination == "Reminders":
            render_reminders_page(user)
        elif destination == "Profile":
            render_profile_page(user)
        elif destination == "Settings":
            render_settings_page(user)
        else:
            render_habits_page(user)
    except sqlite3.Error:
        logging.getLogger("bloomhabit.app").exception("Page database operation failed")
        st.error("BloomHabit couldn't save or load this information. Please try again in a moment.")
else:
    if st.session_state.pop("account_deleted_notice", False):
        st.success("Your account and associated data have been deleted.")
    st.caption("Small steps, grown with care.")
    login_tab, register_tab = st.tabs(["Log in", "Create account"])

    with login_tab:
        with st.form("login_form"):
            email = st.text_input("Email", autocomplete="email")
            password = st.text_input("Password", type="password", autocomplete="current-password")
            submitted = st.form_submit_button("Log in", use_container_width=True)
        if submitted:
            try:
                account = login_user(email, password)
            except sqlite3.Error:
                logging.getLogger("bloomhabit.app").exception("Login database operation failed")
                st.error("BloomHabit couldn't sign you in right now. Please try again in a moment.")
                account = None
                st.stop()
            if account is None:
                st.error("Email or password is incorrect.")
            else:
                set_authenticated_user(st.session_state, account)
                preferences = get_user_preferences(account["id"])
                st.session_state[f"main_navigation_{account['id']}"] = preferences["dashboard_landing_page"]
                st.rerun()

    with register_tab:
        with st.form("register_form"):
            display_name = st.text_input("Your name", autocomplete="name")
            email = st.text_input("Email address", key="register_email", autocomplete="email")
            password = st.text_input("Create a password", type="password", key="register_password",
                                     autocomplete="new-password", help="At least 8 characters.")
            confirm = st.text_input("Confirm password", type="password", autocomplete="new-password")
            submitted = st.form_submit_button("Create account", use_container_width=True)
        if submitted:
            if password != confirm:
                st.error("Those passwords don't match.")
            else:
                try:
                    account = register_user(email, password, display_name)
                except AuthError as error:
                    st.error(str(error))
                except sqlite3.Error:
                    logging.getLogger("bloomhabit.app").exception("Registration database operation failed")
                    st.error("BloomHabit couldn't create your account right now. Please try again in a moment.")
                else:
                    set_authenticated_user(st.session_state, account)
                    preferences = get_user_preferences(account["id"])
                    st.session_state[f"main_navigation_{account['id']}"] = preferences["dashboard_landing_page"]
                    st.rerun()
