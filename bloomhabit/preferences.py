"""Per-account preferences and small localization helpers."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from bloomhabit.database import database_connection
from bloomhabit.habits import _validate_user_id


DEFAULT_PREFERENCES: dict[str, str] = {
    "timezone": "Asia/Kolkata",
    "first_day_of_week": "Monday",
    "date_format": "YYYY-MM-DD",
    "dashboard_landing_page": "Daily dashboard",
}
FIRST_DAYS = ("Monday", "Sunday")
DATE_FORMATS = ("YYYY-MM-DD", "DD/MM/YYYY", "MM/DD/YYYY")
LANDING_PAGES = ("Daily dashboard", "Analytics", "Reminders", "Profile", "Settings")


class PreferenceError(ValueError):
    """Safe preference validation or persistence error."""


def timezone_options() -> list[str]:
    """Return searchable IANA timezone choices, including the default zone."""
    return sorted(available_timezones() | {DEFAULT_PREFERENCES["timezone"]})


def validate_timezone(timezone_name: str) -> str:
    if not isinstance(timezone_name, str) or not timezone_name:
        raise PreferenceError("Choose a valid timezone.")
    try:
        ZoneInfo(timezone_name)
    except (ZoneInfoNotFoundError, ValueError):
        raise PreferenceError("Choose a valid timezone.") from None
    return timezone_name


def get_user_preferences(
    user_id: int,
    database_path: str | Path | None = None,
) -> dict[str, Any]:
    user_id = _validate_user_id(user_id)
    with database_connection(database_path) as connection:
        row = connection.execute(
            "SELECT user_id, timezone, first_day_of_week, date_format, dashboard_landing_page "
            "FROM user_preferences WHERE user_id = ?",
            (user_id,),
        ).fetchone()
    if row is None:
        return {"user_id": user_id, **DEFAULT_PREFERENCES}
    return dict(row)


def save_user_preferences(
    user_id: int,
    *,
    timezone_name: str,
    first_day_of_week: str,
    date_format: str,
    dashboard_landing_page: str,
    database_path: str | Path | None = None,
) -> dict[str, Any]:
    user_id = _validate_user_id(user_id)
    timezone_name = validate_timezone(timezone_name)
    if first_day_of_week not in FIRST_DAYS:
        raise PreferenceError("Choose Monday or Sunday as the first day of the week.")
    if date_format not in DATE_FORMATS:
        raise PreferenceError("Choose one of the available date formats.")
    if dashboard_landing_page not in LANDING_PAGES:
        raise PreferenceError("Choose a dashboard landing page from the list.")
    with database_connection(database_path) as connection:
        connection.execute(
            "INSERT INTO user_preferences "
            "(user_id, timezone, first_day_of_week, date_format, dashboard_landing_page) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET timezone = excluded.timezone, "
            "first_day_of_week = excluded.first_day_of_week, date_format = excluded.date_format, "
            "dashboard_landing_page = excluded.dashboard_landing_page, "
            "updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')",
            (user_id, timezone_name, first_day_of_week, date_format, dashboard_landing_page),
        )
    return get_user_preferences(user_id, database_path)


def local_today(timezone_name: str = "Asia/Kolkata") -> date:
    return datetime.now(ZoneInfo(validate_timezone(timezone_name))).date()


def format_date(value: date | str, date_format: str = "YYYY-MM-DD") -> str:
    """Format a calendar date using one of the saved preference formats."""
    if isinstance(value, str):
        try:
            value = date.fromisoformat(value[:10])
        except ValueError:
            return value
    formats = {
        "YYYY-MM-DD": "%Y-%m-%d",
        "DD/MM/YYYY": "%d/%m/%Y",
        "MM/DD/YYYY": "%m/%d/%Y",
    }
    return value.strftime(formats.get(date_format, formats["YYYY-MM-DD"]))

