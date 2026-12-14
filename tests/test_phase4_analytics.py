"""Phase 4 analytics calculations, filters, history, and isolation tests."""

import tempfile
import unittest
from datetime import date
from pathlib import Path

from bloomhabit.analytics import (
    compare_analytics_periods,
    load_analytics_dataset,
    summarize_analytics,
)
from bloomhabit.auth import register_user
from bloomhabit.database import initialize_database
from bloomhabit.habits import create_habit, set_habit_active
from bloomhabit.tracking import mark_habit_complete


def sample_dataset():
    return {
        "user_id": 41,
        "habits": [
            {"id": 1, "user_id": 41, "name": "Walk", "category": "Health", "frequency": "Daily",
             "is_active": 1, "created_at": "2026-05-01T10:00:00Z"},
            {"id": 2, "user_id": 41, "name": "Read", "category": "Learning", "frequency": "Daily",
             "is_active": 0, "created_at": "2026-05-03T10:00:00Z"},
            {"id": 3, "user_id": 41, "name": "Stretch", "category": "Health", "frequency": "Daily",
             "is_active": 1, "created_at": "2026-05-10T10:00:00Z"},
        ],
        "completions": [
            {"habit_id": 1, "completed_date": "2026-05-09"},
            {"habit_id": 1, "completed_date": "2026-05-10"},
            {"habit_id": 1, "completed_date": "2026-05-11"},
            {"habit_id": 2, "completed_date": "2026-05-09"},
            {"habit_id": 2, "completed_date": "2026-05-12"},
            {"habit_id": 3, "completed_date": "2026-05-15"},
            # Simulate a legacy duplicate row to verify calculations remain unique.
            {"habit_id": 1, "completed_date": "2026-05-09"},
        ],
    }


class AnalyticsCalculationTests(unittest.TestCase):
    def setUp(self):
        self.today = date(2026, 5, 15)

    def test_weekly_and_monthly_period_calculations(self):
        dataset = sample_dataset()
        weekly = summarize_analytics(dataset, date(2026, 5, 9), self.today, today=self.today)
        monthly = summarize_analytics(dataset, date(2026, 5, 1), self.today, today=self.today)
        self.assertEqual(weekly["total_habits_created"], 3)
        self.assertEqual(weekly["total_completions"], 6)
        self.assertEqual(weekly["total_opportunities"], 20)
        self.assertEqual(weekly["completion_rate"], 30)
        self.assertEqual(weekly["daily"][0]["completion_rate"], 100)
        self.assertEqual(monthly["total_opportunities"], 34)
        self.assertEqual(monthly["completion_rate"], 18)
        self.assertEqual(monthly["daily"][-1]["completed"], 1)

    def test_best_least_and_streak_performance_include_archived_habits(self):
        report = summarize_analytics(sample_dataset(), date(2026, 5, 1), self.today, today=self.today)
        self.assertEqual(report["best_performing_habit"]["name"], "Walk")
        self.assertEqual(report["least_consistent_habit"]["name"], "Read")
        archived = next(row for row in report["habit_performance"] if row["name"] == "Read")
        self.assertEqual(archived["is_active"], 0)
        self.assertEqual(archived["completed_days"], 2)
        self.assertEqual(next(row for row in report["habit_performance"] if row["name"] == "Walk")
                         ["longest_streak"], 3)

    def test_habit_and_category_filters(self):
        dataset = sample_dataset()
        health = summarize_analytics(dataset, date(2026, 5, 9), self.today,
                                     category="Health", today=self.today)
        walk = summarize_analytics(dataset, date(2026, 5, 9), self.today,
                                   habit_id=1, today=self.today)
        learning = summarize_analytics(dataset, date(2026, 5, 9), self.today,
                                       category="Learning", today=self.today)
        self.assertEqual(health["total_habits_created"], 2)
        self.assertEqual(health["total_completions"], 4)
        self.assertEqual(walk["total_habits_created"], 1)
        self.assertEqual(walk["total_completions"], 3)
        self.assertEqual(learning["total_completions"], 2)
        self.assertEqual(learning["habit_performance"][0]["name"], "Read")

    def test_custom_date_range_and_period_comparison(self):
        dataset = sample_dataset()
        current = summarize_analytics(dataset, date(2026, 5, 9), self.today, today=self.today)
        previous = summarize_analytics(dataset, date(2026, 5, 2), date(2026, 5, 8), today=self.today)
        comparison = compare_analytics_periods(current, previous)
        self.assertEqual(current["start_date"], "2026-05-09")
        self.assertEqual(current["end_date"], "2026-05-15")
        self.assertEqual(comparison["completion_rate_change"], 30)
        self.assertEqual(comparison["completion_change"], 6)

    def test_empty_data_and_invalid_date_ranges(self):
        empty = summarize_analytics({"habits": [], "completions": []},
                                    self.today, self.today, today=self.today)
        self.assertEqual(empty["completion_rate"], 0)
        self.assertEqual(empty["total_habits_created"], 0)
        self.assertEqual(empty["habit_performance"], [])
        self.assertIsNone(empty["best_performing_habit"])
        self.assertEqual(empty["daily"][0]["pending"], 0)
        with self.assertRaises(ValueError):
            summarize_analytics(sample_dataset(), self.today, date(2026, 5, 1), today=self.today)


class AnalyticsDataSecurityTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "analytics.sqlite"
        initialize_database(self.database_path)
        self.alice = register_user("alice@example.com", "alice-password", "Alice", self.database_path)
        self.bob = register_user("bob@example.com", "bob-password", "Bob", self.database_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_user_scoped_dataset_and_archived_history(self):
        alice_active = create_habit(self.alice["id"], "Alice active", category="Health",
                                    database_path=self.database_path)
        alice_archived = create_habit(self.alice["id"], "Alice archived", category="Personal",
                                      database_path=self.database_path)
        bob_habit = create_habit(self.bob["id"], "Bob private", database_path=self.database_path)
        selected = date.today()
        mark_habit_complete(self.alice["id"], alice_active["id"], selected, self.database_path)
        mark_habit_complete(self.alice["id"], alice_archived["id"], selected, self.database_path)
        mark_habit_complete(self.bob["id"], bob_habit["id"], selected, self.database_path)
        set_habit_active(self.alice["id"], alice_archived["id"], False, self.database_path)

        alice_data = load_analytics_dataset(self.alice["id"], self.database_path)
        bob_data = load_analytics_dataset(self.bob["id"], self.database_path)
        self.assertEqual({habit["name"] for habit in alice_data["habits"]},
                         {"Alice active", "Alice archived"})
        self.assertEqual({habit["name"] for habit in bob_data["habits"]}, {"Bob private"})
        self.assertEqual(len(alice_data["completions"]), 2)
        self.assertEqual(len(bob_data["completions"]), 1)
        report = summarize_analytics(alice_data, selected, selected, today=selected)
        self.assertEqual(report["total_completions"], 2)
        archived_performance = next(row for row in report["habit_performance"]
                                    if row["habit_id"] == alice_archived["id"])
        self.assertEqual(archived_performance["is_active"], 0)
        self.assertEqual(archived_performance["completed_days"], 1)


if __name__ == "__main__":
    unittest.main()
