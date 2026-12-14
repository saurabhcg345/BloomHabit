"""User-scoped daily completion tracking and progress queries."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Any

from bloomhabit.database import database_connection
from bloomhabit.habits import _validate_user_id
from bloomhabit.preferences import get_user_preferences, local_today


class TrackingError(ValueError):
    """Safe validation or completion tracking error."""


def _normalize_date(selected_date: date | str, timezone_name: str = "Asia/Kolkata") -> str:
    if isinstance(selected_date, datetime):
        raise TrackingError("Choose a calendar date.")
    if isinstance(selected_date, date):
        parsed = selected_date
    else:
        if not isinstance(selected_date, str):
            raise TrackingError("Choose a calendar date.")
        try:
            parsed = date.fromisoformat(selected_date)
        except ValueError:
            raise TrackingError("Choose a valid calendar date.") from None
        if parsed.isoformat() != selected_date:
            raise TrackingError("Dates must use YYYY-MM-DD format.")
    if parsed > local_today(timezone_name):
        raise TrackingError("Future dates cannot be marked complete.")
    return parsed.isoformat()


def _validate_habit_id(habit_id: int) -> int:
    if isinstance(habit_id, bool) or not isinstance(habit_id, int) or habit_id <= 0:
        raise TrackingError("That habit could not be found.")
    return habit_id


def mark_habit_complete(
    user_id: int, habit_id: int, selected_date: date | str,
    database_path: str | Path | None = None,
) -> bool:
    """Mark an owned active habit complete; return False if already completed."""
    user_id = _validate_user_id(user_id)
    habit_id = _validate_habit_id(habit_id)
    timezone_name = get_user_preferences(user_id, database_path)["timezone"]
    completed_date = _normalize_date(selected_date, timezone_name)
    try:
        with database_connection(database_path) as connection:
            cursor = connection.execute(
                "INSERT INTO habit_completions (habit_id, user_id, completed_date) "
                "SELECT id, user_id, ? FROM habits "
                "WHERE id = ? AND user_id = ? AND is_active = 1 "
                "ON CONFLICT(habit_id, completed_date) DO NOTHING",
                (completed_date, habit_id, user_id),
            )
            if cursor.rowcount == 1:
                return True
            habit = connection.execute(
                "SELECT is_active FROM habits WHERE id = ? AND user_id = ?",
                (habit_id, user_id),
            ).fetchone()
            if habit is None:
                raise TrackingError("That habit could not be found.")
            if habit["is_active"] != 1:
                raise TrackingError("Archived habits cannot be marked complete.")
            return False
    except sqlite3.IntegrityError:
        raise TrackingError("We couldn't save that completion. Please try again.") from None


def undo_habit_completion(
    user_id: int, habit_id: int, selected_date: date | str,
    database_path: str | Path | None = None,
) -> bool:
    """Remove one owned habit completion for the selected calendar date."""
    user_id = _validate_user_id(user_id)
    habit_id = _validate_habit_id(habit_id)
    timezone_name = get_user_preferences(user_id, database_path)["timezone"]
    completed_date = _normalize_date(selected_date, timezone_name)
    with database_connection(database_path) as connection:
        result = connection.execute(
            "DELETE FROM habit_completions WHERE habit_id = ? AND user_id = ? AND completed_date = ?",
            (habit_id, user_id, completed_date),
        )
        return result.rowcount == 1


def get_daily_progress(
    user_id: int, selected_date: date | str,
    database_path: str | Path | None = None,
) -> dict[str, Any]:
    """Return active habits and completion totals for one user and date."""
    user_id = _validate_user_id(user_id)
    timezone_name = get_user_preferences(user_id, database_path)["timezone"]
    completed_date = _normalize_date(selected_date, timezone_name)
    with database_connection(database_path) as connection:
        rows = connection.execute(
            "SELECT h.id, h.user_id, h.name, h.description, h.category, h.frequency, "
            "h.is_active, h.created_at, h.updated_at, "
            "CASE WHEN c.id IS NULL THEN 0 ELSE 1 END AS is_completed "
            "FROM habits AS h LEFT JOIN habit_completions AS c "
            "ON c.habit_id = h.id AND c.user_id = h.user_id AND c.completed_date = ? "
            "WHERE h.user_id = ? AND h.is_active = 1 "
            "ORDER BY h.name COLLATE NOCASE, h.id",
            (completed_date, user_id),
        ).fetchall()
    habits = [dict(row) for row in rows]
    total = len(habits)
    completed = sum(habit["is_completed"] for habit in habits)
    return {
        "date": completed_date,
        "habits": habits,
        "total": total,
        "completed": completed,
        "remaining": total - completed,
        "percentage": round(completed * 100 / total) if total else 0,
    }


def get_completion_history(
    user_id: int, habit_id: int,
    database_path: str | Path | None = None,
) -> list[str]:
    """List an owned habit's completion dates, newest first."""
    user_id = _validate_user_id(user_id)
    habit_id = _validate_habit_id(habit_id)
    with database_connection(database_path) as connection:
        rows = connection.execute(
            "SELECT c.completed_date FROM habit_completions AS c "
            "JOIN habits AS h ON h.id = c.habit_id AND h.user_id = c.user_id "
            "WHERE c.user_id = ? AND c.habit_id = ? ORDER BY c.completed_date DESC",
            (user_id, habit_id),
        ).fetchall()
        return [row["completed_date"] for row in rows]

