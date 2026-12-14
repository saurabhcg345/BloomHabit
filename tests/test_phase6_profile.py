"""Profile, preferences, export, deletion, and cross-phase tests."""

import csv
import io
import json
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

from bloomhabit.auth import login_user, register_user
from bloomhabit.database import database_connection, initialize_database
from bloomhabit.habits import create_habit
from bloomhabit.preferences import (
    DEFAULT_PREFERENCES,
    PreferenceError,
    get_user_preferences,
    save_user_preferences,
)
from bloomhabit.profile import (
    ProfileError,
    change_password,
    delete_account,
    export_completions_csv,
    export_habits_csv,
    export_reminders_csv,
    export_user_json,
    get_profile,
    update_display_name,
)
from bloomhabit.reminders import create_reminder, get_reminder_dashboard, list_reminders
from bloomhabit.tracking import mark_habit_complete


class ProfileAndPreferencesTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "profile.sqlite"
        initialize_database(self.database_path)
        self.alice = register_user("alice@example.com", "alice-password", "Alice", self.database_path)
        self.bob = register_user("bob@example.com", "bob-password", "Bob", self.database_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_profile_view_edit_and_account_statistics(self):
        habit = create_habit(self.alice["id"], "Read", database_path=self.database_path)
        mark_habit_complete(self.alice["id"], habit["id"], date.today(), self.database_path)
        profile = get_profile(self.alice["id"], self.database_path)
        self.assertEqual(profile["email"], "alice@example.com")
        self.assertEqual(profile["display_name"], "Alice")
        self.assertEqual(profile["total_habits"], 1)
        self.assertEqual(profile["total_completions"], 1)
        self.assertNotIn("password_hash", profile)
        self.assertTrue(profile["created_at"])
        self.assertEqual(update_display_name(self.alice["id"], "  Alice Bloom  ", self.database_path),
                         "Alice Bloom")
        self.assertEqual(get_profile(self.alice["id"], self.database_path)["display_name"], "Alice Bloom")
        self.assertEqual(get_profile(self.bob["id"], self.database_path)["display_name"], "Bob")

    def test_password_change_requires_current_password_and_valid_confirmation(self):
        with self.assertRaises(ProfileError):
            change_password(self.alice["id"], "wrong-current", "NewSecurePass123", "NewSecurePass123",
                            self.database_path)
        with self.assertRaises(ProfileError):
            change_password(self.alice["id"], "alice-password", "weak", "weak", self.database_path)
        with self.assertRaises(ProfileError):
            change_password(self.alice["id"], "alice-password", "NewSecurePass123", "Different123",
                            self.database_path)
        change_password(self.alice["id"], "alice-password", "NewSecurePass123", "NewSecurePass123",
                        self.database_path)
        self.assertIsNone(login_user("alice@example.com", "alice-password", self.database_path))
        self.assertEqual(login_user("alice@example.com", "NewSecurePass123", self.database_path)["id"],
                         self.alice["id"])
        self.assertEqual(login_user("bob@example.com", "bob-password", self.database_path)["id"],
                         self.bob["id"])

    def test_preferences_persist_and_apply_timezone_to_existing_reminders(self):
        habit = create_habit(self.alice["id"], "Morning walk", database_path=self.database_path)
        reminder = create_reminder(self.alice["id"], habit["id"], "09:00", database_path=self.database_path)
        saved = save_user_preferences(
            self.alice["id"], timezone_name="America/Los_Angeles",
            first_day_of_week="Sunday", date_format="DD/MM/YYYY",
            dashboard_landing_page="Analytics", database_path=self.database_path,
        )
        self.assertEqual(saved["timezone"], "America/Los_Angeles")
        self.assertEqual(saved["first_day_of_week"], "Sunday")
        self.assertEqual(saved["date_format"], "DD/MM/YYYY")
        self.assertEqual(get_user_preferences(self.alice["id"], self.database_path), saved)
        self.assertEqual(list_reminders(self.alice["id"], database_path=self.database_path)[0]["timezone"],
                         "America/Los_Angeles")
        self.assertEqual(reminder["timezone"], "Asia/Kolkata")  # stored time settings remain intact
        # 08:00 local in Los Angeles; this would be past 09:00 in Kolkata.
        now = datetime(2026, 5, 18, 15, 0, tzinfo=timezone.utc)
        dashboard = get_reminder_dashboard(self.alice["id"], now, self.database_path)
        self.assertEqual([item["habit_id"] for item in dashboard["upcoming"]], [habit["id"]])
        self.assertEqual(dashboard["upcoming"][0]["local_timezone"], "America/Los_Angeles")
        with self.assertRaises(PreferenceError):
            save_user_preferences(self.alice["id"], timezone_name="Invalid/Zone",
                                  first_day_of_week="Tuesday", date_format="bad",
                                  dashboard_landing_page="Home", database_path=self.database_path)

    def test_json_and_csv_exports_are_complete_formatted_and_secret_free(self):
        habit = create_habit(self.alice["id"], "Read, reflect", "A short daily practice",
                             category="Learning", database_path=self.database_path)
        mark_habit_complete(self.alice["id"], habit["id"], date.today(), self.database_path)
        create_reminder(self.alice["id"], habit["id"], "08:45", database_path=self.database_path)
        payload = json.loads(export_user_json(self.alice["id"], self.database_path))
        serialized = json.dumps(payload)
        self.assertEqual(payload["profile"]["email"], "alice@example.com")
        self.assertEqual(len(payload["habits"]), 1)
        self.assertEqual(len(payload["habit_completions"]), 1)
        self.assertEqual(len(payload["reminders"]), 1)
        self.assertNotIn("password_hash", serialized)
        self.assertNotIn("salt", serialized.lower())

        habits_rows = list(csv.DictReader(io.StringIO(export_habits_csv(self.alice["id"], self.database_path))))
        completion_rows = list(csv.DictReader(io.StringIO(
            export_completions_csv(self.alice["id"], self.database_path)
        )))
        reminder_rows = list(csv.DictReader(io.StringIO(
            export_reminders_csv(self.alice["id"], self.database_path)
        )))
        self.assertEqual(habits_rows[0]["name"], "Read, reflect")
        self.assertEqual(completion_rows[0]["habit_name"], "Read, reflect")
        self.assertEqual(reminder_rows[0]["days"], "Monday, Tuesday, Wednesday, Thursday, Friday, Saturday, Sunday")
        self.assertEqual(reminder_rows[0]["timezone"], "Asia/Kolkata")

    def test_exports_are_isolated_between_accounts(self):
        alice_habit = create_habit(self.alice["id"], "Alice secret habit", database_path=self.database_path)
        bob_habit = create_habit(self.bob["id"], "Bob private habit", database_path=self.database_path)
        mark_habit_complete(self.alice["id"], alice_habit["id"], date.today(), self.database_path)
        mark_habit_complete(self.bob["id"], bob_habit["id"], date.today(), self.database_path)
        alice_export = export_user_json(self.alice["id"], self.database_path)
        bob_export = export_user_json(self.bob["id"], self.database_path)
        self.assertIn("Alice secret habit", alice_export)
        self.assertNotIn("Bob private habit", alice_export)
        self.assertIn("Bob private habit", bob_export)
        self.assertNotIn("Alice secret habit", bob_export)
        self.assertEqual(len(json.loads(alice_export)["habit_completions"]), 1)
        self.assertEqual(len(json.loads(bob_export)["habit_completions"]), 1)

    def test_account_deletion_verifies_password_and_cascades_owned_data(self):
        alice_habit = create_habit(self.alice["id"], "Alice habit", database_path=self.database_path)
        bob_habit = create_habit(self.bob["id"], "Bob habit", database_path=self.database_path)
        mark_habit_complete(self.alice["id"], alice_habit["id"], date.today(), self.database_path)
        alice_reminder = create_reminder(self.alice["id"], alice_habit["id"], "09:00",
                                         database_path=self.database_path)
        create_reminder(self.bob["id"], bob_habit["id"], "10:00", database_path=self.database_path)
        save_user_preferences(self.alice["id"], timezone_name="Asia/Kolkata",
                              first_day_of_week="Sunday", date_format="MM/DD/YYYY",
                              dashboard_landing_page="Reminders", database_path=self.database_path)
        with self.assertRaises(ProfileError):
            delete_account(self.alice["id"], "incorrect-password", self.database_path)
        self.assertIsNotNone(get_profile(self.alice["id"], self.database_path))
        self.assertTrue(delete_account(self.alice["id"], "alice-password", self.database_path))
        self.assertIsNone(get_profile(self.alice["id"], self.database_path))
        self.assertIsNotNone(get_profile(self.bob["id"], self.database_path))
        with database_connection(self.database_path) as connection:
            for table in ("habits", "habit_completions", "habit_reminders", "habit_reminder_days",
                          "user_preferences"):
                self.assertEqual(connection.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE user_id = ?", (self.alice["id"],)
                ).fetchone()[0], 0, table)
            self.assertGreater(connection.execute(
                "SELECT COUNT(*) FROM habit_reminders WHERE user_id = ?", (self.bob["id"],)
            ).fetchone()[0], 0)

    def test_existing_accounts_receive_default_preferences_idempotently(self):
        with database_connection(self.database_path) as connection:
            connection.execute("DELETE FROM user_preferences WHERE user_id = ?", (self.alice["id"],))
        initialize_database(self.database_path)
        initialize_database(self.database_path)
        preferences = get_user_preferences(self.alice["id"], self.database_path)
        self.assertEqual({key: preferences[key] for key in DEFAULT_PREFERENCES}, DEFAULT_PREFERENCES)
        with database_connection(self.database_path) as connection:
            fk_rows = connection.execute("PRAGMA foreign_key_list(user_preferences)").fetchall()
        self.assertEqual(len(fk_rows), 1)


if __name__ == "__main__":
    unittest.main()
