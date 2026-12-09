#!/usr/bin/env python3
"""Refresh profile cards from GitHub's live public profile and contribution data."""

from __future__ import annotations

import html
import json
import os
import re
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
USERNAME = "teja866"
TIMEZONE = ZoneInfo("Asia/Kolkata")
API_URL = "https://api.github.com"
GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    pinnedItems(first: 6, types: REPOSITORY) {
      nodes {
        ... on Repository {
          name
          url
          description
          stargazerCount
          isPrivate
          primaryLanguage {
            name
          }
        }
      }
    }
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
          }
        }
      }
    }
  }
}
"""
COLORS = ("#1b222c", "#0e4429", "#006d32", "#26a641", "#39d353")
LANGUAGE_BADGES = {
    "JavaScript": "JS",
    "TypeScript": "TS",
    "Python": "PY",
    "Java": "JV",
}


def api_json(url: str, payload: dict | None = None) -> dict | list:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        raise RuntimeError("Set GITHUB_TOKEN to read current GitHub profile data.")
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = Request(
        url,
        data=body,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "teja866-profile-updater",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method="POST" if body is not None else "GET",
    )
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as error:
        if error.code == 409:
            details = json.loads(error.read().decode("utf-8"))
            if details.get("message") == "Git Repository is empty.":
                return []
        raise RuntimeError(f"GitHub API request failed for {url}: {error}") from error
    except URLError as error:
        raise RuntimeError(f"GitHub API request failed for {url}: {error}") from error


def fetch_profile_data() -> tuple[dict, list[dict], dict, list[str], list[dict]]:
    profile = api_json(f"{API_URL}/users/{USERNAME}")
    repos = api_json(f"{API_URL}/users/{USERNAME}/repos?per_page=100&sort=updated")
    if not isinstance(profile, dict) or not isinstance(repos, list):
        raise RuntimeError("GitHub returned an unexpected profile or repository response.")

    graphql = api_json(
        f"{API_URL}/graphql",
        {"query": GRAPHQL_QUERY, "variables": {"login": USERNAME}},
    )
    if not isinstance(graphql, dict) or graphql.get("errors"):
        errors = graphql.get("errors", []) if isinstance(graphql, dict) else []
        raise RuntimeError(f"GitHub contribution query failed: {errors}")
    user = graphql.get("data", {}).get("user")
    if not user:
        raise RuntimeError(f"GitHub returned no contribution data for {USERNAME}.")
    contributions = user["contributionsCollection"]
    pinned_repos = [
        repo
        for repo in user["pinnedItems"]["nodes"]
        if repo and not repo["isPrivate"]
    ]

    recent_commits: list[tuple[str, str, str]] = []
    active_repos = sorted(
        (
            repo for repo in repos
            if repo.get("name") != USERNAME and repo.get("pushed_at")
        ),
        key=lambda repo: repo["pushed_at"],
        reverse=True,
    )
    for repo in active_repos[:10]:
        commits = api_json(
            f"{API_URL}/repos/{USERNAME}/{repo['name']}/commits"
            f"?per_page=5&author={USERNAME}"
        )
        if not isinstance(commits, list):
            raise RuntimeError(f"GitHub returned invalid commits for {repo['name']}.")
        for commit in commits:
            message = commit.get("commit", {}).get("message", "").splitlines()[0].strip()
            committed_at = (
                commit.get("commit", {}).get("author", {}).get("date", "")
            )
            if message:
                recent_commits.append((committed_at, repo["name"], message))

    recent_commits.sort(reverse=True)
    messages = [
        f"{repo}: {message}"[:42]
        for _, repo, message in recent_commits[:4]
    ]
    while len(messages) < 4:
        messages.append("No recent commits")
    return profile, repos, contributions, messages, pinned_repos


def replace_text(svg: str, element_id: str, text: str) -> str:
    pattern = re.compile(
        rf'(?P<opening><(?P<tag>[A-Za-z][\w:-]*)\b'
        rf'(?=[^>]*\bid="{re.escape(element_id)}")[^>]*>)'
        rf'.*?(?P<closing></(?P=tag)>)',
        re.DOTALL,
    )
    updated, count = pattern.subn(
        lambda match: (
            f"{match.group('opening')}{html.escape(text)}{match.group('closing')}"
        ),
        svg,
        count=1,
    )
    if count != 1:
        raise ValueError(f"Could not update SVG text element {element_id!r}")
    return updated


def replace_activity_grid(svg: str, weeks: list[dict]) -> str:
    cells = []
    for column, week in enumerate(weeks[-28:]):
        for row, day in enumerate(week["contributionDays"]):
            count = int(day["contributionCount"])
            level = 0 if count == 0 else 1 if count < 4 else 2 if count < 8 else 3 if count < 16 else 4
            x = 30 + column * 14
            y = 88 + row * 14
            title = html.escape(f'{day["date"]}: {count} contributions')
            cells.append(
                f'<rect x="{x}" y="{y}" width="11" height="11" rx="1" '
                f'fill="{COLORS[level]}"><title>{title}</title></rect>'
            )

    pattern = re.compile(r'  <rect x="30" y="88".*?(?=  <text x="510" y="99")', re.DOTALL)
    updated, count = pattern.subn("  " + "".join(cells) + "\n", svg, count=1)
    if count != 1:
        raise ValueError("Could not locate the contribution grid in profile-activity.svg")
    return updated


def update_pinned_projects(pinned_repos: list[dict]) -> None:
    start_marker = "<!-- pinned-projects:start -->"
    end_marker = "<!-- pinned-projects:end -->"
    rows = []

    for index in range(0, len(pinned_repos), 2):
        cells = []
        for repo in pinned_repos[index:index + 2]:
            name = html.escape(repo["name"])
            url = html.escape(repo["url"], quote=True)
            description = repo.get("description")
            language = (repo.get("primaryLanguage") or {}).get("name") or "Code"
            metadata = html.escape(
                f'{language} · ★ {int(repo["stargazerCount"])}'
            )
            card = (
                f'      <a href="{url}"><strong>{name}</strong></a>'
            )
            if description:
                card += f"<br>{html.escape(description)}"
            card += f"<br><sub>{metadata}</sub>"
            cells.append(
                f'    <td width="50%" valign="top">\n{card}\n    </td>'
            )
        rows.append("  <tr>\n" + "\n".join(cells) + "\n  </tr>")

    content = (
        "<table>\n" + "\n".join(rows) + "\n</table>"
        if rows
        else "No public repositories are currently pinned."
    )
    section = f"{start_marker}\n{content}\n{end_marker}"
    readme_path = ROOT / "README.md"
    readme = readme_path.read_text(encoding="utf-8")
    pattern = re.compile(
        re.escape(start_marker) + r".*?" + re.escape(end_marker),
        re.DOTALL,
    )
    updated, count = pattern.subn(lambda _: section, readme, count=1)
    if count != 1:
        raise ValueError("Could not locate the pinned-project markers in README.md")
    readme_path.write_text(updated, encoding="utf-8")


def streaks(weeks: list[dict], today: date) -> tuple[int, int]:
    days = [day for week in weeks for day in week["contributionDays"]]
    best = run = 0
    previous_date: date | None = None
    for day in days:
        day_date = date.fromisoformat(day["date"])
        if int(day["contributionCount"]):
            run = run + 1 if previous_date == day_date - timedelta(days=1) else 1
            best = max(best, run)
        else:
            run = 0
        previous_date = day_date

    current_days = days[:-1] if days and days[-1]["date"] == today.isoformat() and not int(days[-1]["contributionCount"]) else days
    current = 0
    for day in reversed(current_days):
        if not int(day["contributionCount"]):
            break
        current += 1
    return current, best


def update_assets(
    profile: dict,
    repos: list[dict],
    contributions: dict,
    messages: list[str],
    pinned_repos: list[dict],
) -> None:
    repo_by_name = {repo["name"]: repo for repo in repos}
    for required_repo in ("SOAPROJECT", USERNAME):
        if required_repo not in repo_by_name:
            raise RuntimeError(f"Required public project repository {required_repo} is missing.")

    stars = sum(int(repo.get("stargazers_count", 0)) for repo in repos)
    followers = int(profile["followers"])
    public_repos = int(profile["public_repos"])
    calendar = contributions["contributionCalendar"]
    weeks = calendar["weeks"]
    today = datetime.now(TIMEZONE).date()
    current_streak, best_streak = streaks(weeks, today)

    about_path = ROOT / "profile-about.svg"
    about = about_path.read_text(encoding="utf-8")
    about = replace_text(
        about,
        "profile-metrics",
        f"{followers} followers  ·  {public_repos} repositories  ·  {stars} stars",
    )
    about_path.write_text(about, encoding="utf-8")

    stats_path = ROOT / "profile-stats.svg"
    stats = stats_path.read_text(encoding="utf-8")
    for element_id, value in (
        ("stat-commits", str(int(contributions["totalCommitContributions"]))),
        ("stat-pull-requests", str(int(contributions["totalPullRequestContributions"]))),
        ("stat-stars", str(stars)),
        ("stat-best-streak", str(best_streak)),
    ):
        stats = replace_text(stats, element_id, value)
    stats_path.write_text(stats, encoding="utf-8")

    activity_path = ROOT / "profile-activity.svg"
    activity = activity_path.read_text(encoding="utf-8")
    activity = replace_activity_grid(activity, weeks)
    for element_id, value in (
        ("activity-current-streak", f"{current_streak} day" + ("" if current_streak == 1 else "s")),
        ("activity-best-streak", f"{best_streak} day" + ("" if best_streak == 1 else "s")),
        ("activity-total", str(int(calendar["totalContributions"]))),
    ):
        activity = replace_text(activity, element_id, value)
    activity_path.write_text(activity, encoding="utf-8")

    project_repo = repo_by_name["SOAPROJECT"]
    language = project_repo.get("language") or "Code"
    badge = LANGUAGE_BADGES.get(language, language[:2].upper())
    project_path = ROOT / "project-soaproject.svg"
    project = project_path.read_text(encoding="utf-8")
    project = replace_text(project, "project-stars", f'* {int(project_repo["stargazers_count"])}')
    project = replace_text(project, "project-language-badge", badge)
    project = replace_text(project, "project-language", language)
    project_path.write_text(project, encoding="utf-8")

    profile_repo = repo_by_name[USERNAME]
    profile_card_path = ROOT / "project-profile.svg"
    profile_card = profile_card_path.read_text(encoding="utf-8")
    profile_card = replace_text(profile_card, "project-stars", f'* {int(profile_repo["stargazers_count"])}')
    profile_card_path.write_text(profile_card, encoding="utf-8")

    room_path = ROOT / "pixel-studio.svg"
    room = room_path.read_text(encoding="utf-8")
    language_counts = Counter(
        repo["language"] for repo in repos if repo.get("language")
    )
    languages = sorted(
        language_counts,
        key=lambda language: (-language_counts[language], language.casefold()),
    )[:5]
    languages.extend(["No language data"] * (5 - len(languages)))
    for index, language in enumerate(languages, 1):
        room = replace_text(room, f"book-language-{index}", language)
    for index, message in enumerate(messages, 1):
        room = replace_text(room, f"monitor-commit-{index}", message)
        room = replace_text(room, f"monitor-commit-{index}-loop", message)
    room_path.write_text(room, encoding="utf-8")
    update_pinned_projects(pinned_repos)


def main() -> None:
    profile, repos, contributions, messages, pinned_repos = fetch_profile_data()
    update_assets(profile, repos, contributions, messages, pinned_repos)
    print(
        "Updated profile data: "
        f"{contributions['totalCommitContributions']} commits, "
        f"{contributions['totalPullRequestContributions']} pull requests, "
        f"{contributions['contributionCalendar']['totalContributions']} contributions, "
        f"{len(pinned_repos)} pinned projects."
    )


if __name__ == "__main__":
    main()
