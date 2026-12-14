"""Streamlit analytics and insights page."""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from html import escape

import streamlit as st

try:
    import plotly.express as px
    import plotly.graph_objects as go
except ModuleNotFoundError:  # Keep the rest of the app usable before dependencies are installed.
    px = None
    go = None

from bloomhabit.analytics import (
    compare_analytics_periods,
    load_analytics_dataset,
    summarize_analytics,
)
from bloomhabit.preferences import format_date, get_user_preferences, local_today


SAGE = "#6f8b72"
SAGE_LIGHT = "#DDEBDD"
SUNSHINE = "#a98735"
CORAL = "#d99c94"
CREAM = "#fffefa"
INK = "#26372f"


def _period_label(summary: dict, date_format: str) -> str:
    start = format_date(summary["start_date"], date_format)
    end = format_date(summary["end_date"], date_format)
    return start if start == end else f"{start} – {end}"


def _line_chart(summary: dict, title: str, date_format: str) -> None:
    daily = [{**row, "display_date": format_date(row["date"], date_format)}
             for row in summary["daily"]]
    if not daily or not any(day["total_habits"] for day in daily):
        st.info("There is no habit activity to chart for this period yet.")
        return
    figure = px.line(
        daily,
        x="display_date",
        y="completion_rate",
        markers=True,
        title=title,
        labels={"display_date": "Date", "completion_rate": "Completion rate (%)"},
        hover_data={"completed": True, "pending": True, "total_habits": True},
    )
    figure.update_traces(line_color=SAGE, marker_color=CORAL, line_width=3, marker_size=8,
                         marker_line=dict(color=CREAM, width=2))
    figure.update_yaxes(range=[0, 100], ticksuffix="%", gridcolor="#e7e5da")
    figure.update_layout(
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor=CREAM, font_color=INK,
        margin=dict(l=16, r=16, t=54, b=20), title_font_size=16,
        hoverlabel=dict(bgcolor=CREAM),
    )
    st.plotly_chart(figure, use_container_width=True, config={"displayModeBar": False})


def _completed_pending_chart(summary: dict, title: str, date_format: str) -> None:
    daily = summary["daily"]
    if not daily or not any(day["total_habits"] for day in daily):
        st.info("Completed and pending counts will appear as you add habits.")
        return
    figure = go.Figure()
    display_dates = [format_date(row["date"], date_format) for row in daily]
    figure.add_bar(x=display_dates, y=[row["completed"] for row in daily],
                   name="Completed", marker_color=SAGE)
    figure.add_bar(x=display_dates, y=[row["pending"] for row in daily],
                   name="Pending", marker_color=SUNSHINE)
    figure.update_layout(
        barmode="stack", title=title, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor=CREAM,
        font_color=INK, margin=dict(l=16, r=16, t=54, b=20), title_font_size=16,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
        hoverlabel=dict(bgcolor=CREAM),
    )
    figure.update_yaxes(title="Habits", rangemode="tozero", gridcolor="#e7e5da")
    figure.update_xaxes(title="Date")
    st.plotly_chart(figure, use_container_width=True, config={"displayModeBar": False})


def _performance_table(summary: dict) -> None:
    performance = summary["habit_performance"]
    if not performance:
        st.info("Habit performance will appear here once you create a habit.")
        return
    st.dataframe(
        [{
            "Habit": row["name"],
            "Category": row["category"],
            "Status": "Active" if row["is_active"] else "Archived",
            "Completion": f"{row['completion_percentage']}%",
            "Current streak": f"{row['current_streak']} days",
            "Longest streak": f"{row['longest_streak']} days",
            "Completed days": row["completed_days"],
            "Recent consistency": f"{row['recent_consistency']}%",
        } for row in performance],
        hide_index=True,
        use_container_width=True,
    )


def _calendar_heatmap(summary: dict, first_day_of_week: str, date_format: str) -> None:
    days = summary["heatmap"]
    if not days:
        st.info("Choose a date range to explore completion history.")
        return
    if not any(day["total_habits"] for day in days):
        st.info("Create a habit to start building your contribution calendar.")
        return
    first = date.fromisoformat(days[0]["date"])
    last = date.fromisoformat(days[-1]["date"])
    week_start = 0 if first_day_of_week == "Monday" else 6
    grid_start = first - timedelta(days=(first.weekday() - week_start) % 7)
    weeks = ((last - grid_start).days // 7) + 1
    z_values: list[list[int | None]] = [[None] * weeks for _ in range(7)]
    hover_values: list[list[list[str] | None]] = [[None] * weeks for _ in range(7)]
    weekday_values = [(week_start + index) % 7 for index in range(7)]
    weekday_labels = [("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")[day]
                      for day in weekday_values]
    for row in days:
        current = date.fromisoformat(row["date"])
        week = (current - grid_start).days // 7
        weekday = (current.weekday() - week_start) % 7
        z_values[weekday][week] = row["intensity"]
        completed_names = ", ".join(row["completed_names"]) or "No completions"
        hover_values[weekday][week] = [
            format_date(current, date_format),
            str(row["completed"]), str(row["total_habits"]),
            f"{row['completion_rate']}%", completed_names,
        ]

    tick_values: list[int] = []
    tick_text: list[str] = []
    cursor = first.replace(day=1)
    while cursor <= last:
        position = max(0, (cursor - grid_start).days // 7)
        tick_values.append(position)
        tick_text.append(cursor.strftime("%b"))
        if cursor.month == 12:
            cursor = cursor.replace(year=cursor.year + 1, month=1)
        else:
            cursor = cursor.replace(month=cursor.month + 1)

    figure = go.Figure(go.Heatmap(
        z=z_values,
        x=list(range(weeks)),
        y=weekday_labels,
        customdata=hover_values,
        zmin=0,
        zmax=4,
        colorscale=[
            [0.00, "#E8D9B8"], [0.24, SAGE_LIGHT], [0.49, "#b6d4ae"],
            [0.74, "#83b581"], [1.00, "#4b8054"],
        ],
        xgap=3,
        ygap=3,
        showscale=False,
        hovertemplate=("%{customdata[0]}<br>Completed: %{customdata[1]} of "
                       "%{customdata[2]}<br>Rate: %{customdata[3]}<br>"
                       "%{customdata[4]}<extra></extra>"),
    ))
    figure.update_layout(
        height=210, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor=CREAM,
        font_color=INK, margin=dict(l=8, r=8, t=8, b=28),
        xaxis=dict(tickmode="array", tickvals=tick_values, ticktext=tick_text,
                   side="top", showgrid=False, zeroline=False, fixedrange=True),
        yaxis=dict(autorange="reversed", showgrid=False, zeroline=False, fixedrange=True),
        hoverlabel=dict(bgcolor=CREAM),
    )
    st.plotly_chart(figure, use_container_width=True, config={"displayModeBar": False})
    st.markdown(
        "<div class='heatmap-legend'><span>Less</span>"
        "<i style='background:#E8D9B8'></i><i style='background:#DDEBDD'></i>"
        "<i style='background:#b6d4ae'></i><i style='background:#83b581'></i>"
        "<i style='background:#4b8054'></i><span>More</span></div>",
        unsafe_allow_html=True,
    )


def _comparison(current: dict, previous: dict, label: str) -> None:
    comparison = compare_analytics_periods(current, previous)
    change = comparison["completion_rate_change"]
    st.metric(
        label,
        f"{current['completion_rate']}%",
        delta=f"{change:+d} percentage points",
        help=f"Previous period: {comparison['previous_completion_rate']}% completion rate, "
             f"{comparison['previous_total_completions']} completions.",
    )


def render_analytics_page(user: dict) -> None:
    """Render account-scoped weekly, monthly, and custom analytics views."""
    if px is None or go is None:
        st.error("Analytics charts need Plotly. Install the project dependencies from requirements.txt.")
        return
    st.markdown(
        """<style>
        .analytics-subtitle { color:#65736a; margin-top:-.55rem; }
        .analytics-highlight { border:1px solid #d8e2d5; border-radius:16px; padding:1rem 1.1rem;
            background:linear-gradient(135deg,#DDEBDD 0%,#fffefa 92%); color:#385440;
            min-height:4.6rem; box-shadow:0 4px 14px rgba(49,71,52,.045); }
        .analytics-highlight small { color:#65736a; display:block; margin-bottom:.3rem; }
        .heatmap-legend { display:flex; align-items:center; gap:.35rem; color:#65736a;
            font-size:.8rem; justify-content:flex-end; }
        .heatmap-legend i { width:14px; height:14px; border-radius:3px; display:inline-block; }
        @media(max-width:640px) {
            .analytics-highlight { min-height:0; margin-bottom:.4rem; }
        }
        </style>""",
        unsafe_allow_html=True,
    )
    st.header("Analytics & insights")
    st.markdown('<p class="analytics-subtitle">See the quiet progress behind your daily practice.</p>',
                unsafe_allow_html=True)

    preferences = get_user_preferences(user["id"])
    today = local_today(preferences["timezone"])
    dataset = load_analytics_dataset(user["id"])
    habits = dataset["habits"]
    category_values = sorted({habit["category"] for habit in habits})
    filter_cols = st.columns(2)
    with filter_cols[0]:
        selected_habit_id = st.selectbox(
            "Habit", [None] + [habit["id"] for habit in habits],
            format_func=lambda value: "All habits" if value is None else next(
                f"{habit['name']} · {'Active' if habit['is_active'] else 'Archived'}"
                for habit in habits if habit["id"] == value
            ),
            key="analytics_habit_filter",
        )
    with filter_cols[1]:
        selected_category = st.selectbox(
            "Category", [None] + category_values,
            format_func=lambda value: "All categories" if value is None else value,
            key="analytics_category_filter",
        )

    matching_habits = [habit for habit in habits
                       if (selected_habit_id is None or habit["id"] == selected_habit_id)
                       and (selected_category is None or habit["category"] == selected_category)]
    oldest_dates = [date.fromisoformat(habit["created_at"][:10]) for habit in matching_habits
                    if habit.get("created_at")]
    all_time_start = min(oldest_dates) if oldest_dates else today
    all_time = summarize_analytics(
        dataset, all_time_start, today, habit_id=selected_habit_id,
        category=selected_category, today=today,
    )

    st.markdown("### At a glance")
    metric_rows = [
        (("Overall completion rate", f"{all_time['completion_rate']}%"),
         ("Total habits created", all_time["total_habits_created"]),
         ("Total completions", all_time["total_completions"])),
        (("Current overall streak", f"{all_time['current_overall_streak']} days"),
         ("Best-performing habit", all_time["best_performing_habit"]["name"]
          if all_time["best_performing_habit"] else "—"),
         ("Least-consistent habit", all_time["least_consistent_habit"]["name"]
          if all_time["least_consistent_habit"] else "—")),
    ]
    for row in metric_rows:
        columns = st.columns(3)
        for column, (label, value) in zip(columns, row):
            with column:
                st.metric(label, value)

    weekly_start = today - timedelta(days=6)
    previous_week_start = today - timedelta(days=13)
    previous_week_end = today - timedelta(days=7)
    weekly = summarize_analytics(dataset, weekly_start, today,
                                 habit_id=selected_habit_id, category=selected_category, today=today)
    previous_week = summarize_analytics(dataset, previous_week_start, previous_week_end,
                                        habit_id=selected_habit_id, category=selected_category, today=today)

    month_start = today.replace(day=1)
    monthly = summarize_analytics(dataset, month_start, today,
                                  habit_id=selected_habit_id, category=selected_category, today=today)
    if today.month == 1:
        previous_month_start = today.replace(year=today.year - 1, month=12, day=1)
    else:
        previous_month_start = today.replace(month=today.month - 1, day=1)
    previous_month_end = previous_month_start + timedelta(
        days=min(today.day, calendar.monthrange(previous_month_start.year, previous_month_start.month)[1]) - 1
    )
    previous_month = summarize_analytics(
        dataset, previous_month_start, previous_month_end,
        habit_id=selected_habit_id, category=selected_category, today=today,
    )

    weekly_tab, monthly_tab, custom_tab = st.tabs(["Weekly", "Monthly", "Custom range & calendar"])
    with weekly_tab:
        st.subheader("Last 7 days")
        st.caption(_period_label(weekly, preferences["date_format"]))
        comparison_cols = st.columns([1, 2])
        with comparison_cols[0]:
            _comparison(weekly, previous_week, "Compared with previous 7 days")
        with comparison_cols[1]:
            st.markdown(
                f"<div class='analytics-highlight'><small>Habits completed this week</small>"
                f"<strong>{weekly['total_completions']}</strong> completions across "
                f"{weekly['habits_in_period']} habits</div>", unsafe_allow_html=True,
            )
        chart_cols = st.columns(2)
        with chart_cols[0]:
            _line_chart(weekly, "Daily completion rate", preferences["date_format"])
        with chart_cols[1]:
            _completed_pending_chart(weekly, "Completed versus pending", preferences["date_format"])
        st.markdown("#### Habit performance")
        _performance_table(weekly)

    with monthly_tab:
        st.subheader("This month")
        st.caption(_period_label(monthly, preferences["date_format"]))
        comparison_cols = st.columns([1, 2])
        with comparison_cols[0]:
            _comparison(monthly, previous_month, "Compared with previous month to date")
        with comparison_cols[1]:
            st.markdown(
                f"<div class='analytics-highlight'><small>Habits completed this month</small>"
                f"<strong>{monthly['total_completions']}</strong> completions across "
                f"{monthly['habits_in_period']} habits</div>", unsafe_allow_html=True,
            )
        _line_chart(monthly, "Daily monthly completion trend", preferences["date_format"])
        _completed_pending_chart(monthly, "Completed versus pending this month", preferences["date_format"])
        st.markdown("#### Monthly habit performance")
        _performance_table(monthly)

    with custom_tab:
        st.subheader("Explore completion history")
        selected_range = st.date_input(
            "Choose a date range",
            value=(today - timedelta(days=364), today),
            max_value=today,
            format=preferences["date_format"],
            help="Use the calendar to explore any past date range.",
            key="analytics_date_range",
        )
        if isinstance(selected_range, tuple):
            custom_start, custom_end = selected_range
            if custom_end is None:
                custom_end = custom_start
        else:
            custom_start = custom_end = selected_range
        if custom_start > custom_end:
            st.error("Choose a start date before the end date.")
        else:
            custom = summarize_analytics(
                dataset, custom_start, custom_end,
                habit_id=selected_habit_id, category=selected_category, today=today,
            )
            st.caption(_period_label(custom, preferences["date_format"]))
            custom_cols = st.columns(3)
            with custom_cols[0]:
                st.metric("Completion rate", f"{custom['completion_rate']}%")
            with custom_cols[1]:
                st.metric("Completions", custom["total_completions"])
            with custom_cols[2]:
                st.metric("Habits in view", custom["habits_in_period"])
            _line_chart(custom, "Completion trend for selected dates", preferences["date_format"])
            st.markdown("#### Contribution calendar")
            st.caption("Hover over a day to see completed habits and that day's rate.")
            _calendar_heatmap(custom, preferences["first_day_of_week"], preferences["date_format"])
            st.markdown("#### Habit performance")
            _performance_table(custom)

