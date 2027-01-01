import unittest
from datetime import date, timedelta

from scripts.update_profile_data import streaks


def contribution_days(start: date, counts: list[int]) -> list[dict]:
    return [
        {
            "date": (start + timedelta(days=offset)).isoformat(),
            "contributionCount": count,
        }
        for offset, count in enumerate(counts)
    ]


class StreakTests(unittest.TestCase):
    def test_current_streak_ends_yesterday_when_today_has_no_contributions(self) -> None:
        today = date(2027, 1, 10)
        days = contribution_days(today - timedelta(days=3), [0, 1, 1])

        self.assertEqual(streaks([{"contributionDays": days}], today), (2, 2))

    def test_current_streak_is_zero_when_last_contribution_is_older_than_yesterday(self) -> None:
        today = date(2027, 1, 10)
        days = contribution_days(today - timedelta(days=3), [1, 0])

        self.assertEqual(streaks([{"contributionDays": days}], today), (0, 1))

    def test_current_streak_includes_today_and_best_resets_after_a_gap(self) -> None:
        today = date(2027, 1, 10)
        days = contribution_days(today - timedelta(days=4), [1, 1, 0, 1, 1])

        self.assertEqual(streaks([{"contributionDays": days}], today), (2, 2))


if __name__ == "__main__":
    unittest.main()
