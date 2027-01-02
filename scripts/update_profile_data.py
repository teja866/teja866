#!/usr/bin/env python3
"""Refresh profile cards from GitHub's live public profile and contribution data."""

from __future__ import annotations

import base64
import hashlib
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
    contributionsCollection {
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
YEARLY_CONTRIBUTIONS_QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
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
BOOK_STYLES = {
    "C": ("#555555", "C"),
    "C#": ("#68217a", "C#"),
    "C++": ("#f34b7d", "C+"),
    "CSS": ("#663399", "CSS"),
    "Go": ("#00add8", "GO"),
    "HTML": ("#e34c26", "HT"),
    "Java": ("#b07219", "JV"),
    "JavaScript": ("#f1e05a", "JS"),
    "Jupyter Notebook": ("#da5b0b", "JN"),
    "PHP": ("#4f5d95", "PHP"),
    "Python": ("#3572a5", "PY"),
    "Ruby": ("#701516", "RB"),
    "Rust": ("#dea584", "RS"),
    "Shell": ("#89e051", "SH"),
    "TypeScript": ("#3178c6", "TS"),
    "No language data": ("#4b5967", "--"),
}
BOOK_PALETTE = ("#7561a8", "#338b81", "#c06c45", "#5777a8", "#9b793e")


def language_book_style(language: str, index: int) -> tuple[str, str]:
    style = BOOK_STYLES.get(language)
    if style:
        return style
    initials = "".join(part[0] for part in re.findall(r"[A-Za-z0-9]+", language))
    return BOOK_PALETTE[index % len(BOOK_PALETTE)], initials[:3].upper() or "??"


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


def aggregate_lifetime_contributions(collections: list[dict]) -> dict:
    total_commits = 0
    total_pull_requests = 0
    total_contributions = 0
    days_by_date: dict[str, dict] = {}
    for collection in collections:
        calendar = collection.get("contributionCalendar")
        if not isinstance(calendar, dict):
            raise RuntimeError("GitHub returned an invalid contribution calendar.")
        total_commits += int(collection["totalCommitContributions"])
        total_pull_requests += int(collection["totalPullRequestContributions"])
        total_contributions += int(calendar["totalContributions"])
        for week in calendar["weeks"]:
            for day in week["contributionDays"]:
                days_by_date[day["date"]] = day

    days = [days_by_date[key] for key in sorted(days_by_date)]
    return {
        "totalCommitContributions": total_commits,
        "totalPullRequestContributions": total_pull_requests,
        "contributionCalendar": {
            "totalContributions": total_contributions,
            "weeks": [{"contributionDays": days}],
        },
    }


def fetch_profile_data() -> tuple[dict, list[dict], dict, dict, list[str]]:
    profile = api_json(f"{API_URL}/users/{USERNAME}")
    repos = api_json(f"{API_URL}/users/{USERNAME}/repos?per_page=100&sort=updated")
    if not isinstance(profile, dict) or not isinstance(repos, list):
        raise RuntimeError("GitHub returned an unexpected profile or repository response.")

    now = datetime.now(TIMEZONE)
    graphql = api_json(
        f"{API_URL}/graphql",
        {
            "query": GRAPHQL_QUERY,
            "variables": {
                "login": USERNAME,
            },
        },
    )
    if not isinstance(graphql, dict) or graphql.get("errors"):
        errors = graphql.get("errors", []) if isinstance(graphql, dict) else []
        raise RuntimeError(f"GitHub contribution query failed: {errors}")
    user = graphql.get("data", {}).get("user")
    if not user:
        raise RuntimeError(f"GitHub returned no contribution data for {USERNAME}.")
    contributions = user["contributionsCollection"]

    created_at = profile.get("created_at")
    if not isinstance(created_at, str):
        raise RuntimeError(f"GitHub returned no account creation date for {USERNAME}.")
    try:
        created_year = datetime.fromisoformat(
            created_at.replace("Z", "+00:00")
        ).year
    except ValueError as error:
        raise RuntimeError(
            f"GitHub returned an invalid account creation date for {USERNAME}."
        ) from error

    yearly_collections = []
    for year in range(created_year, now.year + 1):
        year_start = datetime(year, 1, 1, tzinfo=TIMEZONE)
        year_end = min(
            datetime(year + 1, 1, 1, tzinfo=TIMEZONE) - timedelta(seconds=1),
            now,
        )
        yearly_graphql = api_json(
            f"{API_URL}/graphql",
            {
                "query": YEARLY_CONTRIBUTIONS_QUERY,
                "variables": {
                    "login": USERNAME,
                    "from": year_start.isoformat(),
                    "to": year_end.isoformat(),
                },
            },
        )
        if not isinstance(yearly_graphql, dict) or yearly_graphql.get("errors"):
            errors = (
                yearly_graphql.get("errors", [])
                if isinstance(yearly_graphql, dict)
                else []
            )
            raise RuntimeError(f"GitHub contribution query failed: {errors}")
        yearly_user = yearly_graphql.get("data", {}).get("user")
        collection = (
            yearly_user.get("contributionsCollection")
            if isinstance(yearly_user, dict)
            else None
        )
        if not isinstance(collection, dict):
            raise RuntimeError(
                f"GitHub returned no contribution data for {USERNAME} in {year}."
            )
        yearly_collections.append(collection)
    all_time = aggregate_lifetime_contributions(yearly_collections)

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
    return profile, repos, contributions, all_time, messages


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


def replace_attribute(svg: str, element_id: str, attribute: str, value: str) -> str:
    tag_pattern = re.compile(
        rf'<(?P<tag>[A-Za-z][\w:-]*)\b(?=[^>]*\bid="{re.escape(element_id)}")[^>]*>'
    )
    match = tag_pattern.search(svg)
    if not match:
        raise ValueError(f"Could not find SVG element {element_id!r}")

    tag = match.group()
    attribute_pattern = re.compile(rf'\b{re.escape(attribute)}="[^"]*"')
    updated_tag, count = attribute_pattern.subn(
        f'{attribute}="{html.escape(value, quote=True)}"', tag, count=1
    )
    if count != 1:
        raise ValueError(
            f"Could not update SVG attribute {attribute!r} on {element_id!r}"
        )
    return svg[: match.start()] + updated_tag + svg[match.end() :]


def replace_svg_image_cache_key(markdown: str, filename: str, version: str) -> str:
    pattern = re.compile(
        rf'(?P<source><img\b[^>]*?\bsrc="\./{re.escape(filename)})'
        r'(?:\?v=[^"]*)?(?P<quote>")'
    )
    updated, count = pattern.subn(
        lambda match: f'{match.group("source")}?v={version}{match.group("quote")}',
        markdown,
        count=1,
    )
    if count != 1:
        raise ValueError(f"Could not update the {filename} image URL in README.md")
    return updated


def replace_activity_image_cache_key(markdown: str, version: str) -> str:
    pattern = re.compile(
        r'(?P<source><img\b[^>]*?\bsrc="'
        r'(?:\./|https://raw\.githubusercontent\.com/teja866/teja866/output/)'
        r'profile-activity\.svg)'
        r'(?:\?v=[^"]*)?(?P<quote>")'
    )
    updated, count = pattern.subn(
        lambda match: f'{match.group("source")}?v={version}{match.group("quote")}',
        markdown,
        count=1,
    )
    if count != 1:
        raise ValueError("Could not update the activity image URL in README.md")
    return updated


def avatar_data_uri(url: str) -> str:
    request = Request(
        url,
        headers={
            "Accept": "image/png,image/jpeg,image/gif,image/webp",
            "User-Agent": "teja866-profile-updater",
        },
    )
    try:
        with urlopen(request, timeout=30) as response:
            content_type = response.headers.get_content_type()
            image_data = response.read()
    except HTTPError as error:
        raise RuntimeError(f"GitHub avatar request failed: {error}") from error
    except URLError as error:
        raise RuntimeError(f"GitHub avatar request failed: {error}") from error

    if content_type not in {"image/png", "image/jpeg", "image/gif", "image/webp"}:
        raise RuntimeError(f"GitHub returned an unsupported avatar type: {content_type}")
    if not image_data:
        raise RuntimeError("GitHub returned an empty profile avatar.")
    encoded = base64.b64encode(image_data).decode("ascii")
    return f"data:{content_type};base64,{encoded}"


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


def streaks(weeks: list[dict], today: date) -> tuple[int, int]:
    days = [day for week in weeks for day in week["contributionDays"]]
    best = run = 0
    previous_date: date | None = None
    contributions_by_date: dict[date, int] = {}
    for day in days:
        day_date = date.fromisoformat(day["date"])
        count = int(day["contributionCount"])
        contributions_by_date[day_date] = count
        if count:
            run = run + 1 if previous_date == day_date - timedelta(days=1) else 1
            best = max(best, run)
        else:
            run = 0
        previous_date = day_date

    current = 0
    current_date = today
    if not contributions_by_date.get(current_date, 0):
        current_date -= timedelta(days=1)
    while contributions_by_date.get(current_date, 0):
        current += 1
        current_date -= timedelta(days=1)
    return current, best


def update_assets(
    profile: dict,
    repos: list[dict],
    contributions: dict,
    all_time: dict,
    messages: list[str],
) -> None:
    repo_by_name = {repo["name"]: repo for repo in repos}
    featured_repos = (
        ("SOAPROJECT", "project-soaproject.svg"),
        ("coding-solutions", "project-coding-solutions.svg"),
        ("codeforces", "project-codeforces.svg"),
        ("TRIOCINEMAS", "project-triocinemas.svg"),
    )
    for required_repo, _ in featured_repos:
        if required_repo not in repo_by_name:
            raise RuntimeError(f"Required public project repository {required_repo} is missing.")

    stars = sum(int(repo.get("stargazers_count", 0)) for repo in repos)
    followers = int(profile["followers"])
    public_repos = int(profile["public_repos"])
    calendar = contributions["contributionCalendar"]
    weeks = calendar["weeks"]
    today = datetime.now(TIMEZONE).date()
    lifetime_calendar = all_time["contributionCalendar"]
    current_streak, best_streak = streaks(lifetime_calendar["weeks"], today)

    about_path = ROOT / "profile-about.svg"
    about = about_path.read_text(encoding="utf-8")
    avatar_url = profile.get("avatar_url")
    if not isinstance(avatar_url, str) or not avatar_url.startswith(
        "https://avatars.githubusercontent.com/"
    ):
        raise RuntimeError("GitHub returned an invalid profile avatar URL.")
    avatar_data = avatar_data_uri(avatar_url)
    about = replace_attribute(about, "profile-avatar", "href", avatar_data)
    about = replace_text(
        about,
        "profile-metrics",
        f"{followers} followers  ·  {public_repos} repositories  ·  {stars} stars",
    )
    about_path.write_text(about, encoding="utf-8")
    about_version = hashlib.sha256(about.encode("utf-8")).hexdigest()[:12]
    readme_path = ROOT / "README.md"
    readme = readme_path.read_text(encoding="utf-8")
    readme = replace_svg_image_cache_key(
        readme, "profile-about.svg", about_version
    )

    stats_path = ROOT / "profile-stats.svg"
    stats = stats_path.read_text(encoding="utf-8")
    for element_id, value in (
        ("stat-commits", str(int(all_time["totalCommitContributions"]))),
        ("stat-pull-requests", str(int(all_time["totalPullRequestContributions"]))),
        ("stat-stars", str(stars)),
        ("stat-best-streak", str(best_streak)),
    ):
        stats = replace_text(stats, element_id, value)
    stats_path.write_text(stats, encoding="utf-8")
    stats_version = hashlib.sha256(stats.encode("utf-8")).hexdigest()[:12]
    readme = replace_svg_image_cache_key(
        readme, "profile-stats.svg", stats_version
    )

    activity_path = ROOT / "profile-activity.svg"
    activity = activity_path.read_text(encoding="utf-8")
    activity = replace_activity_grid(activity, weeks)
    activity_values = (
        ("activity-current-streak", f"{current_streak} day" + ("" if current_streak == 1 else "s")),
        ("activity-best-streak", f"{best_streak} day" + ("" if best_streak == 1 else "s")),
        (
            "activity-total",
            str(int(lifetime_calendar["totalContributions"])),
        ),
    )
    for element_id, value in activity_values:
        activity = replace_text(activity, element_id, value)
    activity_path.write_text(activity, encoding="utf-8")
    activity_version = hashlib.sha256(activity.encode("utf-8")).hexdigest()[:12]
    readme = replace_activity_image_cache_key(readme, activity_version)

    activity_stats_path = ROOT / "profile-activity-stats.svg"
    if activity_stats_path.exists():
        activity_stats = activity_stats_path.read_text(encoding="utf-8")
        for element_id, value in activity_values:
            activity_stats = replace_text(activity_stats, element_id, value)
        activity_stats_path.write_text(activity_stats, encoding="utf-8")

    for repo_name, card_name in featured_repos:
        project_repo = repo_by_name[repo_name]
        language = project_repo.get("language") or "Code"
        badge = LANGUAGE_BADGES.get(language, language[:2].upper())
        project_path = ROOT / card_name
        project = project_path.read_text(encoding="utf-8")
        project = replace_text(project, "project-stars", f'* {int(project_repo["stargazers_count"])}')
        project = replace_text(project, "project-language-badge", badge)
        project = replace_text(project, "project-language", language)
        project_path.write_text(project, encoding="utf-8")
        project_version = hashlib.sha256(project.encode("utf-8")).hexdigest()[:12]
        readme = replace_svg_image_cache_key(readme, card_name, project_version)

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
        cover, label = language_book_style(language, index - 1)
        room = replace_attribute(room, f"book-cover-{index}", "fill", cover)
        room = replace_text(room, f"book-label-{index}", label)
    for index, message in enumerate(messages, 1):
        room = replace_text(room, f"monitor-commit-{index}", message)
        room = replace_text(room, f"monitor-commit-{index}-loop", message)
    room_path.write_text(room, encoding="utf-8")

    readme_path.write_text(readme, encoding="utf-8")


def main() -> None:
    profile, repos, contributions, all_time, messages = fetch_profile_data()
    update_assets(profile, repos, contributions, all_time, messages)
    print(
        "Updated profile data: "
        f"{all_time['totalCommitContributions']} lifetime commits, "
        f"{all_time['totalPullRequestContributions']} lifetime pull requests, "
        f"{all_time['contributionCalendar']['totalContributions']} contributions."
    )


if __name__ == "__main__":
    main()
