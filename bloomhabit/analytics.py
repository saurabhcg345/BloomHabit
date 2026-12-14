"""Streak calculations for habit completion dates."""

from __future__ import annotations

from bisect import bisect_right
from datetime import date, timedelta
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from bloomhabit.database import database_connection
from bloomhabit.habits import _validate_user_id


def calculate_streaks(
    completion_dates: Iterable[str | date],
    as_of_date: date | None = None,
    today: date | None = None,
) -> dict[str, int]:
    """Calculate current and longest consecutive-day streaks.

    If today is incomplete, yesterday remains the current-streak anchor so an
    unfinished day does not prematurely break a run.
    """
    completed: set[date] = set()
    for value in completion_dates:
        if isinstance(value, date):
            completed.add(value)
        elif isinstance(value, str):
            try:
                parsed = date.fromisoformat(value)
            except ValueError:
                continue
            if parsed.isoformat() == value:
                completed.add(parsed)

    current_day = today or date.today()
    reference_day = as_of_date or current_day
    if reference_day > current_day:
        reference_day = current_day
    anchor = reference_day
    if reference_day == current_day and reference_day not in completed:
        anchor -= timedelta(days=1)

    current = 0
    cursor = anchor
    while cursor in completed:
        current += 1
        cursor -= timedelta(days=1)

    longest = 0
    running = 0
    previous: date | None = None
    for completed_day in sorted(completed):
        if previous is not None and completed_day == previous + timedelta(days=1):
            running += 1
        else:
            running = 1
        longest = max(longest, running)
        previous = completed_day

    return {"current": current, "longest": longest}


def load_analytics_dataset(
    user_id: int,
    database_path: str | Path | None = None,
) -> dict[str, Any]:
    """Load one user's habits and completion history in two scoped queries."""
    user_id = _validate_user_id(user_id)
    with database_connection(database_path) as connection:
        habits = [dict(row) for row in connection.execute(
            "SELECT id, user_id, name, category, frequency, is_active, created_at, updated_at "
            "FROM habits WHERE user_id = ? ORDER BY name COLLATE NOCASE, id",
            (user_id,),
        ).fetchall()]
        completions = [dict(row) for row in connection.execute(
            "SELECT DISTINCT c.habit_id, c.completed_date "
            "FROM habit_completions AS c JOIN habits AS h "
            "ON h.id = c.habit_id AND h.user_id = c.user_id "
            "WHERE c.user_id = ? ORDER BY c.completed_date, c.habit_id",
            (user_id,),
        ).fetchall()]
    return {"user_id": user_id, "habits": habits, "completions": completions}


def _habit_created_date(habit: dict[str, Any]) -> date | None:
    value = habit.get("created_at")
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _completion_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            parsed = date.fromisoformat(value)
        except ValueError:
            return None
        return parsed if parsed.isoformat() == value else None
    return None


def summarize_analytics(
    dataset: dict[str, Any],
    start_date: date,
    end_date: date,
    *,
    habit_id: int | None = None,
    category: str | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    """Summarize a date window with optional habit and category filters.

    Archived habits remain in the collection and their completion history is
    included. Opportunities begin on each habit's creation date.
    """
    current_day = today or date.today()
    if not isinstance(start_date, date) or not isinstance(end_date, date):
        raise ValueError("Choose a valid date range.")
    if start_date > end_date:
        raise ValueError("The start date must be on or before the end date.")
    if end_date > current_day:
        raise ValueError("Analytics cannot include future dates.")

    selected_habits = [
        habit for habit in dataset.get("habits", [])
        if (habit_id is None or habit.get("id") == habit_id)
        and (category is None or habit.get("category") == category)
    ]
    selected_ids = {habit["id"] for habit in selected_habits}
    completions_by_habit: dict[int, set[date]] = {habit_id_value: set() for habit_id_value in selected_ids}
    for completion in dataset.get("completions", []):
        completion_habit_id = completion.get("habit_id")
        completed_day = _completion_date(completion.get("completed_date"))
        if completion_habit_id in selected_ids and completed_day is not None:
            completions_by_habit[completion_habit_id].add(completed_day)

    period_days: list[date] = []
    cursor = start_date
    while cursor <= end_date:
        period_days.append(cursor)
        cursor += timedelta(days=1)

    created_dates = {habit["id"]: _habit_created_date(habit) for habit in selected_habits}
    created_day_index = sorted(day for day in created_dates.values() if day is not None)
    habits_by_id = {habit["id"]: habit for habit in selected_habits}
    completion_ids_by_day: dict[date, set[int]] = {}
    for habit_key, completed_dates in completions_by_habit.items():
        for completed_day in completed_dates:
            if start_date <= completed_day <= end_date:
                completion_ids_by_day.setdefault(completed_day, set()).add(habit_key)

    daily: list[dict[str, Any]] = []
    for day in period_days:
        opportunities = bisect_right(created_day_index, day)
        completed_ids = {
            habit_key for habit_key in completion_ids_by_day.get(day, set())
            if created_dates[habit_key] is not None and created_dates[habit_key] <= day
        }
        completed_count = len(completed_ids)
        rate = round(completed_count * 100 / opportunities) if opportunities else 0
        daily.append({
            "date": day.isoformat(),
            "total_habits": opportunities,
            "completed": completed_count,
            "pending": opportunities - completed_count,
            "completion_rate": rate,
            "intensity": min(4, (completed_count * 4 // opportunities) if opportunities else 0),
            "completed_names": [habits_by_id[habit_key]["name"] for habit_key in completed_ids],
        })

    window_completions = sum(
        1 for habit_key in selected_ids
        for completed_day in completions_by_habit.get(habit_key, set())
        if start_date <= completed_day <= end_date
    )
    total_opportunities = sum(
        max(0, (end_date - max(start_date, created)).days + 1)
        for created in created_dates.values()
        if created is not None
    )
    completion_rate = round(window_completions * 100 / total_opportunities) if total_opportunities else 0

    period_performance: list[dict[str, Any]] = []
    for habit in selected_habits:
        created = created_dates[habit["id"]]
        if created is None or created > end_date:
            continue
        completed_dates = completions_by_habit.get(habit["id"], set())
        available_start = max(start_date, created)
        opportunity_days = max(0, (end_date - available_start).days + 1)
        period_completed = sum(1 for completed_day in completed_dates
                               if start_date <= completed_day <= end_date)
        habit_rate = round(period_completed * 100 / opportunity_days) if opportunity_days else 0
        recent_start = max(created, current_day - timedelta(days=29))
        recent_opportunities = max(0, (current_day - recent_start).days + 1)
        recent_completed = sum(1 for completed_day in completed_dates
                               if recent_start <= completed_day <= current_day)
        streaks = calculate_streaks(completed_dates, today=current_day,
                                    as_of_date=min(end_date, current_day))
        period_performance.append({
            "habit_id": habit["id"],
            "name": habit["name"],
            "category": habit["category"],
            "is_active": habit["is_active"],
            "completed_days": period_completed,
            "completion_percentage": habit_rate,
            "current_streak": streaks["current"],
            "longest_streak": streaks["longest"],
            "recent_completed_days": recent_completed,
            "recent_opportunity_days": recent_opportunities,
            "recent_consistency": round(recent_completed * 100 / recent_opportunities)
            if recent_opportunities else 0,
        })

    with_history = [habit for habit in period_performance if habit["completed_days"] > 0]
    best = max(with_history, key=lambda habit: (habit["completion_percentage"], habit["name"].casefold())) \
        if with_history else None
    least = min(period_performance, key=lambda habit: (habit["completion_percentage"], habit["name"].casefold())) \
        if with_history else None

    history_dates = {
        completed_day for habit_key in selected_ids
        for completed_day in completions_by_habit.get(habit_key, set())
        if completed_day <= min(end_date, current_day)
    }
    overall_streak = calculate_streaks(
        history_dates, today=current_day, as_of_date=min(end_date, current_day)
    )["current"]

    return {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "total_habits_created": len(selected_habits),
        "habits_in_period": sum(
            1 for habit in selected_habits
            if created_dates[habit["id"]] is not None and created_dates[habit["id"]] <= end_date
        ),
        "total_completions": window_completions,
        "total_opportunities": total_opportunities,
        "completion_rate": completion_rate,
        "current_overall_streak": overall_streak,
        "best_performing_habit": best,
        "least_consistent_habit": least,
        "daily": daily,
        "habit_performance": period_performance,
        "heatmap": daily,
    }


def compare_analytics_periods(current: dict[str, Any], previous: dict[str, Any]) -> dict[str, Any]:
    """Return rate and completion changes between two summarized periods."""
    return {
        "completion_rate_change": current["completion_rate"] - previous["completion_rate"],
        "completion_change": current["total_completions"] - previous["total_completions"],
        "previous_completion_rate": previous["completion_rate"],
        "previous_total_completions": previous["total_completions"],
    }

