"""Production readiness, security boundaries, and end-to-end workflows."""

import tempfile
import unittest
import os
from datetime import date
from pathlib import Path

from bloomhabit.analytics import load_analytics_dataset, summarize_analytics
from bloomhabit.auth import login_user, register_user
from bloomhabit.database import database_connection, initialize_database
from bloomhabit.habits import create_habit, list_habits
from bloomhabit.preferences import get_user_preferences
from bloomhabit.profile import delete_account, export_habits_csv, export_user_json, get_profile
from bloomhabit.reminders import create_reminder, list_reminders
from bloomhabit.security import (
    get_authenticated_user,
    hash_password,
    logout,
    set_authenticated_user,
    verify_password,
)
from bloomhabit.tracking import mark_habit_complete


class ProductionReadinessTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "readiness.sqlite"
        initialize_database(self.database_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_scrypt_hashes_are_salted_bounded_and_session_is_public_only(self):
        first = hash_password("a-long-password")
        second = hash_password("a-long-password")
        self.assertNotEqual(first, second)
        self.assertTrue(verify_password("a-long-password", first))
        self.assertFalse(verify_password("wrong", first))
        self.assertFalse(verify_password("x", "scrypt$999999999999$8$1$00$00"))
        self.assertFalse(verify_password("x" * 1025, first))

        account = register_user("one@example.test", "first-password", "One", self.database_path)
        session = {}
        set_authenticated_user(session, account)
        self.assertEqual(get_authenticated_user(session), account)
        self.assertNotIn("password_hash", session["user"])
        logout(session)
        self.assertIsNone(get_authenticated_user(session))

    def test_registration_to_deletion_workflow_and_second_account_isolation(self):
        alice = register_user("alice@example.test", "alice-password", "Alice", self.database_path)
        bob = register_user("bob@example.test", "bobby-password", "Bob", self.database_path)
        alice_habit = create_habit(alice["id"], "Private walk", database_path=self.database_path)
        bob_habit = create_habit(bob["id"], "Private reading", database_path=self.database_path)
        mark_habit_complete(alice["id"], alice_habit["id"], date.today(), self.database_path)
        create_reminder(alice["id"], alice_habit["id"], "09:00", database_path=self.database_path)

        self.assertEqual(login_user("ALICE@example.test", "alice-password", self.database_path)["id"],
                         alice["id"])
        self.assertEqual([h["id"] for h in list_habits(alice["id"], database_path=self.database_path)],
                         [alice_habit["id"]])
        self.assertEqual(list_reminders(bob["id"], database_path=self.database_path), [])
        self.assertNotIn("Private reading", export_user_json(alice["id"], self.database_path))
        self.assertEqual(get_user_preferences(bob["id"], self.database_path)["timezone"], "Asia/Kolkata")

        self.assertTrue(delete_account(alice["id"], "alice-password", self.database_path))
        self.assertIsNone(login_user("alice@example.test", "alice-password", self.database_path))
        self.assertIsNotNone(get_profile(bob["id"], self.database_path))
        self.assertEqual([h["id"] for h in list_habits(bob["id"], database_path=self.database_path)],
                         [bob_habit["id"]])

    def test_csv_exports_neutralize_spreadsheet_formulas(self):
        account = register_user("csv@example.test", "csv-test-password", "CSV", self.database_path)
        create_habit(account["id"], "=HYPERLINK(\"https://example.test\")",
                     database_path=self.database_path)
        exported = export_habits_csv(account["id"], self.database_path)
        self.assertIn("'=HYPERLINK", exported)

    def test_empty_and_larger_history_workflows_and_query_indexes(self):
        account = register_user("many@example.test", "many-password", "Many", self.database_path)
        empty = load_analytics_dataset(account["id"], self.database_path)
        summary = summarize_analytics(empty, date.today(), date.today(), today=date.today())
        self.assertEqual(summary["completion_rate"], 0)
        self.assertEqual(summary["habit_performance"], [])

        for index in range(200):
            habit = create_habit(account["id"], f"Habit {index:03}", database_path=self.database_path)
            if index < 25:
                mark_habit_complete(account["id"], habit["id"], date.today(), self.database_path)
        dataset = load_analytics_dataset(account["id"], self.database_path)
        summary = summarize_analytics(dataset, date.today(), date.today(), today=date.today())
        self.assertEqual(len(dataset["habits"]), 200)
        self.assertEqual(summary["total_completions"], 25)
        self.assertEqual(summary["total_habits_created"], 200)

        with database_connection(self.database_path) as connection:
            habit_indexes = {row["name"] for row in connection.execute("PRAGMA index_list(habits)")}
            completion_indexes = {
                row["name"] for row in connection.execute("PRAGMA index_list(habit_completions)")
            }
        self.assertIn("idx_habits_user_active", habit_indexes)
        self.assertIn("idx_completions_user_date", completion_indexes)
        self.assertIn("idx_completions_user_habit_date", completion_indexes)

    def test_streamlit_navigation_pages_render_without_exceptions(self):
        from streamlit.testing.v1 import AppTest

        previous_database = os.environ.get("BLOOMHABIT_DATABASE")
        os.environ["BLOOMHABIT_DATABASE"] = str(self.database_path)
        account = register_user("ui@example.test", "ui-test-password", "UI User", self.database_path)
        try:
            app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"))
            app.session_state["user"] = account
            app.run()
            self.assertEqual(len(app.exception), 0)
            for destination in ("Analytics", "Reminders", "Profile", "Settings", "Daily dashboard"):
                app.radio(key=f"main_navigation_{account['id']}").set_value(destination)
                app.run()
                self.assertEqual(len(app.exception), 0, destination)
        finally:
            if previous_database is None:
                os.environ.pop("BLOOMHABIT_DATABASE", None)
            else:
                os.environ["BLOOMHABIT_DATABASE"] = previous_database


if __name__ == "__main__":
    unittest.main()
