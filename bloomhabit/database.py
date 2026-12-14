"""SQLite connection and schema initialization helpers."""

from __future__ import annotations

import os
import logging
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from collections.abc import Iterator


DEFAULT_DATABASE_PATH = Path(__file__).resolve().parent.parent / "bloomhabit.db"
_LOGGER = logging.getLogger("bloomhabit.database")


def get_database_path() -> Path:
    """Return the configured database path, defaulting to the project root."""
    return Path(os.environ.get("BLOOMHABIT_DATABASE", DEFAULT_DATABASE_PATH))


def connect(database_path: str | Path | None = None) -> sqlite3.Connection:
    """Open a SQLite connection with foreign key enforcement enabled."""
    path = Path(database_path) if database_path is not None else get_database_path()
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path), timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 10000")
    return connection


@contextmanager
def database_connection(database_path: str | Path | None = None) -> Iterator[sqlite3.Connection]:
    """Yield a connection and always close it after committing or rolling back."""
    try:
        connection = connect(database_path)
    except sqlite3.Error as error:
        _LOGGER.error("Database connection failed (%s)", type(error).__name__)
        raise
    try:
        with connection:
            yield connection
    except sqlite3.Error as error:
        if not isinstance(error, sqlite3.IntegrityError):
            _LOGGER.error("Database operation failed (%s)", type(error).__name__)
        raise
    finally:
        connection.close()


def initialize_database(database_path: str | Path | None = None) -> None:
    """Create the schema and safely add habit fields to earlier databases."""
    with database_connection(database_path) as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_hash TEXT NOT NULL,
                display_name TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
            );

            CREATE TABLE IF NOT EXISTS user_preferences (
                user_id INTEGER PRIMARY KEY,
                timezone TEXT NOT NULL DEFAULT 'Asia/Kolkata',
                first_day_of_week TEXT NOT NULL DEFAULT 'Monday'
                    CHECK (first_day_of_week IN ('Monday', 'Sunday')),
                date_format TEXT NOT NULL DEFAULT 'YYYY-MM-DD'
                    CHECK (date_format IN ('YYYY-MM-DD', 'DD/MM/YYYY', 'MM/DD/YYYY')),
                dashboard_landing_page TEXT NOT NULL DEFAULT 'Daily dashboard'
                    CHECK (dashboard_landing_page IN ('Daily dashboard', 'Analytics', 'Reminders', 'Profile', 'Settings')),
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS habits (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                category TEXT NOT NULL DEFAULT 'Personal',
                frequency TEXT NOT NULL DEFAULT 'Daily'
                    CHECK (frequency IN ('Daily', 'Weekly', 'Weekdays', 'Weekends')),
                is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                UNIQUE (id, user_id)
            );

            CREATE TABLE IF NOT EXISTS habit_completions (
                id INTEGER PRIMARY KEY,
                habit_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                completed_date TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                FOREIGN KEY (habit_id, user_id)
                    REFERENCES habits(id, user_id) ON DELETE CASCADE,
                UNIQUE (habit_id, completed_date)
            );

            CREATE TABLE IF NOT EXISTS habit_reminders (
                id INTEGER PRIMARY KEY,
                habit_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                reminder_time TEXT NOT NULL,
                timezone TEXT NOT NULL DEFAULT 'Asia/Kolkata',
                is_enabled INTEGER NOT NULL DEFAULT 1 CHECK (is_enabled IN (0, 1)),
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                FOREIGN KEY (habit_id, user_id)
                    REFERENCES habits(id, user_id) ON DELETE CASCADE,
                UNIQUE (habit_id, user_id),
                UNIQUE (id, user_id)
            );

            CREATE TABLE IF NOT EXISTS habit_reminder_days (
                reminder_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                weekday INTEGER NOT NULL CHECK (weekday BETWEEN 0 AND 6),
                FOREIGN KEY (reminder_id, user_id)
                    REFERENCES habit_reminders(id, user_id) ON DELETE CASCADE,
                PRIMARY KEY (reminder_id, weekday)
            );

            CREATE INDEX IF NOT EXISTS idx_habits_user_id ON habits(user_id);
            """
        )
        _migrate_habits(connection)
        _migrate_completions(connection)
        _migrate_reminders(connection)
        _migrate_preferences(connection)


def _migrate_habits(connection: sqlite3.Connection) -> None:
    """Add fields missing from existing habit tables without dropping user data."""
    columns = {row["name"] for row in connection.execute("PRAGMA table_info(habits)")}
    additions = {
        "description": "TEXT NOT NULL DEFAULT ''",
        "category": "TEXT NOT NULL DEFAULT 'Personal'",
        "frequency": "TEXT NOT NULL DEFAULT 'Daily'",
        "is_active": "INTEGER NOT NULL DEFAULT 1",
        "created_at": "TEXT NOT NULL DEFAULT ''",
        "updated_at": "TEXT NOT NULL DEFAULT ''",
    }
    for name, definition in additions.items():
        if name not in columns:
            connection.execute(f"ALTER TABLE habits ADD COLUMN {name} {definition}")
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_habits_user_active ON habits(user_id, is_active)"
    )

    # Normalize any older or manually inserted values before enforcing choices.
    connection.execute(
        "UPDATE habits SET frequency = 'Daily' "
        "WHERE frequency NOT IN ('Daily', 'Weekly', 'Weekdays', 'Weekends')"
    )
    connection.execute("UPDATE habits SET is_active = CASE WHEN is_active = 0 THEN 0 ELSE 1 END")
    connection.execute(
        "UPDATE habits SET created_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
        "WHERE created_at IS NULL OR created_at = ''"
    )
    connection.execute(
        "UPDATE habits SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
        "WHERE updated_at IS NULL OR updated_at = ''"
    )
    connection.executescript(
        """
        CREATE TRIGGER IF NOT EXISTS habits_validate_frequency_insert
        BEFORE INSERT ON habits
        WHEN NEW.frequency NOT IN ('Daily', 'Weekly', 'Weekdays', 'Weekends')
        BEGIN SELECT RAISE(ABORT, 'Invalid habit frequency'); END;
        CREATE TRIGGER IF NOT EXISTS habits_validate_frequency_update
        BEFORE UPDATE OF frequency ON habits
        WHEN NEW.frequency NOT IN ('Daily', 'Weekly', 'Weekdays', 'Weekends')
        BEGIN SELECT RAISE(ABORT, 'Invalid habit frequency'); END;
        CREATE TRIGGER IF NOT EXISTS habits_validate_active_insert
        BEFORE INSERT ON habits WHEN NEW.is_active NOT IN (0, 1)
        BEGIN SELECT RAISE(ABORT, 'Invalid habit active state'); END;
        CREATE TRIGGER IF NOT EXISTS habits_validate_active_update
        BEFORE UPDATE OF is_active ON habits WHEN NEW.is_active NOT IN (0, 1)
        BEGIN SELECT RAISE(ABORT, 'Invalid habit active state'); END;
        """
    )


def _migrate_completions(connection: sqlite3.Connection) -> None:
    """Bring an existing completion table up to the Phase 3 minimum safely."""
    columns = {row["name"] for row in connection.execute("PRAGMA table_info(habit_completions)")}
    if "user_id" not in columns:
        connection.execute("ALTER TABLE habit_completions ADD COLUMN user_id INTEGER")
        connection.execute(
            "UPDATE habit_completions SET user_id = ("
            "SELECT user_id FROM habits WHERE habits.id = habit_completions.habit_id) "
            "WHERE user_id IS NULL"
        )
    if "created_at" not in columns:
        connection.execute("ALTER TABLE habit_completions ADD COLUMN created_at TEXT NOT NULL DEFAULT ''")

    # Remove orphaned or mismatched legacy rows, then retain the earliest row
    # when older schemas allowed duplicate habit/date records.
    connection.execute(
        "DELETE FROM habit_completions WHERE user_id IS NULL OR NOT EXISTS ("
        "SELECT 1 FROM habits WHERE habits.id = habit_completions.habit_id "
        "AND habits.user_id = habit_completions.user_id)"
    )
    connection.execute(
        "DELETE FROM habit_completions WHERE id NOT IN ("
        "SELECT MIN(id) FROM habit_completions GROUP BY habit_id, completed_date)"
    )
    connection.execute(
        "UPDATE habit_completions SET created_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') "
        "WHERE created_at IS NULL OR created_at = ''"
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_completions_user_date "
        "ON habit_completions(user_id, completed_date)"
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_completions_user_habit_date "
        "ON habit_completions(user_id, habit_id, completed_date)"
    )
    connection.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_completions_habit_date_unique "
        "ON habit_completions(habit_id, completed_date)"
    )


def _migrate_reminders(connection: sqlite3.Connection) -> None:
    """Ensure reminder lookups remain fast on new and existing databases."""
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_reminders_user_enabled "
        "ON habit_reminders(user_id, is_enabled)"
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_reminder_days_reminder "
        "ON habit_reminder_days(reminder_id, weekday)"
    )


def _migrate_preferences(connection: sqlite3.Connection) -> None:
    """Backfill default preferences for existing accounts without changing data."""
    connection.execute(
        "INSERT OR IGNORE INTO user_preferences (user_id) SELECT id FROM users"
    )

