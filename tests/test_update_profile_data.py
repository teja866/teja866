import unittest
from datetime import date, timedelta
from pathlib import Path
from shutil import copy
from tempfile import TemporaryDirectory
from unittest.mock import patch

import scripts.update_profile_data as profile_data
from scripts.update_profile_data import (
    aggregate_lifetime_contributions,
    language_book_style,
    replace_activity_image_cache_key,
    replace_svg_image_cache_key,
    streaks,
    update_assets,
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


class LifetimeContributionTests(unittest.TestCase):
    def test_aggregation_sums_yearly_totals_and_keeps_cross_year_streak(self) -> None:
        collections = [
            {
                "totalCommitContributions": 12,
                "totalPullRequestContributions": 2,
                "contributionCalendar": {
                    "totalContributions": 1,
                    "weeks": [
                        {
                            "contributionDays": [
                                {"date": "2025-12-31", "contributionCount": 1}
                            ]
                        }
                    ],
                },
            },
            {
                "totalCommitContributions": 34,
                "totalPullRequestContributions": 5,
                "contributionCalendar": {
                    "totalContributions": 2,
                    "weeks": [
                        {
                            "contributionDays": [
                                {"date": "2025-12-31", "contributionCount": 1},
                                {"date": "2026-01-01", "contributionCount": 1},
                                {"date": "2026-01-02", "contributionCount": 1},
                            ]
                        }
                    ],
                },
            },
        ]

        lifetime = aggregate_lifetime_contributions(collections)

        self.assertEqual(lifetime["totalCommitContributions"], 46)
        self.assertEqual(lifetime["totalPullRequestContributions"], 7)
        self.assertEqual(lifetime["contributionCalendar"]["totalContributions"], 3)
        self.assertEqual(
            streaks(lifetime["contributionCalendar"]["weeks"], date(2026, 1, 2)),
            (3, 3),
        )

    def test_stats_card_uses_lifetime_totals(self) -> None:
        assets = (
            "README.md",
            "pixel-studio.svg",
            "profile-about.svg",
            "profile-stats.svg",
            "profile-activity.svg",
            "project-soaproject.svg",
            "project-coding-solutions.svg",
            "project-codeforces.svg",
            "project-triocinemas.svg",
        )
        repos = [
            {
                "name": name,
                "stargazers_count": 1,
                "language": "Python",
                "pushed_at": "2027-01-01T00:00:00Z",
            }
            for name in ("SOAPROJECT", "coding-solutions", "codeforces", "TRIOCINEMAS")
        ]
        today = date.today()
        all_time = {
            "totalCommitContributions": 1234,
            "totalPullRequestContributions": 56,
            "contributionCalendar": {
                "totalContributions": 1500,
                "weeks": [
                    {
                        "contributionDays": contribution_days(
                            today - timedelta(days=2), [1, 1, 1]
                        )
                    }
                ],
            },
        }
        contributions = {
            "contributionCalendar": {
                "weeks": [
                    {
                        "contributionDays": contribution_days(today, [0])
                    }
                ]
            }
        }

        with TemporaryDirectory() as directory:
            root = Path(directory)
            for asset in assets:
                copy(profile_data.ROOT / asset, root / asset)
            with (
                patch.object(profile_data, "ROOT", root),
                patch.object(
                    profile_data,
                    "avatar_data_uri",
                    return_value="data:image/png;base64,AA==",
                ),
            ):
                update_assets(
                    {
                        "followers": 1,
                        "public_repos": 4,
                        "avatar_url": "https://avatars.githubusercontent.com/test",
                    },
                    repos,
                    contributions,
                    all_time,
                    ["one", "two", "three", "four"],
                )

            stats = (root / "profile-stats.svg").read_text(encoding="utf-8")
            self.assertRegex(stats, r'id="stat-commits"[^>]*>1234</text>')
            self.assertRegex(stats, r'id="stat-pull-requests"[^>]*>56</text>')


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
