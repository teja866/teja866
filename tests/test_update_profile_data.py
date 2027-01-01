import unittest
from datetime import date, timedelta

from scripts.update_profile_data import (
    language_book_style,
    replace_activity_image_cache_key,
    replace_svg_image_cache_key,
    streaks,
)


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


class ActivityImageCacheTests(unittest.TestCase):
    def test_cache_key_tracks_a_dynamic_profile_stats_svg(self) -> None:
        markdown = '<img src="./profile-stats.svg" alt="Stats" width="100%">'

        self.assertEqual(
            replace_svg_image_cache_key(markdown, "profile-stats.svg", "new"),
            '<img src="./profile-stats.svg?v=new" alt="Stats" width="100%">',
        )

    def test_cache_key_updates_existing_about_and_project_versions(self) -> None:
        markdown = (
            '<img src="./profile-about.svg?v=old" alt="About">'
            '<img src="./project-soaproject.svg" alt="Project">'
        )
        about = replace_svg_image_cache_key(markdown, "profile-about.svg", "about2")

        self.assertIn('src="./profile-about.svg?v=about2"', about)
        self.assertIn(
            'src="./project-soaproject.svg?v=project2"',
            replace_svg_image_cache_key(
                about, "project-soaproject.svg", "project2"
            ),
        )

    def test_cache_key_tracks_the_refreshed_activity_svg(self) -> None:
        markdown = (
            '<img src="./profile-activity.svg?v=old" alt="Activity" width="100%">'
        )

        self.assertEqual(
            replace_activity_image_cache_key(markdown, "new"),
            '<img src="./profile-activity.svg?v=new" alt="Activity" width="100%">',
        )

    def test_cache_key_supports_the_published_snake_card(self) -> None:
        markdown = (
            '<img src="https://raw.githubusercontent.com/teja866/teja866/'
            'output/profile-activity.svg?v=old" alt="Activity">'
        )

        self.assertEqual(
            replace_activity_image_cache_key(markdown, "new"),
            '<img src="https://raw.githubusercontent.com/teja866/teja866/'
            'output/profile-activity.svg?v=new" alt="Activity">',
        )


class BookStyleTests(unittest.TestCase):
    def test_common_languages_have_distinct_book_spine_styles(self) -> None:
        self.assertEqual(language_book_style("Python", 0), ("#3572a5", "PY"))
        self.assertEqual(language_book_style("JavaScript", 1), ("#f1e05a", "JS"))


if __name__ == "__main__":
    unittest.main()
