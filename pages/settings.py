"""Personal preferences page."""

from __future__ import annotations

import streamlit as st

from bloomhabit.preferences import (
    DATE_FORMATS,
    FIRST_DAYS,
    LANDING_PAGES,
    PreferenceError,
    get_user_preferences,
    save_user_preferences,
    timezone_options,
)


def render_settings_page(user: dict) -> None:
    """Render and persist this account's display and navigation preferences."""
    user_id = user["id"]
    notice = st.session_state.pop("settings_notice", None)
    if notice:
        st.success(notice)
    preferences = get_user_preferences(user_id)
    zones = timezone_options()
    st.header("Personal settings")
    st.caption("Make BloomHabit feel right for your day and your local time.")

    with st.container(border=True):
        with st.form(f"personal_preferences_form_{user_id}"):
            timezone_name = st.selectbox(
                "Preferred timezone", zones,
                index=zones.index(preferences["timezone"])
                if preferences["timezone"] in zones else 0,
                help="Your saved timezone also sets the local time used by existing reminders.",
                key=f"preferences_timezone_{user_id}",
            )
            first_day = st.selectbox(
                "First day of the week", FIRST_DAYS,
                index=FIRST_DAYS.index(preferences["first_day_of_week"]),
                key=f"preferences_first_day_{user_id}",
            )
            date_format = st.selectbox(
                "Date display format", DATE_FORMATS,
                index=DATE_FORMATS.index(preferences["date_format"]),
                key=f"preferences_date_format_{user_id}",
            )
            landing_page = st.selectbox(
                "Dashboard landing page", LANDING_PAGES,
                index=LANDING_PAGES.index(preferences["dashboard_landing_page"]),
                key=f"preferences_landing_page_{user_id}",
            )
            submitted = st.form_submit_button("Save preferences", use_container_width=True)
        if submitted:
            try:
                saved = save_user_preferences(
                    user_id,
                    timezone_name=timezone_name,
                    first_day_of_week=first_day,
                    date_format=date_format,
                    dashboard_landing_page=landing_page,
                )
                st.session_state["settings_notice"] = "Your preferences have been saved."
                st.session_state["pending_landing_page"] = saved["dashboard_landing_page"]
                st.rerun()
            except PreferenceError as error:
                st.error(str(error))

    st.info("BloomHabit currently uses its light sage-green and warm-cream theme. "
            "A dark theme is not available yet.")

