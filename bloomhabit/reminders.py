"""User-scoped reminder settings and in-app reminder scheduling."""

from __future__ import annotations

import re
import sqlite3
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from bloomhabit.database import database_connection
from bloomhabit.habits import _validate_user_id
from bloomhabit.preferences import get_user_preferences


DEFAULT_TIMEZONE = "Asia/Kolkata"
WEEKDAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
WEEKDAY_LABELS = {
    "Daily": "Every day",
    "Weekdays": "Monday to Friday",
    "Weekends": "Saturday and Sunday",
}
_TIME_PATTERN = re.compile(r"^\d{2}:\d{2}$")


class ReminderError(ValueError):
    """Safe validation or reminder operation error for display in the UI."""


def _validate_reminder_id(reminder_id: int) -> int:
    if isinstance(reminder_id, bool) or not isinstance(reminder_id, int) or reminder_id <= 0:
        raise ReminderError("That reminder could not be found.")
    return reminder_id


def _normalize_time(value: time | str) -> str:
    if isinstance(value, time):
        if value.tzinfo is not None or value.second or value.microsecond:
            raise ReminderError("Choose a reminder time to the nearest minute.")
        return value.strftime("%H:%M")
    if not isinstance(value, str) or not _TIME_PATTERN.fullmatch(value):
        raise ReminderError("Choose a valid reminder time.")
    try:
        time.fromisoformat(value)
    except ValueError:
        raise ReminderError("Choose a valid reminder time.") from None
    return value


def _normalize_timezone(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ReminderError("Choose a valid timezone.")
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError):
        raise ReminderError("Choose a valid timezone.") from None
    return value


def _normalize_days(frequency: str, days: list[int] | tuple[int, ...] | set[int]) -> tuple[int, ...]:
    if frequency not in ("Daily", "Weekly", "Weekdays", "Weekends"):
        raise ReminderError("This habit has an unsupported frequency.")
    try:
        selected = set(days)
    except TypeError:
        raise ReminderError("Choose valid reminder days.") from None
    if any(isinstance(day, bool) or not isinstance(day, int) or day not in range(7) for day in selected):
        raise ReminderError("Choose valid reminder days.")
    if frequency == "Daily":
        return tuple(range(7))
    if frequency == "Weekdays":
        return tuple(range(5))
    if frequency == "Weekends":
        return (5, 6)
    normalized = tuple(sorted(selected))
    if not normalized:
        raise ReminderError("Select at least one weekday for a weekly reminder.")
    return normalized


def _get_owned_active_habit(connection, user_id: int, habit_id: int):
    row = connection.execute(
        "SELECT id, user_id, frequency, is_active FROM habits WHERE id = ? AND user_id = ?",
        (habit_id, user_id),
    ).fetchone()
    if row is None:
        raise ReminderError("That habit could not be found.")
    if row["is_active"] != 1:
        raise ReminderError("Reminders are available for active habits only.")
    return row


def _insert_days(connection, reminder_id: int, user_id: int, days: tuple[int, ...]) -> None:
    connection.executemany(
        "INSERT INTO habit_reminder_days (reminder_id, user_id, weekday) VALUES (?, ?, ?)",
        [(reminder_id, user_id, weekday) for weekday in days],
    )


def create_reminder(
    user_id: int,
    habit_id: int,
    reminder_time: time | str,
    days: list[int] | tuple[int, ...] | set[int] = (),
    *,
    is_enabled: bool = True,
    timezone_name: str | None = None,
    database_path: str | Path | None = None,
) -> dict[str, Any]:
    """Create one reminder configuration for an owned active habit."""
    user_id = _validate_user_id(user_id)
    if isinstance(habit_id, bool) or not isinstance(habit_id, int) or habit_id <= 0:
        raise ReminderError("That habit could not be found.")
    if not isinstance(is_enabled, bool):
        raise ReminderError("Choose whether the reminder is enabled.")
    normalized_time = _normalize_time(reminder_time)
    normalized_timezone = _normalize_timezone(
        timezone_name or get_user_preferences(user_id, database_path)["timezone"]
    )
    try:
        with database_connection(database_path) as connection:
            habit = _get_owned_active_habit(connection, user_id, habit_id)
            normalized_days = _normalize_days(habit["frequency"], days)
            cursor = connection.execute(
                "INSERT INTO habit_reminders "
                "(habit_id, user_id, reminder_time, timezone, is_enabled) VALUES (?, ?, ?, ?, ?)",
                (habit_id, user_id, normalized_time, normalized_timezone, int(is_enabled)),
            )
            reminder_id = cursor.lastrowid
            _insert_days(connection, reminder_id, user_id, normalized_days)
    except sqlite3.IntegrityError:
        raise ReminderError("A reminder already exists for this habit, or the settings are invalid.") from None
    reminder = get_reminder(user_id, reminder_id, database_path)
    if reminder is None:
        raise ReminderError("We couldn't load the reminder settings. Please refresh and try again.")
    return reminder


def list_reminders(
    user_id: int,
    *,
    include_disabled: bool = True,
    database_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """List settings for the authenticated user's active habits."""
    user_id = _validate_user_id(user_id)
    with database_connection(database_path) as connection:
        query = (
            "SELECT r.id, r.habit_id, r.user_id, r.reminder_time, "
            "COALESCE(p.timezone, r.timezone) AS timezone, r.is_enabled, "
            "r.created_at, r.updated_at, h.name AS habit_name, h.category, h.frequency "
            "FROM habit_reminders AS r JOIN habits AS h "
            "ON h.id = r.habit_id AND h.user_id = r.user_id "
            "LEFT JOIN user_preferences AS p ON p.user_id = r.user_id "
            "WHERE r.user_id = ? AND h.is_active = 1"
        )
        parameters: tuple[Any, ...] = (user_id,)
        if not include_disabled:
            query += " AND r.is_enabled = 1"
        query += " ORDER BY r.reminder_time, h.name COLLATE NOCASE"
        reminders = [dict(row) for row in connection.execute(query, parameters).fetchall()]
        days = connection.execute(
            "SELECT d.reminder_id, d.weekday FROM habit_reminder_days AS d "
            "JOIN habit_reminders AS r ON r.id = d.reminder_id AND r.user_id = d.user_id "
            "JOIN habits AS h ON h.id = r.habit_id AND h.user_id = r.user_id "
            "WHERE d.user_id = ? AND h.is_active = 1 ORDER BY d.weekday",
            (user_id,),
        ).fetchall()
    day_map: dict[int, list[int]] = {}
    for row in days:
        day_map.setdefault(row["reminder_id"], []).append(row["weekday"])
    for reminder in reminders:
        reminder["days"] = tuple(day_map.get(reminder["id"], []))
        reminder["day_names"] = tuple(WEEKDAY_NAMES[index] for index in reminder["days"])
        reminder["schedule_label"] = WEEKDAY_LABELS.get(
            reminder["frequency"], ", ".join(reminder["day_names"])
        )
    return reminders


def get_reminder(
    user_id: int,
    reminder_id: int,
    database_path: str | Path | None = None,
) -> dict[str, Any] | None:
    user_id = _validate_user_id(user_id)
    reminder_id = _validate_reminder_id(reminder_id)
    return next((row for row in list_reminders(user_id, database_path=database_path)
                 if row["id"] == reminder_id), None)


def update_reminder(
    user_id: int,
    reminder_id: int,
    reminder_time: time | str,
    days: list[int] | tuple[int, ...] | set[int],
    *,
    is_enabled: bool,
    timezone_name: str | None = None,
    database_path: str | Path | None = None,
) -> bool:
    """Edit an owned active habit's reminder time, schedule, and state."""
    user_id = _validate_user_id(user_id)
    reminder_id = _validate_reminder_id(reminder_id)
    if not isinstance(is_enabled, bool):
        raise ReminderError("Choose whether the reminder is enabled.")
    normalized_time = _normalize_time(reminder_time)
    normalized_timezone = _normalize_timezone(
        timezone_name or get_user_preferences(user_id, database_path)["timezone"]
    )
    with database_connection(database_path) as connection:
        row = connection.execute(
            "SELECT r.habit_id, h.frequency, h.is_active FROM habit_reminders AS r "
            "JOIN habits AS h ON h.id = r.habit_id AND h.user_id = r.user_id "
            "WHERE r.id = ? AND r.user_id = ?",
            (reminder_id, user_id),
        ).fetchone()
        if row is None:
            return False
        if row["is_active"] != 1:
            raise ReminderError("Reminders are available for active habits only.")
        normalized_days = _normalize_days(row["frequency"], days)
        connection.execute(
            "UPDATE habit_reminders SET reminder_time = ?, timezone = ?, is_enabled = ?, "
            "updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id = ? AND user_id = ?",
            (normalized_time, normalized_timezone, int(is_enabled), reminder_id, user_id),
        )
        connection.execute(
            "DELETE FROM habit_reminder_days WHERE reminder_id = ? AND user_id = ?",
            (reminder_id, user_id),
        )
        _insert_days(connection, reminder_id, user_id, normalized_days)
    return True


def set_reminder_enabled(
    user_id: int,
    reminder_id: int,
    is_enabled: bool,
    database_path: str | Path | None = None,
) -> bool:
    user_id = _validate_user_id(user_id)
    reminder_id = _validate_reminder_id(reminder_id)
    if not isinstance(is_enabled, bool):
        raise ReminderError("Choose whether the reminder is enabled.")
    with database_connection(database_path) as connection:
        row = connection.execute(
            "SELECT h.is_active FROM habit_reminders AS r JOIN habits AS h "
            "ON h.id = r.habit_id AND h.user_id = r.user_id "
            "WHERE r.id = ? AND r.user_id = ?",
            (reminder_id, user_id),
        ).fetchone()
        if row is None:
            return False
        if is_enabled and row["is_active"] != 1:
            raise ReminderError("Reminders are available for active habits only.")
        connection.execute(
            "UPDATE habit_reminders SET is_enabled = ?, "
            "updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id = ? AND user_id = ?",
            (int(is_enabled), reminder_id, user_id),
        )
        return True


def delete_reminder(
    user_id: int,
    reminder_id: int,
    database_path: str | Path | None = None,
) -> bool:
    user_id = _validate_user_id(user_id)
    reminder_id = _validate_reminder_id(reminder_id)
    with database_connection(database_path) as connection:
        result = connection.execute(
            "DELETE FROM habit_reminders WHERE id = ? AND user_id = ?",
            (reminder_id, user_id),
        )
        return result.rowcount == 1


def classify_reminders(
    reminders: list[dict[str, Any]],
    completed_dates: dict[int, set[str] | list[str] | tuple[str, ...]],
    now: datetime | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Calculate today's and recent reminder states without storing notices."""
    current_utc = now or datetime.now(timezone.utc)
    if current_utc.tzinfo is None:
        current_utc = current_utc.replace(tzinfo=ZoneInfo(DEFAULT_TIMEZONE))
    current_utc = current_utc.astimezone(timezone.utc)
    result: dict[str, list[dict[str, Any]]] = {
        "today": [], "upcoming": [], "due": [], "missed": [], "completed": [],
    }
    for reminder in reminders:
        if not reminder.get("is_enabled") or reminder.get("is_active", 1) != 1:
            continue
        zone_name = _normalize_timezone(reminder.get("timezone", DEFAULT_TIMEZONE))
        local_now = current_utc.astimezone(ZoneInfo(zone_name))
        local_day = local_now.date()
        reminder_days = set(reminder.get("days", ()))
        done_days = set(completed_dates.get(reminder["habit_id"], ()))
        time_value = time.fromisoformat(reminder["reminder_time"])
        scheduled_today = local_day.weekday() in reminder_days
        if scheduled_today:
            is_done = local_day.isoformat() in done_days
            if is_done:
                state = "completed"
            elif local_now.time().replace(tzinfo=None) >= time_value:
                state = "due"
            else:
                state = "upcoming"
            item = dict(reminder)
            item.update({"status": state, "scheduled_date": local_day.isoformat(),
                         "local_time": time_value.strftime("%I:%M %p").lstrip("0"),
                         "local_timezone": zone_name})
            result["today"].append(item)
            result[state].append(item)

        for offset in range(1, 8):
            previous_day = local_day - timedelta(days=offset)
            if previous_day.weekday() not in reminder_days:
                continue
            if previous_day.isoformat() not in done_days:
                item = dict(reminder)
                item.update({"status": "missed", "scheduled_date": previous_day.isoformat(),
                             "local_time": time_value.strftime("%I:%M %p").lstrip("0"),
                             "local_timezone": zone_name})
                result["missed"].append(item)
            break
    for section in result.values():
        section.sort(key=lambda item: (item.get("reminder_time", ""), item.get("habit_name", "").casefold()))
    return result


def get_reminder_dashboard(
    user_id: int,
    now: datetime | None = None,
    database_path: str | Path | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Load enabled active reminders and calculate their current in-app states."""
    user_id = _validate_user_id(user_id)
    current_utc = now or datetime.now(timezone.utc)
    if current_utc.tzinfo is None:
        current_utc = current_utc.replace(tzinfo=ZoneInfo(DEFAULT_TIMEZONE))
    current_utc = current_utc.astimezone(timezone.utc)
    reminders = list_reminders(user_id, include_disabled=False, database_path=database_path)
    if not reminders:
        return {"today": [], "upcoming": [], "due": [], "missed": [], "completed": []}

    local_days = [current_utc.astimezone(ZoneInfo(reminder["timezone"])).date() for reminder in reminders]
    lower_bound = (min(local_days) - timedelta(days=8)).isoformat()
    upper_bound = (max(local_days) + timedelta(days=1)).isoformat()
    with database_connection(database_path) as connection:
        rows = connection.execute(
            "SELECT DISTINCT habit_id, completed_date FROM habit_completions "
            "WHERE user_id = ? AND completed_date BETWEEN ? AND ?",
            (user_id, lower_bound, upper_bound),
        ).fetchall()
    completed_by_habit: dict[int, set[str]] = {}
    for row in rows:
        completed_by_habit.setdefault(row["habit_id"], set()).add(row["completed_date"])
    return classify_reminders(reminders, completed_by_habit, current_utc)

