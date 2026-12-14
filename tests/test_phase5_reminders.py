"""Reminder settings, schedule, state, timezone, and isolation tests."""

import tempfile
import unittest
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from bloomhabit.auth import register_user
from bloomhabit.database import database_connection, initialize_database
from bloomhabit.habits import create_habit, delete_habit, set_habit_active
from bloomhabit.reminders import (
    DEFAULT_TIMEZONE,
    ReminderError,
    classify_reminders,
    create_reminder,
    delete_reminder,
    get_reminder,
    get_reminder_dashboard,
    list_reminders,
    set_reminder_enabled,
    update_reminder,
)
from bloomhabit.tracking import mark_habit_complete


class ReminderSettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "reminders.sqlite"
        initialize_database(self.database_path)
        self.alice = register_user("alice@example.com", "alice-password", "Alice", self.database_path)
        self.bob = register_user("bob@example.com", "bob-password", "Bob", self.database_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_create_view_edit_enable_disable_and_delete_settings(self):
        habit = create_habit(self.alice["id"], "Read", frequency="Weekly",
                             database_path=self.database_path)
        reminder = create_reminder(self.alice["id"], habit["id"], "08:15", [0, 2],
                                   database_path=self.database_path)
        self.assertEqual(reminder["reminder_time"], "08:15")
        self.assertEqual(reminder["timezone"], DEFAULT_TIMEZONE)
        self.assertEqual(reminder["days"], (0, 2))
        self.assertEqual(get_reminder(self.alice["id"], reminder["id"], self.database_path)["habit_name"], "Read")
        self.assertEqual(len(list_reminders(self.alice["id"], database_path=self.database_path)), 1)
        self.assertTrue(set_reminder_enabled(self.alice["id"], reminder["id"], False, self.database_path))
        self.assertEqual(list_reminders(self.alice["id"], include_disabled=False,
                                        database_path=self.database_path), [])
        self.assertTrue(update_reminder(self.alice["id"], reminder["id"], time(9, 45), [4, 6],
                                        is_enabled=False, database_path=self.database_path))
        updated = get_reminder(self.alice["id"], reminder["id"], self.database_path)
        self.assertEqual(updated["reminder_time"], "09:45")
        self.assertEqual(updated["days"], (4, 6))
        self.assertTrue(set_reminder_enabled(self.alice["id"], reminder["id"], True, self.database_path))
        self.assertTrue(delete_reminder(self.alice["id"], reminder["id"], self.database_path))
        self.assertIsNone(get_reminder(self.alice["id"], reminder["id"], self.database_path))

    def test_daily_weekday_weekend_and_weekly_schedule_rules(self):
        daily = create_habit(self.alice["id"], "Daily", "", "Personal", "Daily", self.database_path)
        weekdays = create_habit(self.alice["id"], "Weekdays", "", "Personal", "Weekdays", self.database_path)
        weekends = create_habit(self.alice["id"], "Weekends", "", "Personal", "Weekends", self.database_path)
        weekly = create_habit(self.alice["id"], "Weekly", "", "Personal", "Weekly", self.database_path)
        daily_reminder = create_reminder(self.alice["id"], daily["id"], "07:00", [],
                                         database_path=self.database_path)
        weekday_reminder = create_reminder(self.alice["id"], weekdays["id"], "07:00", [6],
                                           database_path=self.database_path)
        weekend_reminder = create_reminder(self.alice["id"], weekends["id"], "07:00", [0],
                                           database_path=self.database_path)
        weekly_reminder = create_reminder(self.alice["id"], weekly["id"], "07:00", [1, 4],
                                          database_path=self.database_path)
        self.assertEqual(daily_reminder["days"], (0, 1, 2, 3, 4, 5, 6))
        self.assertEqual(weekday_reminder["days"], (0, 1, 2, 3, 4))
        self.assertEqual(weekend_reminder["days"], (5, 6))
        self.assertEqual(weekly_reminder["days"], (1, 4))
        with self.assertRaises(ReminderError):
            create_reminder(self.alice["id"], weekly["id"], "07:00", [],
                             database_path=self.database_path)

    def test_invalid_time_timezone_duplicate_and_archived_habit(self):
        habit = create_habit(self.alice["id"], "Walk", database_path=self.database_path)
        with self.assertRaises(ReminderError):
            create_reminder(self.alice["id"], habit["id"], "25:71", database_path=self.database_path)
        with self.assertRaises(ReminderError):
            create_reminder(self.alice["id"], habit["id"], "09:00", timezone_name="Mars/Olympus",
                             database_path=self.database_path)
        reminder = create_reminder(self.alice["id"], habit["id"], "09:00", database_path=self.database_path)
        with self.assertRaises(ReminderError):
            create_reminder(self.alice["id"], habit["id"], "10:00", database_path=self.database_path)
        set_habit_active(self.alice["id"], habit["id"], False, self.database_path)
        self.assertEqual(list_reminders(self.alice["id"], database_path=self.database_path), [])
        self.assertEqual(get_reminder_dashboard(self.alice["id"], database_path=self.database_path)["today"], [])
        with self.assertRaises(ReminderError):
            set_reminder_enabled(self.alice["id"], reminder["id"], True, self.database_path)
        with self.assertRaises(ReminderError):
            create_reminder(self.alice["id"], habit["id"], "11:00", database_path=self.database_path)

    def test_user_isolation_and_cascading_delete(self):
        alice_habit = create_habit(self.alice["id"], "Private", database_path=self.database_path)
        bob_habit = create_habit(self.bob["id"], "Bob habit", database_path=self.database_path)
        alice_reminder = create_reminder(self.alice["id"], alice_habit["id"], "09:00",
                                         database_path=self.database_path)
        bob_reminder = create_reminder(self.bob["id"], bob_habit["id"], "10:00",
                                       database_path=self.database_path)
        self.assertIsNone(get_reminder(self.bob["id"], alice_reminder["id"], self.database_path))
        self.assertFalse(update_reminder(self.bob["id"], alice_reminder["id"], "08:00", [],
                                         is_enabled=True, database_path=self.database_path))
        self.assertFalse(delete_reminder(self.bob["id"], alice_reminder["id"], self.database_path))
        self.assertEqual([row["id"] for row in list_reminders(self.alice["id"],
                                                               database_path=self.database_path)],
                         [alice_reminder["id"]])
        self.assertEqual([row["id"] for row in list_reminders(self.bob["id"],
                                                               database_path=self.database_path)],
                         [bob_reminder["id"]])
        self.assertTrue(delete_habit(self.alice["id"], alice_habit["id"], self.database_path))
        with database_connection(self.database_path) as connection:
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM habit_reminders WHERE id = ?", (alice_reminder["id"],)
            ).fetchone()[0], 0)
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM habit_reminder_days WHERE reminder_id = ?", (alice_reminder["id"],)
            ).fetchone()[0], 0)

    def test_migration_is_idempotent_and_enforces_owner_foreign_keys(self):
        initialize_database(self.database_path)
        with database_connection(self.database_path) as connection:
            reminder_fks = connection.execute("PRAGMA foreign_key_list(habit_reminders)").fetchall()
            day_fks = connection.execute("PRAGMA foreign_key_list(habit_reminder_days)").fetchall()
            indexes = {row["name"] for row in connection.execute("PRAGMA index_list(habit_reminders)")}
        self.assertEqual(len(reminder_fks), 2)
        self.assertEqual(len(day_fks), 2)
        self.assertIn("idx_reminders_user_enabled", indexes)


class ReminderScheduleTests(unittest.TestCase):
    def test_daily_weekday_weekend_and_weekly_day_selection(self):
        # 10:30 Sunday in Asia/Kolkata.
        now = datetime(2026, 5, 17, 5, 0, tzinfo=timezone.utc)
        reminders = [
            {"id": 1, "habit_id": 1, "habit_name": "Every day", "reminder_time": "09:00",
             "timezone": DEFAULT_TIMEZONE, "is_enabled": 1, "days": tuple(range(7))},
            {"id": 2, "habit_id": 2, "habit_name": "Weekdays", "reminder_time": "09:00",
             "timezone": DEFAULT_TIMEZONE, "is_enabled": 1, "days": tuple(range(5))},
            {"id": 3, "habit_id": 3, "habit_name": "Weekend", "reminder_time": "09:00",
             "timezone": DEFAULT_TIMEZONE, "is_enabled": 1, "days": (5, 6)},
            {"id": 4, "habit_id": 4, "habit_name": "Weekly Sunday", "reminder_time": "09:00",
             "timezone": DEFAULT_TIMEZONE, "is_enabled": 1, "days": (6,)},
        ]
        result = classify_reminders(reminders, {}, now)
        self.assertEqual({row["habit_name"] for row in result["today"]},
                         {"Every day", "Weekend", "Weekly Sunday"})

    def test_due_upcoming_missed_and_completed_states_are_recalculated(self):
        # 11:30 Monday in Asia/Kolkata.
        now = datetime(2026, 5, 18, 6, 0, tzinfo=timezone.utc)
        reminders = [
            {"id": 1, "habit_id": 1, "habit_name": "Due", "reminder_time": "09:00",
             "timezone": DEFAULT_TIMEZONE, "is_enabled": 1, "is_active": 1, "days": tuple(range(7))},
            {"id": 2, "habit_id": 2, "habit_name": "Upcoming", "reminder_time": "14:00",
             "timezone": DEFAULT_TIMEZONE, "is_enabled": 1, "is_active": 1, "days": (0, 1, 2, 3, 4)},
            {"id": 3, "habit_id": 3, "habit_name": "Done", "reminder_time": "10:00",
             "timezone": DEFAULT_TIMEZONE, "is_enabled": 1, "is_active": 1, "days": (0,)},
        ]
        completed = {3: {"2026-05-18"}}
        first = classify_reminders(reminders, completed, now)
        second = classify_reminders(reminders, completed, now)
        self.assertEqual([row["habit_name"] for row in first["due"]], ["Due"])
        self.assertEqual([row["habit_name"] for row in first["upcoming"]], ["Upcoming"])
        self.assertEqual([row["habit_name"] for row in first["completed"]], ["Done"])
        self.assertEqual({row["habit_name"] for row in first["missed"]}, {"Due", "Upcoming", "Done"})
        self.assertEqual(first, second)  # Reruns derive status without making notifications.

    def test_timezone_converts_current_time_and_local_schedule_day(self):
        reminder = {
            "id": 7, "habit_id": 7, "habit_name": "Morning practice", "reminder_time": "09:00",
            "timezone": "Asia/Kolkata", "is_enabled": 1, "is_active": 1, "days": tuple(range(7)),
        }
        before = datetime(2026, 5, 18, 3, 29, tzinfo=timezone.utc)  # 08:59 India
        at_time = datetime(2026, 5, 18, 3, 30, tzinfo=timezone.utc)  # 09:00 India
        self.assertEqual(classify_reminders([reminder], {}, before)["upcoming"][0]["local_time"], "9:00 AM")
        self.assertEqual(classify_reminders([reminder], {}, at_time)["due"][0]["local_timezone"], "Asia/Kolkata")

    def test_completion_synchronizes_today_status_in_dashboard(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = Path(temp_dir) / "sync.sqlite"
            initialize_database(database_path)
            user = register_user("sync@example.com", "sync-password", "Sync", database_path)
            habit = create_habit(user["id"], "Meditate", database_path=database_path)
            reminder = create_reminder(user["id"], habit["id"], "00:01", database_path=database_path)
            local_today = datetime.now(ZoneInfo(DEFAULT_TIMEZONE)).date()
            before = get_reminder_dashboard(user["id"], database_path=database_path)
            self.assertEqual(len(before["due"]), 1)
            mark_habit_complete(user["id"], habit["id"], date.today(), database_path)
            after = get_reminder_dashboard(user["id"], database_path=database_path)
            if local_today.weekday() in reminder["days"]:
                self.assertEqual(len(after["completed"]), 1)
                self.assertEqual(len(after["due"]), 0)


if __name__ == "__main__":
    unittest.main()
