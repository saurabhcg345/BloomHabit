"""Habit management page UI."""

from __future__ import annotations

from datetime import date
from html import escape

import streamlit as st

from bloomhabit.habits import (
    CATEGORIES,
    FREQUENCIES,
    HabitError,
    create_habit,
    delete_habit,
    get_habit,
    list_habits,
    set_habit_active,
    update_habit,
)
from bloomhabit.analytics import calculate_streaks
from bloomhabit.tracking import (
    TrackingError,
    get_completion_history,
    get_daily_progress,
    mark_habit_complete,
    undo_habit_completion,
)
from bloomhabit.preferences import format_date, get_user_preferences, local_today

_CATEGORY_PALETTES = {
    "Personal": ("#DDEBDD", "#35513a"),
    "Health": ("#F4C9C4", "#75443f"),
    "Fitness": ("#F9E2A7", "#6d571e"),
    "Mindfulness": ("#D9D2F0", "#514974"),
    "Learning": ("#FFF4DF", "#705a35"),
    "Work": ("#e1edf2", "#3c5b68"),
    "Other": ("#e8e9e3", "#50574e"),
}


def _category_badge(category: str) -> str:
    background, foreground = _CATEGORY_PALETTES.get(category, _CATEGORY_PALETTES["Other"])
    return (f"<span class='habit-category' style='background:{background};color:{foreground}'>"
            f"{escape(category)}</span>")


def _announce(message: str) -> None:
    st.session_state["habit_notice"] = message
    st.rerun()


def _render_habit_card(user_id: int, habit: dict, archived: bool, date_format: str) -> None:
    habit_id = habit["id"]
    safe_name = escape(habit["name"])
    st.markdown(
        f"""<div class="habit-card-title"><div>{_category_badge(habit['category'])}
        <h3>{safe_name}</h3></div><span class="habit-frequency">{escape(habit['frequency'])}</span></div>""",
        unsafe_allow_html=True,
    )
    if habit["description"]:
        st.write(habit["description"])
    else:
        st.caption("No description added.")

    with st.expander("Habit details"):
        detail = get_habit(user_id, habit_id)
        if detail:
            st.caption(f"Created {detail['created_at']} · Updated {detail['updated_at']}")
            st.caption("Archived" if detail["is_active"] == 0 else "Active")
            history = get_completion_history(user_id, habit_id)
            st.markdown("**Completion history**")
            if history:
                for completed_date in history:
                    st.write(f"✓ {format_date(completed_date, date_format)}")
            else:
                st.caption("No completions recorded yet.")

    action_cols = st.columns([1, 1, 1])
    with action_cols[0]:
        label = "Reactivate" if archived else "Archive"
        if st.button(label, key=f"toggle_{habit_id}", use_container_width=True):
            if set_habit_active(user_id, habit_id, archived):
                _announce(f"{safe_name} {'reactivated' if archived else 'archived'}.")
            st.error("That habit could not be updated. Refresh and try again.")
    with action_cols[1]:
        pass
    with action_cols[2]:
        if st.button("Delete…", key=f"delete_open_{habit_id}", use_container_width=True):
            st.session_state[f"confirm_delete_{habit_id}"] = not st.session_state.get(
                f"confirm_delete_{habit_id}", False
            )

    with st.expander("Edit habit"):
        with st.form(f"edit_habit_{habit_id}"):
            name = st.text_input("Habit name", value=habit["name"], max_chars=80,
                                 key=f"edit_name_{habit_id}")
            description = st.text_area("Description", value=habit["description"], max_chars=2000,
                                       key=f"edit_description_{habit_id}")
            category = st.selectbox("Category", CATEGORIES, index=CATEGORIES.index(habit["category"])
                                    if habit["category"] in CATEGORIES else 0,
                                    key=f"edit_category_{habit_id}")
            frequency = st.selectbox("Frequency", FREQUENCIES,
                                     index=FREQUENCIES.index(habit["frequency"])
                                     if habit["frequency"] in FREQUENCIES else 0,
                                     key=f"edit_frequency_{habit_id}")
            submitted = st.form_submit_button("Save changes", use_container_width=True)
        if submitted:
            try:
                if update_habit(user_id, habit_id, name, description, category, frequency):
                    _announce("Habit updated.")
                st.error("That habit could not be found. Refresh the page and try again.")
            except HabitError as error:
                st.error(str(error))

    if st.session_state.get(f"confirm_delete_{habit_id}"):
        st.warning(f"Delete **{habit['name']}** permanently? This cannot be undone.")
        confirm_cols = st.columns([1, 1, 3])
        with confirm_cols[0]:
            if st.button("Confirm delete", key=f"delete_confirm_{habit_id}", type="primary"):
                if delete_habit(user_id, habit_id):
                    st.session_state.pop(f"confirm_delete_{habit_id}", None)
                    _announce("Habit deleted.")
                st.error("That habit could not be found. Refresh the page and try again.")
        with confirm_cols[1]:
            if st.button("Cancel", key=f"delete_cancel_{habit_id}"):
                st.session_state.pop(f"confirm_delete_{habit_id}", None)
                st.rerun()


def _render_management(user: dict, date_format: str) -> None:
    """Render create, view, edit, archive, reactivate, and delete controls."""
    user_id = user["id"]
    notice = st.session_state.pop("habit_notice", None)
    if notice:
        st.success(notice)
    st.markdown(
        """<style>
        .habit-intro { color:#65736a; margin-top:-.6rem; }
        .habit-card-title { display:flex; align-items:center; justify-content:space-between; gap:1rem; }
        .habit-card-title h3 { margin:.3rem 0 .15rem; color:#293b31; font-size:1.2rem; }
        .habit-category,.habit-frequency { display:inline-block; border-radius:999px; padding:.28rem .72rem;
            border:1px solid rgba(57,75,59,.08); font-size:.78rem; font-weight:650; }
        .habit-frequency { background:#FFF4DF; color:#705a35; white-space:nowrap; }
        .habit-card-title { padding:.15rem 0; }
        [data-testid="stVerticalBlockBorderWrapper"] { border-radius:18px; border-color:#e7e9df; }
        @media (max-width: 640px) { .habit-card-title { align-items:flex-start; flex-direction:column; gap:.45rem; } }
        </style>""",
        unsafe_allow_html=True,
    )
    st.header("My habits")
    st.markdown('<p class="habit-intro">Build a gentle rhythm, one small practice at a time.</p>',
                unsafe_allow_html=True)

    with st.expander("＋ Add a habit", expanded=False):
        with st.form("create_habit_form", clear_on_submit=True):
            name = st.text_input("Habit name", max_chars=80, placeholder="e.g. Read for 10 minutes")
            description = st.text_area("Description", max_chars=2000,
                                       placeholder="Add a little context (optional)")
            create_cols = st.columns(2)
            with create_cols[0]:
                category = st.selectbox("Category", CATEGORIES)
            with create_cols[1]:
                frequency = st.selectbox("Frequency", FREQUENCIES)
            submitted = st.form_submit_button("Create habit", use_container_width=True)
        if submitted:
            try:
                create_habit(user_id, name, description, category, frequency)
                _announce("Your habit has been created.")
            except HabitError as error:
                st.error(str(error))

    habits = list_habits(user_id)
    active_habits = [habit for habit in habits if habit["is_active"] == 1]
    archived_habits = [habit for habit in habits if habit["is_active"] == 0]
    active_tab, archived_tab = st.tabs([f"Active · {len(active_habits)}", f"Archived · {len(archived_habits)}"])
    with active_tab:
        if not active_habits:
            st.info("No active habits yet. Add one above to get started.")
        for habit in active_habits:
            with st.container(border=True):
                _render_habit_card(user_id, habit, archived=False, date_format=date_format)
    with archived_tab:
        if not archived_habits:
            st.info("Archived habits will be collected here when you need a pause.")
        for habit in archived_habits:
            with st.container(border=True):
                _render_habit_card(user_id, habit, archived=True, date_format=date_format)


def _render_daily_habit(user_id: int, habit: dict, selected_date: date,
                        today: date, date_format: str) -> None:
    habit_id = habit["id"]
    is_completed = bool(habit["is_completed"])
    history = get_completion_history(user_id, habit_id)
    streaks = calculate_streaks(history, as_of_date=selected_date, today=today)
    with st.container(border=True):
        header = st.columns([3, 1])
        with header[0]:
            st.markdown(
                f"<div class='habit-card-title'><div>{_category_badge(habit['category'])}"
                f"<h3>{escape(habit['name'])}</h3></div></div>",
                unsafe_allow_html=True,
            )
            st.caption(f"{escape(habit['frequency'])} · " +
                       ("Completed for this date" if is_completed else "Still to do"))
            if habit["description"]:
                st.write(habit["description"])
        with header[1]:
            state_class = "is-complete" if is_completed else "is-pending"
            state_label = "✓ Done" if is_completed else "○ Pending"
            st.markdown(
                f"<div class='completion-state {state_class}'>{state_label}</div>",
                unsafe_allow_html=True,
            )
        streak_cols = st.columns(2)
        with streak_cols[0]:
            st.caption(f"🔥 Current streak · {streaks['current']} days")
        with streak_cols[1]:
            st.caption(f"🏅 Longest streak · {streaks['longest']} days")
        action_label = "Undo completion" if is_completed else "Mark complete"
        if st.button(action_label, key=f"completion_{habit_id}_{selected_date.isoformat()}",
                     type="secondary" if is_completed else "primary", use_container_width=True):
            try:
                if is_completed:
                    changed = undo_habit_completion(user_id, habit_id, selected_date)
                    message = "Completion removed for this date." if changed else "No completion was found for this date."
                else:
                    changed = mark_habit_complete(user_id, habit_id, selected_date)
                    message = "Habit marked complete." if changed else "This habit is already complete for this date."
                st.session_state["tracking_notice"] = ("success" if changed else "info", message)
                st.rerun()
            except TrackingError as error:
                st.error(str(error))
        with st.expander("Past completion dates"):
            if history:
                for completed_date in history:
                    st.write(f"✓ {format_date(completed_date, date_format)}")
            else:
                st.caption("Your completed dates will appear here.")


def render_habits_page(user: dict) -> None:
    """Render the daily dashboard and the existing habit management tools."""
    user_id = user["id"]
    preferences = get_user_preferences(user_id)
    today = local_today(preferences["timezone"])
    notice = st.session_state.pop("tracking_notice", None)
    if notice:
        kind, message = notice
        getattr(st, kind)(message)
    st.markdown(
        """<style>
        .daily-date { color:#65736a; font-size:1.05rem; margin:-.5rem 0 1rem; }
        .completion-state { text-align:center; border-radius:999px; padding:.55rem .8rem;
            font-weight:700; margin-top:.55rem; }
        .completion-state.is-complete { color:#35513a; background:#DDEBDD; }
        .completion-state.is-pending { color:#6d571e; background:#F9E2A7; }
        .stProgress > div { background:#e8eee3; border-radius:999px; }
        .stProgress > div > div > div > div,
        [data-testid="stProgressBar"] > div > div,
        [data-testid="stProgressBar"] [role="progressbar"] > div {
            background:linear-gradient(90deg,#91b393,#49674f) !important;
            border-radius:999px;
        }
        @media (max-width: 640px) {
            .completion-state { margin-top:0; }
        }
        </style>""",
        unsafe_allow_html=True,
    )
    dashboard_tab, management_tab = st.tabs(["Daily dashboard", "Manage habits"])
    with dashboard_tab:
        st.header("Your daily rhythm")
        selected_date = st.date_input(
            "Choose a date", value=today, max_value=today,
            help="Review or update completions for today or an earlier date.",
            format=preferences["date_format"],
            key="daily_tracking_date",
        )
        st.markdown(
            f"<div class='daily-date'>{format_date(selected_date, preferences['date_format'])}</div>",
            unsafe_allow_html=True,
        )
        progress = get_daily_progress(user_id, selected_date)
        metric_cols = st.columns(4)
        for column, label, value in zip(
            metric_cols,
            ("Active habits", "Completed", "Remaining", "Daily progress"),
            (progress["total"], progress["completed"], progress["remaining"], f"{progress['percentage']}%"),
        ):
            with column:
                st.metric(label, value)
        st.progress(progress["percentage"] / 100,
                    text=f"{progress['percentage']}% of active habits completed")
        st.markdown("### Your habits")
        if progress["habits"]:
            for habit in progress["habits"]:
                _render_daily_habit(user_id, habit, selected_date, today, preferences["date_format"])
        else:
            st.info("No active habits yet. Open **Manage habits** to create your first one.")
    with management_tab:
        _render_management(user, preferences["date_format"])
