"""Account profile, password, deletion, and user-owned export operations."""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from pathlib import Path
from typing import Any

from bloomhabit.database import database_connection
from bloomhabit.habits import _validate_user_id
from bloomhabit.preferences import get_user_preferences
from bloomhabit.reminders import WEEKDAY_NAMES
from bloomhabit.security import hash_password, verify_password


class ProfileError(ValueError):
    """Safe account operation error suitable for display in the UI."""


def get_profile(
    user_id: int,
    database_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Return public profile information and simple account statistics only."""
    user_id = _validate_user_id(user_id)
    with database_connection(database_path) as connection:
        row = connection.execute(
            "SELECT u.id, u.email, u.display_name, u.created_at, "
            "(SELECT COUNT(*) FROM habits h WHERE h.user_id = u.id) AS total_habits, "
            "(SELECT COUNT(*) FROM habit_completions c WHERE c.user_id = u.id) AS total_completions "
            "FROM users u WHERE u.id = ?",
            (user_id,),
        ).fetchone()
        return dict(row) if row else None


def update_display_name(
    user_id: int,
    display_name: str,
    database_path: str | Path | None = None,
) -> str:
    user_id = _validate_user_id(user_id)
    if not isinstance(display_name, str):
        raise ProfileError("Enter a valid display name.")
    display_name = display_name.strip()
    if not display_name:
        raise ProfileError("Your display name cannot be empty.")
    if len(display_name) > 80:
        raise ProfileError("Display names can be up to 80 characters.")
    with database_connection(database_path) as connection:
        result = connection.execute(
            "UPDATE users SET display_name = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
            "WHERE id = ?",
            (display_name, user_id),
        )
        if result.rowcount != 1:
            raise ProfileError("We couldn't update your profile. Please log in again.")
    return display_name


def _validate_new_password(new_password: str, confirmation: str) -> None:
    if not new_password or not confirmation:
        raise ProfileError("Enter and confirm your new password.")
    if len(new_password) > 1024:
        raise ProfileError("Choose a password of 1,024 characters or fewer.")
    if new_password != confirmation:
        raise ProfileError("The new passwords do not match.")
    if len(new_password) < 10:
        raise ProfileError("Use at least 10 characters for your new password.")
    if not any(character.isalpha() for character in new_password) or not any(
        character.isdigit() for character in new_password
    ):
        raise ProfileError("Include at least one letter and one number in your new password.")


def change_password(
    user_id: int,
    current_password: str,
    new_password: str,
    confirmation: str,
    database_path: str | Path | None = None,
) -> None:
    user_id = _validate_user_id(user_id)
    if not current_password:
        raise ProfileError("Enter your current password.")
    _validate_new_password(new_password, confirmation)
    with database_connection(database_path) as connection:
        row = connection.execute(
            "SELECT password_hash FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if row is None:
            raise ProfileError("We couldn't find your account. Please log in again.")
        if not verify_password(current_password, row["password_hash"]):
            raise ProfileError("Your current password is incorrect.")
        connection.execute(
            "UPDATE users SET password_hash = ?, "
            "updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id = ?",
            (hash_password(new_password), user_id),
        )


def delete_account(
    user_id: int,
    current_password: str,
    database_path: str | Path | None = None,
) -> bool:
    """Verify credentials then delete the authenticated user's account."""
    user_id = _validate_user_id(user_id)
    if not current_password:
        raise ProfileError("Enter your password to confirm account deletion.")
    with database_connection(database_path) as connection:
        row = connection.execute(
            "SELECT password_hash FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if row is None:
            return False
        if not verify_password(current_password, row["password_hash"]):
            raise ProfileError("Your password is incorrect. Your account was not deleted.")
        result = connection.execute("DELETE FROM users WHERE id = ?", (user_id,))
        return result.rowcount == 1


def _export_rows(user_id: int, database_path: str | Path | None) -> dict[str, Any]:
    user_id = _validate_user_id(user_id)
    with database_connection(database_path) as connection:
        user_row = connection.execute(
            "SELECT id, email, display_name, created_at FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if user_row is None:
            raise ProfileError("We couldn't find your account.")
        habits = [dict(row) for row in connection.execute(
            "SELECT id, user_id, name, description, category, frequency, is_active, created_at, updated_at "
            "FROM habits WHERE user_id = ? ORDER BY id",
            (user_id,),
        ).fetchall()]
        completions = [dict(row) for row in connection.execute(
            "SELECT c.id, c.habit_id, c.user_id, h.name AS habit_name, h.category, "
            "c.completed_date, c.created_at FROM habit_completions c "
            "JOIN habits h ON h.id = c.habit_id AND h.user_id = c.user_id "
            "WHERE c.user_id = ? ORDER BY c.completed_date, c.habit_id",
            (user_id,),
        ).fetchall()]
        reminder_rows = [dict(row) for row in connection.execute(
            "SELECT r.id, r.habit_id, r.user_id, h.name AS habit_name, h.category, h.frequency, "
            "r.reminder_time, COALESCE(p.timezone, r.timezone) AS timezone, r.is_enabled, "
            "r.created_at, r.updated_at FROM habit_reminders r "
            "JOIN habits h ON h.id = r.habit_id AND h.user_id = r.user_id "
            "LEFT JOIN user_preferences p ON p.user_id = r.user_id "
            "WHERE r.user_id = ? ORDER BY r.id",
            (user_id,),
        ).fetchall()]
        reminder_days = connection.execute(
            "SELECT d.reminder_id, d.weekday FROM habit_reminder_days d "
            "JOIN habit_reminders r ON r.id = d.reminder_id AND r.user_id = d.user_id "
            "WHERE d.user_id = ? ORDER BY d.reminder_id, d.weekday",
            (user_id,),
        ).fetchall()
    days_by_reminder: dict[int, list[int]] = {}
    for row in reminder_days:
        days_by_reminder.setdefault(row["reminder_id"], []).append(row["weekday"])
    for reminder in reminder_rows:
        reminder["day_names"] = [WEEKDAY_NAMES[index] for index in days_by_reminder.get(reminder["id"], [])]
    return {
        "profile": dict(user_row),
        "preferences": get_user_preferences(user_id, database_path),
        "habits": habits,
        "habit_completions": completions,
        "reminders": reminder_rows,
    }


def export_user_json(
    user_id: int,
    database_path: str | Path | None = None,
) -> str:
    """Serialize complete user-owned data without credentials or secrets."""
    return json.dumps(_export_rows(user_id, database_path), ensure_ascii=False, indent=2)


def _csv_text(fieldnames: list[str], rows: list[dict[str, Any]]) -> str:
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore", lineterminator="\r\n")
    writer.writeheader()
    safe_rows = []
    for row in rows:
        safe_rows.append({
            key: ("'" + value if isinstance(value, str)
                  and value.lstrip().startswith(("=", "+", "-", "@")) else value)
            for key, value in row.items()
        })
    writer.writerows(safe_rows)
    return output.getvalue()


def export_habits_csv(user_id: int, database_path: str | Path | None = None) -> str:
    data = _export_rows(user_id, database_path)
    rows = [{**habit, "status": "Active" if habit["is_active"] else "Archived"}
            for habit in data["habits"]]
    return _csv_text(
        ["id", "name", "description", "category", "frequency", "status", "created_at", "updated_at"],
        rows,
    )


def export_completions_csv(user_id: int, database_path: str | Path | None = None) -> str:
    data = _export_rows(user_id, database_path)
    return _csv_text(
        ["id", "habit_id", "habit_name", "category", "completed_date", "created_at"],
        data["habit_completions"],
    )


def export_reminders_csv(user_id: int, database_path: str | Path | None = None) -> str:
    data = _export_rows(user_id, database_path)
    rows = [{**reminder,
             "status": "Enabled" if reminder["is_enabled"] else "Disabled",
             "days": ", ".join(reminder["day_names"])}
            for reminder in data["reminders"]]
    return _csv_text(
        ["id", "habit_id", "habit_name", "category", "frequency", "reminder_time", "timezone",
         "status", "days", "created_at", "updated_at"],
        rows,
    )

