"""User-scoped habit CRUD and lifecycle operations."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from bloomhabit.database import database_connection

FREQUENCIES = ("Daily", "Weekly", "Weekdays", "Weekends")
CATEGORIES = ("Personal", "Health", "Fitness", "Mindfulness", "Learning", "Work", "Other")
MAX_NAME_LENGTH = 80
MAX_DESCRIPTION_LENGTH = 2000


class HabitError(ValueError):
    """Safe validation or habit-operation error for display in the UI."""


def _validate_user_id(user_id: int) -> int:
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
        raise HabitError("Please log in to manage your habits.")
    return user_id


def _validated_fields(name: str, description: str, category: str, frequency: str) -> tuple[str, str, str, str]:
    if not isinstance(name, str):
        raise HabitError("Enter a habit name.")
    name = name.strip()
    if not name:
        raise HabitError("Enter a habit name.")
    if len(name) > MAX_NAME_LENGTH:
        raise HabitError(f"Habit names can be up to {MAX_NAME_LENGTH} characters.")
    if not isinstance(description, str):
        raise HabitError("Enter a valid description.")
    description = description.strip()
    if len(description) > MAX_DESCRIPTION_LENGTH:
        raise HabitError(f"Descriptions can be up to {MAX_DESCRIPTION_LENGTH} characters.")
    if category not in CATEGORIES:
        raise HabitError("Choose a category from the list.")
    if frequency not in FREQUENCIES:
        raise HabitError("Choose a frequency from the list.")
    return name, description, category, frequency


def create_habit(
    user_id: int, name: str, description: str = "", category: str = "Personal",
    frequency: str = "Daily", database_path: str | Path | None = None,
) -> dict[str, Any]:
    user_id = _validate_user_id(user_id)
    name, description, category, frequency = _validated_fields(name, description, category, frequency)
    try:
        with database_connection(database_path) as connection:
            cursor = connection.execute(
                "INSERT INTO habits (user_id, name, description, category, frequency) "
                "VALUES (?, ?, ?, ?, ?)",
                (user_id, name, description, category, frequency),
            )
            row = connection.execute(
                "SELECT id, user_id, name, description, category, frequency, is_active, "
                "created_at, updated_at FROM habits WHERE id = ? AND user_id = ?",
                (cursor.lastrowid, user_id),
            ).fetchone()
            return dict(row)
    except sqlite3.IntegrityError:
        raise HabitError("We couldn't save that habit. Please try again.") from None


def list_habits(
    user_id: int, *, include_archived: bool = True,
    database_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    user_id = _validate_user_id(user_id)
    with database_connection(database_path) as connection:
        query = (
            "SELECT id, user_id, name, description, category, frequency, is_active, "
            "created_at, updated_at FROM habits WHERE user_id = ?"
        )
        parameters: tuple[Any, ...] = (user_id,)
        if not include_archived:
            query += " AND is_active = 1"
        query += " ORDER BY is_active DESC, name COLLATE NOCASE, id"
        return [dict(row) for row in connection.execute(query, parameters).fetchall()]


def get_habit(
    user_id: int, habit_id: int, database_path: str | Path | None = None,
) -> dict[str, Any] | None:
    user_id = _validate_user_id(user_id)
    if isinstance(habit_id, bool) or not isinstance(habit_id, int) or habit_id <= 0:
        return None
    with database_connection(database_path) as connection:
        row = connection.execute(
            "SELECT id, user_id, name, description, category, frequency, is_active, "
            "created_at, updated_at FROM habits WHERE id = ? AND user_id = ?",
            (habit_id, user_id),
        ).fetchone()
        return dict(row) if row else None


def update_habit(
    user_id: int, habit_id: int, name: str, description: str = "",
    category: str = "Personal", frequency: str = "Daily",
    database_path: str | Path | None = None,
) -> bool:
    user_id = _validate_user_id(user_id)
    name, description, category, frequency = _validated_fields(name, description, category, frequency)
    if isinstance(habit_id, bool) or not isinstance(habit_id, int) or habit_id <= 0:
        return False
    with database_connection(database_path) as connection:
        result = connection.execute(
            "UPDATE habits SET name = ?, description = ?, category = ?, frequency = ?, "
            "updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
            "WHERE id = ? AND user_id = ?",
            (name, description, category, frequency, habit_id, user_id),
        )
        return result.rowcount == 1


def delete_habit(
    user_id: int, habit_id: int, database_path: str | Path | None = None,
) -> bool:
    user_id = _validate_user_id(user_id)
    if isinstance(habit_id, bool) or not isinstance(habit_id, int) or habit_id <= 0:
        return False
    with database_connection(database_path) as connection:
        result = connection.execute(
            "DELETE FROM habits WHERE id = ? AND user_id = ?", (habit_id, user_id)
        )
        return result.rowcount == 1


def set_habit_active(
    user_id: int, habit_id: int, is_active: bool,
    database_path: str | Path | None = None,
) -> bool:
    user_id = _validate_user_id(user_id)
    if not isinstance(is_active, bool):
        raise HabitError("Choose whether the habit is active or archived.")
    if isinstance(habit_id, bool) or not isinstance(habit_id, int) or habit_id <= 0:
        return False
    with database_connection(database_path) as connection:
        result = connection.execute(
            "UPDATE habits SET is_active = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
            "WHERE id = ? AND user_id = ?",
            (int(is_active), habit_id, user_id),
        )
        return result.rowcount == 1

