"""Focused regression and isolation checks for Phase 2 habit management."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from bloomhabit.auth import AuthError, login_user, register_user
from bloomhabit.database import initialize_database
from bloomhabit.habits import (
    HabitError,
    create_habit,
    delete_habit,
    get_habit,
    list_habits,
    set_habit_active,
    update_habit,
)
from bloomhabit.security import set_authenticated_user
from bloomhabit.ui import dashboard_greeting


class HabitManagementTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "test.sqlite"
        initialize_database(self.database_path)
        self.alice = register_user("alice@example.com", "alice-password", "Alice", self.database_path)
        self.bob = register_user("bob@example.com", "bob-password", "Bob", self.database_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_create_view_details_edit_archive_reactivate_delete(self):
        habit = create_habit(self.alice["id"], " Read daily ", "A few pages", "Learning", "Daily",
                             self.database_path)
        self.assertEqual(habit["name"], "Read daily")
        self.assertEqual(list_habits(self.alice["id"], database_path=self.database_path)[0]["id"], habit["id"])
        self.assertEqual(get_habit(self.alice["id"], habit["id"], self.database_path)["description"], "A few pages")
        self.assertTrue(update_habit(self.alice["id"], habit["id"], "Read", "Books", "Personal", "Weekly",
                                     self.database_path))
        self.assertEqual(get_habit(self.alice["id"], habit["id"], self.database_path)["frequency"], "Weekly")
        self.assertTrue(set_habit_active(self.alice["id"], habit["id"], False, self.database_path))
        self.assertEqual(list_habits(self.alice["id"], include_archived=False,
                                     database_path=self.database_path), [])
        self.assertEqual(get_habit(self.alice["id"], habit["id"], self.database_path)["is_active"], 0)
        self.assertTrue(set_habit_active(self.alice["id"], habit["id"], True, self.database_path))
        self.assertEqual(get_habit(self.alice["id"], habit["id"], self.database_path)["is_active"], 1)
        self.assertTrue(delete_habit(self.alice["id"], habit["id"], self.database_path))
        self.assertIsNone(get_habit(self.alice["id"], habit["id"], self.database_path))

    def test_empty_invalid_values_and_unauthorized_identity(self):
        self.assertEqual(list_habits(self.alice["id"], database_path=self.database_path), [])
        with self.assertRaises(HabitError):
            create_habit(self.alice["id"], "   ", database_path=self.database_path)
        with self.assertRaises(HabitError):
            create_habit(self.alice["id"], "Walk", category="Made up", database_path=self.database_path)
        with self.assertRaises(HabitError):
            create_habit(self.alice["id"], "Walk", frequency="Sometimes", database_path=self.database_path)
        with self.assertRaises(HabitError):
            create_habit(self.alice["id"], "x" * 81, database_path=self.database_path)
        with self.assertRaises(HabitError):
            list_habits(0, database_path=self.database_path)

    def test_user_isolation_for_read_update_delete(self):
        alice_habit = create_habit(self.alice["id"], "Private habit", database_path=self.database_path)
        bob_habit = create_habit(self.bob["id"], "Bob habit", database_path=self.database_path)
        self.assertEqual([h["name"] for h in list_habits(self.alice["id"], database_path=self.database_path)],
                         ["Private habit"])
        self.assertIsNone(get_habit(self.bob["id"], alice_habit["id"], self.database_path))
        self.assertFalse(update_habit(self.bob["id"], alice_habit["id"], "Stolen", database_path=self.database_path))
        self.assertFalse(delete_habit(self.bob["id"], alice_habit["id"], self.database_path))
        self.assertEqual(get_habit(self.alice["id"], alice_habit["id"], self.database_path)["name"], "Private habit")
        self.assertEqual(get_habit(self.bob["id"], bob_habit["id"], self.database_path)["name"], "Bob habit")

    def test_phase_one_auth_regression(self):
        self.assertEqual(login_user("ALICE@example.com", "alice-password", self.database_path)["id"],
                         self.alice["id"])
        self.assertIsNone(login_user("alice@example.com", "incorrect", self.database_path))
        with self.assertRaises(AuthError):
            register_user("ALICE@example.com", "other-password", "Alice 2", self.database_path)

    def test_dashboard_greeting_uses_each_authenticated_accounts_name(self):
        alice_session = {}
        bob_session = {}
        set_authenticated_user(alice_session, self.alice)
        set_authenticated_user(bob_session, self.bob)
        self.assertEqual(dashboard_greeting(alice_session), "Hello, Alice! 👋")
        self.assertEqual(dashboard_greeting(bob_session), "Hello, Bob! 👋")
        self.assertIsNone(dashboard_greeting({}))

    def test_migrates_legacy_habits_table_without_losing_rows(self):
        legacy_path = Path(self.temp_dir.name) / "legacy.sqlite"
        connection = sqlite3.connect(legacy_path)
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE, "
                               "password_hash TEXT NOT NULL, display_name TEXT NOT NULL, "
                               "created_at TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL DEFAULT '')")
            connection.execute("INSERT INTO users (email, password_hash, display_name) VALUES (?, ?, ?)",
                               ("legacy@example.com", "unused", "Legacy"))
            connection.execute("CREATE TABLE habits (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, "
                               "name TEXT NOT NULL, UNIQUE (id, user_id), "
                               "FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE)")
            connection.execute("INSERT INTO habits (user_id, name) VALUES (1, 'Keep me')")
            connection.commit()
        finally:
            connection.close()
        initialize_database(legacy_path)
        migrated = list_habits(1, database_path=legacy_path)[0]
        self.assertEqual(migrated["name"], "Keep me")
        self.assertEqual(migrated["category"], "Personal")
        self.assertEqual(migrated["frequency"], "Daily")
        self.assertEqual(migrated["is_active"], 1)
        self.assertTrue(migrated["created_at"])


if __name__ == "__main__":
    unittest.main()
