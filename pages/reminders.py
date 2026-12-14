"""In-app reminder dashboard and reminder settings UI."""

from __future__ import annotations

from datetime import time
from html import escape

import streamlit as st

from bloomhabit.habits import list_habits
from bloomhabit.reminders import (
    WEEKDAY_NAMES,
    ReminderError,
    create_reminder,
    delete_reminder,
    get_reminder_dashboard,
    list_reminders,
    set_reminder_enabled,
    update_reminder,
)
from bloomhabit.preferences import format_date, get_user_preferences


def _format_days(reminder: dict) -> str:
    return reminder["schedule_label"]


def _reminder_card(reminder: dict, status: str | None = None, date_format: str = "YYYY-MM-DD") -> None:
    status_label = {
        "upcoming": ("Upcoming", "#D9D2F0", "#514974"),
        "due": ("Due now", "#F9E2A7", "#6d571e"),
        "missed": ("Missed", "#F4C9C4", "#75443f"),
        "completed": ("Completed", "#DDEBDD", "#35513a"),
    }
    label, background, foreground = status_label.get(
        status or "upcoming", ("Scheduled", "#DDEBDD", "#35513a")
    )
    with st.container(border=True):
        cols = st.columns([3, 1])
        with cols[0]:
            st.markdown(f"### {escape(reminder['habit_name'])}")
            st.caption(f"{escape(reminder['local_time'])} · {_format_days(reminder)} · "
                       f"{escape(reminder['local_timezone'])}")
            if status == "missed":
                st.caption(f"Scheduled for {format_date(reminder['scheduled_date'], date_format)}")
        with cols[1]:
            st.markdown(
                f"<div class='reminder-status' style='background:{background};color:{foreground}'>"
                f"{label}</div>", unsafe_allow_html=True,
            )


def _render_status_section(title: str, reminders: list[dict], status: str,
                           empty_message: str, date_format: str) -> None:
    st.markdown(f"#### {title} · {len(reminders)}")
    if reminders:
        for reminder in reminders:
            _reminder_card(reminder, status, date_format)
    else:
        st.caption(empty_message)


def _days_for_form(frequency: str, current_days: tuple[int, ...] | None = None) -> tuple[int, ...]:
    if frequency == "Daily":
        st.caption("Every day")
        return tuple(range(7))
    if frequency == "Weekdays":
        st.caption("Monday to Friday")
        return tuple(range(5))
    if frequency == "Weekends":
        st.caption("Saturday and Sunday")
        return (5, 6)
    default_days = current_days or (0,)
    selected_names = st.multiselect(
        "Reminder days", WEEKDAY_NAMES,
        default=[WEEKDAY_NAMES[day] for day in default_days],
    )
    return tuple(WEEKDAY_NAMES.index(day) for day in selected_names)


def _render_habit_setting(user_id: int, habit: dict, reminder: dict | None,
                          timezone_name: str) -> None:
    habit_id = habit["id"]
    st.markdown(f"### {escape(habit['name'])}")
    st.caption(f"{escape(habit['category'])} · {escape(habit['frequency'])}")
    if reminder is None:
        with st.form(f"create_reminder_{habit_id}"):
            reminder_time = st.time_input("Reminder time", value=time(9, 0), step=60)
            days = _days_for_form(habit["frequency"])
            enabled = st.checkbox("Enable this reminder", value=True)
            submitted = st.form_submit_button("Create reminder", use_container_width=True)
        if submitted:
            try:
                create_reminder(
                    user_id, habit_id, reminder_time, days,
                    is_enabled=enabled, timezone_name=timezone_name,
                )
                st.session_state["reminder_notice"] = ("success", "Reminder settings saved.")
                st.rerun()
            except ReminderError as error:
                st.error(str(error))
        return

    enabled = st.toggle(
        "Reminder enabled", value=bool(reminder["is_enabled"]),
        key=f"reminder_enabled_{reminder['id']}",
    )
    if enabled != bool(reminder["is_enabled"]):
        try:
            set_reminder_enabled(user_id, reminder["id"], enabled)
            st.session_state["reminder_notice"] = (
                "success", "Reminder enabled." if enabled else "Reminder paused."
            )
            st.rerun()
        except ReminderError as error:
            st.error(str(error))

    current_time = time.fromisoformat(reminder["reminder_time"])
    with st.form(f"edit_reminder_{reminder['id']}"):
        reminder_time = st.time_input(
            "Reminder time", value=current_time, step=60,
            key=f"reminder_time_{reminder['id']}",
        )
        days = _days_for_form(habit["frequency"], reminder["days"])
        st.caption(f"Timezone: {reminder['timezone']}")
        submitted = st.form_submit_button("Save reminder settings", use_container_width=True)
    if submitted:
        try:
            update_reminder(
                user_id, reminder["id"], reminder_time, days,
                is_enabled=bool(reminder["is_enabled"]),
                timezone_name=reminder["timezone"],
            )
            st.session_state["reminder_notice"] = ("success", "Reminder settings updated.")
            st.rerun()
        except ReminderError as error:
            st.error(str(error))

    confirm_key = f"reminder_delete_open_{reminder['id']}"
    if st.button("Delete reminder…", key=f"delete_reminder_{reminder['id']}"):
        st.session_state[confirm_key] = not st.session_state.get(confirm_key, False)
    if st.session_state.get(confirm_key):
        st.warning(f"Delete the reminder for **{habit['name']}**?")
        confirm_cols = st.columns([1, 1, 3])
        with confirm_cols[0]:
            if st.button("Confirm delete", key=f"reminder_delete_action_{reminder['id']}", type="primary"):
                if delete_reminder(user_id, reminder["id"]):
                    st.session_state.pop(confirm_key, None)
                    st.session_state["reminder_notice"] = ("success", "Reminder deleted.")
                    st.rerun()
                st.error("That reminder could not be found. Refresh and try again.")
        with confirm_cols[1]:
            if st.button("Cancel", key=f"cancel_delete_reminder_{reminder['id']}"):
                st.session_state.pop(confirm_key, None)
                st.rerun()


def render_reminders_page(user: dict) -> None:
    """Render scheduled reminder statuses and complete settings CRUD."""
    notice = st.session_state.pop("reminder_notice", None)
    if notice:
        kind, message = notice
        getattr(st, kind)(message)
    st.markdown(
        """<style>
        .reminder-subtitle { color:#65736a; margin-top:-.55rem; }
        .reminder-status { border-radius:999px; text-align:center; padding:.55rem .75rem;
            border:1px solid rgba(57,75,59,.09); box-shadow:0 2px 8px rgba(49,71,52,.06);
            font-size:.82rem; font-weight:700; margin-top:.45rem; }
        [data-testid="stVerticalBlockBorderWrapper"] { border-radius:18px; border-color:#e7e9df; }
        @media(max-width:640px) { .reminder-status { margin-top:0; } }
        </style>""",
        unsafe_allow_html=True,
    )
    st.header("Reminders")
    st.markdown('<p class="reminder-subtitle">A gentle nudge, while BloomHabit is open.</p>',
                unsafe_allow_html=True)
    preferences = get_user_preferences(user["id"])
    st.caption(f"Reminder times use {preferences['timezone']}. These are in-app only and do not alert you "
               "while BloomHabit is closed. Statuses refresh when you visit or rerun the app.")
    dashboard = get_reminder_dashboard(user["id"])
    st.markdown("### Today's schedule")
    if dashboard["today"]:
        for reminder in dashboard["today"]:
            _reminder_card(reminder, reminder["status"], preferences["date_format"])
    else:
        st.info("No reminders are scheduled for today. Add one below whenever it suits you.")

    status_cols = st.columns(2)
    with status_cols[0]:
        _render_status_section("Due", dashboard["due"], "due", "Nothing is due right now.",
                               preferences["date_format"])
        _render_status_section("Missed", dashboard["missed"], "missed", "No recent reminders were missed.",
                               preferences["date_format"])
    with status_cols[1]:
        _render_status_section("Upcoming", dashboard["upcoming"], "upcoming",
                               "No more reminders are coming up today.", preferences["date_format"])
        _render_status_section("Completed", dashboard["completed"], "completed",
                               "Completed reminders will appear here.", preferences["date_format"])

    st.divider()
    st.markdown("### Reminder settings")
    active_habits = list_habits(user["id"], include_archived=False)
    reminders = list_reminders(user["id"], include_disabled=True)
    reminder_by_habit = {reminder["habit_id"]: reminder for reminder in reminders}
    if not active_habits:
        st.info("Create or reactivate a habit before setting a reminder.")
    for habit in active_habits:
        with st.container(border=True):
            _render_habit_setting(user["id"], habit, reminder_by_habit.get(habit["id"]),
                                  preferences["timezone"])

