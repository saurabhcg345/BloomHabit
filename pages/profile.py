"""Authenticated profile, password, export, and account removal page."""

from __future__ import annotations

from datetime import date
from html import escape

import streamlit as st

from bloomhabit.preferences import format_date, get_user_preferences
from bloomhabit.profile import (
    ProfileError,
    change_password,
    delete_account,
    export_completions_csv,
    export_habits_csv,
    export_reminders_csv,
    export_user_json,
    get_profile,
    update_display_name,
)
from bloomhabit.security import logout, set_authenticated_user


def render_profile_page(user: dict) -> None:
    user_id = user["id"]
    notice = st.session_state.pop("profile_notice", None)
    if notice:
        st.success(notice)
    profile = get_profile(user_id)
    if profile is None:
        st.error("We couldn't load your profile. Please log in again.")
        return
    preferences = get_user_preferences(user_id)

    st.markdown(
        """<style>
        .profile-card { background:linear-gradient(135deg,#DDEBDD 0%,#fffefa 88%);
            border:1px solid #dbe5d7; border-radius:18px; padding:1.2rem 1.35rem;
            margin:.4rem 0 1rem; box-shadow:0 5px 16px rgba(49,71,52,.05); }
        [data-testid="stHorizontalBlock"] > [data-testid="column"]:nth-child(2) .profile-card {
            background:linear-gradient(135deg,#D9D2F0 0%,#fffefa 90%); border-color:#e1dcf0; }
        .profile-label { color:#65736a; font-size:.82rem; margin-bottom:.15rem; }
        .profile-value { color:#293b31; font-size:1.05rem; font-weight:650; overflow-wrap:anywhere; }
        [data-testid="stVerticalBlockBorderWrapper"] { border-radius:18px; border-color:#e7e9df; }
        @media(max-width:640px) { .profile-card { padding:1rem; } }
        </style>""",
        unsafe_allow_html=True,
    )
    st.header("Your profile")
    st.caption("Your account details and personal data, all in one place.")

    info_cols = st.columns(2)
    with info_cols[0]:
        st.markdown(
            f"<div class='profile-card'><div class='profile-label'>Display name</div>"
            f"<div class='profile-value'>{escape(profile['display_name'])}</div></div>",
            unsafe_allow_html=True,
        )
    with info_cols[1]:
        st.markdown(
            f"<div class='profile-card'><div class='profile-label'>Email address</div>"
            f"<div class='profile-value'>{escape(profile['email'])}</div></div>",
            unsafe_allow_html=True,
        )
    stat_cols = st.columns(3)
    with stat_cols[0]:
        st.metric("Total habits", profile["total_habits"])
    with stat_cols[1]:
        st.metric("Completions", profile["total_completions"])
    with stat_cols[2]:
        st.metric("Account created", format_date(profile["created_at"], preferences["date_format"]))

    st.markdown("### Edit profile")
    with st.form(f"profile_name_form_{user_id}"):
        display_name = st.text_input("Display name", value=profile["display_name"], max_chars=80,
                                     key=f"profile_display_name_{user_id}")
        submitted = st.form_submit_button("Save display name", use_container_width=True)
    if submitted:
        try:
            updated_name = update_display_name(user_id, display_name)
            set_authenticated_user(st.session_state, {**user, "display_name": updated_name})
            st.session_state["profile_notice"] = "Your display name has been updated."
            st.rerun()
        except ProfileError as error:
            st.error(str(error))

    st.markdown("### Change password")
    with st.form(f"change_password_form_{user_id}", clear_on_submit=True):
        current_password = st.text_input("Current password", type="password",
                                         autocomplete="current-password",
                                         key=f"profile_current_password_{user_id}")
        new_password = st.text_input("New password", type="password",
                                     autocomplete="new-password",
                                     help="At least 10 characters, including a letter and a number.",
                                     key=f"profile_new_password_{user_id}")
        confirmation = st.text_input("Confirm new password", type="password",
                                     autocomplete="new-password",
                                     key=f"profile_password_confirmation_{user_id}")
        submitted = st.form_submit_button("Change password", use_container_width=True)
    if submitted:
        try:
            change_password(user_id, current_password, new_password, confirmation)
            st.session_state["profile_notice"] = "Your password has been changed."
            st.rerun()
        except ProfileError as error:
            st.error(str(error))

    st.markdown("### Export your data")
    st.caption("Downloads contain only your BloomHabit data and never include password hashes or salts.")
    export_cols = st.columns(2)
    with export_cols[0]:
        st.download_button(
            "Download complete JSON",
            data=export_user_json(user_id),
            file_name=f"bloomhabit-export-{date.today().isoformat()}.json",
            mime="application/json",
            use_container_width=True,
        )
        st.download_button(
            "Download habits CSV",
            data=export_habits_csv(user_id),
            file_name="bloomhabit-habits.csv",
            mime="text/csv; charset=utf-8",
            use_container_width=True,
        )
    with export_cols[1]:
        st.download_button(
            "Download completion history CSV",
            data=export_completions_csv(user_id),
            file_name="bloomhabit-completions.csv",
            mime="text/csv; charset=utf-8",
            use_container_width=True,
        )
        st.download_button(
            "Download reminder settings CSV",
            data=export_reminders_csv(user_id),
            file_name="bloomhabit-reminders.csv",
            mime="text/csv; charset=utf-8",
            use_container_width=True,
        )

    st.markdown("### Delete account")
    st.warning("Deleting your account is permanent. Your habits, completion history, reminders, and "
               "preferences will also be deleted and cannot be restored.")
    with st.form(f"delete_account_form_{user_id}", clear_on_submit=True):
        delete_password = st.text_input("Confirm your password", type="password",
                                        autocomplete="current-password",
                                        key=f"delete_account_password_{user_id}")
        confirmation_text = st.text_input("Type DELETE to confirm",
                                          key=f"delete_account_confirmation_{user_id}")
        submitted = st.form_submit_button("Delete my account", type="primary", use_container_width=True)
    if submitted:
        if confirmation_text != "DELETE":
            st.error("Type DELETE exactly to confirm account removal.")
        else:
            try:
                if delete_account(user_id, delete_password):
                    logout(st.session_state)
                    st.session_state["account_deleted_notice"] = True
                    st.rerun()
                st.error("We couldn't find your account. Please log in again.")
            except ProfileError as error:
                st.error(str(error))

