"""Daily completion, progress, streak, migration, and isolation tests."""

import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from bloomhabit.analytics import calculate_streaks
from bloomhabit.auth import login_user, register_user
from bloomhabit.database import database_connection, initialize_database
from bloomhabit.habits import create_habit, delete_habit, set_habit_active
from bloomhabit.tracking import (
    TrackingError,
    get_completion_history,
    get_daily_progress,
    mark_habit_complete,
    undo_habit_completion,
)


class DailyTrackingTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "tracking.sqlite"
        initialize_database(self.database_path)
        self.alice = register_user("alice@example.com", "alice-password", "Alice", self.database_path)
        self.bob = register_user("bob@example.com", "bob-password", "Bob", self.database_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_completion_undo_duplicate_and_past_date(self):
        habit = create_habit(self.alice["id"], "Read", database_path=self.database_path)
        today = date.today()
        yesterday = today - timedelta(days=1)
        self.assertTrue(mark_habit_complete(self.alice["id"], habit["id"], today, self.database_path))
        self.assertFalse(mark_habit_complete(self.alice["id"], habit["id"], today.isoformat(), self.database_path))
        self.assertTrue(mark_habit_complete(self.alice["id"], habit["id"], yesterday, self.database_path))
        initialize_database(self.database_path)
        self.assertEqual(get_completion_history(self.alice["id"], habit["id"], self.database_path),
                         [today.isoformat(), yesterday.isoformat()])
        self.assertTrue(undo_habit_completion(self.alice["id"], habit["id"], today, self.database_path))
        self.assertFalse(undo_habit_completion(self.alice["id"], habit["id"], today, self.database_path))

    def test_archived_habits_cannot_be_completed(self):
        habit = create_habit(self.alice["id"], "Rest", database_path=self.database_path)
        self.assertTrue(set_habit_active(self.alice["id"], habit["id"], False, self.database_path))
        with self.assertRaises(TrackingError):
            mark_habit_complete(self.alice["id"], habit["id"], date.today(), self.database_path)
        self.assertEqual(get_completion_history(self.alice["id"], habit["id"], self.database_path), [])

    def test_daily_progress_calculations_and_archived_exclusion(self):
        first = create_habit(self.alice["id"], "Walk", database_path=self.database_path)
        create_habit(self.alice["id"], "Read", database_path=self.database_path)
        archived = create_habit(self.alice["id"], "Old habit", database_path=self.database_path)
        set_habit_active(self.alice["id"], archived["id"], False, self.database_path)
        chosen = date.today() - timedelta(days=2)
        mark_habit_complete(self.alice["id"], first["id"], chosen, self.database_path)
        progress = get_daily_progress(self.alice["id"], chosen, self.database_path)
        self.assertEqual(progress["total"], 2)
        self.assertEqual(progress["completed"], 1)
        self.assertEqual(progress["remaining"], 1)
        self.assertEqual(progress["percentage"], 50)
        empty = get_daily_progress(self.bob["id"], chosen, self.database_path)
        self.assertEqual((empty["total"], empty["completed"], empty["percentage"]), (0, 0, 0))

    def test_two_account_completion_isolation(self):
        alice_habit = create_habit(self.alice["id"], "Alice private", database_path=self.database_path)
        bob_habit = create_habit(self.bob["id"], "Bob private", database_path=self.database_path)
        selected = date.today() - timedelta(days=1)
        mark_habit_complete(self.alice["id"], alice_habit["id"], selected, self.database_path)
        self.assertEqual(get_completion_history(self.bob["id"], alice_habit["id"], self.database_path), [])
        self.assertFalse(undo_habit_completion(self.bob["id"], alice_habit["id"], selected,
                                               self.database_path))
        with self.assertRaises(TrackingError):
            mark_habit_complete(self.bob["id"], alice_habit["id"], selected, self.database_path)
        self.assertEqual(get_daily_progress(self.bob["id"], selected, self.database_path)["completed"], 0)
        mark_habit_complete(self.bob["id"], bob_habit["id"], selected, self.database_path)
        self.assertEqual(get_completion_history(self.alice["id"], bob_habit["id"], self.database_path), [])

    def test_dates_are_validated_and_stored_as_iso_calendar_dates(self):
        habit = create_habit(self.alice["id"], "Journal", database_path=self.database_path)
        selected = date.today() - timedelta(days=12)
        mark_habit_complete(self.alice["id"], habit["id"], selected.isoformat(), self.database_path)
        with database_connection(self.database_path) as connection:
            stored = connection.execute(
                "SELECT completed_date FROM habit_completions WHERE habit_id = ? AND user_id = ?",
                (habit["id"], self.alice["id"]),
            ).fetchone()[0]
        self.assertEqual(stored, selected.strftime("%Y-%m-%d"))
        with self.assertRaises(TrackingError):
            mark_habit_complete(self.alice["id"], habit["id"], "12/31/2025", self.database_path)
        with self.assertRaises(TrackingError):
            mark_habit_complete(self.alice["id"], habit["id"], date.today() + timedelta(days=1),
                                self.database_path)

    def test_habit_deletion_cascades_to_completion_history(self):
        habit = create_habit(self.alice["id"], "Stretch", database_path=self.database_path)
        selected = date.today()
        mark_habit_complete(self.alice["id"], habit["id"], selected, self.database_path)
        self.assertTrue(delete_habit(self.alice["id"], habit["id"], self.database_path))
        self.assertEqual(get_completion_history(self.alice["id"], habit["id"], self.database_path), [])

    def test_phase_one_login_still_works(self):
        self.assertEqual(login_user("ALICE@example.com", "alice-password", self.database_path)["id"],
                         self.alice["id"])

    def test_completion_table_has_foreign_key_unique_constraint_and_indexes(self):
        with database_connection(self.database_path) as connection:
            fk_rows = connection.execute("PRAGMA foreign_key_list(habit_completions)").fetchall()
            fk_target_cols = {(row["table"], row["from"], row["to"]) for row in fk_rows}
            self.assertIn(("habits", "habit_id", "id"), fk_target_cols)
            self.assertIn(("habits", "user_id", "user_id"), fk_target_cols)
            indexes = {row["name"] for row in connection.execute("PRAGMA index_list(habit_completions)")}
            self.assertIn("idx_completions_user_date", indexes)
            self.assertIn("idx_completions_habit_date_unique", indexes)


class StreakCalculationTests(unittest.TestCase):
    def test_current_and_longest_streak_with_missed_day(self):
        today = date(2026, 4, 10)
        dates = ["2026-04-06", "2026-04-07", "2026-04-09"]
        result = calculate_streaks(dates, today=today)
        self.assertEqual(result, {"current": 1, "longest": 2})

    def test_incomplete_today_does_not_break_yesterday_streak(self):
        today = date(2026, 4, 10)
        dates = ["2026-04-07", "2026-04-08", "2026-04-09"]
        self.assertEqual(calculate_streaks(dates, today=today), {"current": 3, "longest": 3})

    def test_completed_today_extends_current_streak(self):
        today = date(2026, 4, 10)
        dates = ["2026-04-08", "2026-04-09", "2026-04-10"]
        self.assertEqual(calculate_streaks(dates, today=today), {"current": 3, "longest": 3})

    def test_selected_historical_day_and_empty_streak(self):
        today = date(2026, 4, 10)
        self.assertEqual(calculate_streaks([], as_of_date=date(2026, 4, 5), today=today),
                         {"current": 0, "longest": 0})
        self.assertEqual(calculate_streaks(["2026-04-03", "2026-04-04"],
                                           as_of_date=date(2026, 4, 4), today=today),
                         {"current": 2, "longest": 2})


if __name__ == "__main__":
    unittest.main()
