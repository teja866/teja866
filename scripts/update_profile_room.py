#!/usr/bin/env python3
"""Refresh the profile room's window and clock for Gnana Teja's local time."""

from __future__ import annotations

import html
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SVG_PATH = ROOT / "pixel-studio.svg"
TIMEZONE = ZoneInfo("Asia/Kolkata")


def set_attribute(svg: str, element_id: str, attribute: str, value: str) -> str:
    tag_pattern = re.compile(
        rf'<(?P<tag>[A-Za-z][\w:-]*)\b(?=[^>]*\bid="{re.escape(element_id)}")[^>]*>'
    )
    match = tag_pattern.search(svg)
    if not match:
        raise ValueError(f"Could not find SVG element {element_id!r}")

    tag = match.group()
    attribute_pattern = re.compile(rf'\b{re.escape(attribute)}="[^"]*"')
    if attribute_pattern.search(tag):
        updated_tag = attribute_pattern.sub(f'{attribute}="{value}"', tag, count=1)
    elif tag.endswith("/>"):
        updated_tag = tag[:-2] + f' {attribute}="{value}"/>'
    else:
        updated_tag = tag[:-1] + f' {attribute}="{value}">'
    return svg[: match.start()] + updated_tag + svg[match.end() :]


def scene_for(local_time: datetime) -> tuple[str, str, bool]:
    hour = local_time.hour
    if 5 <= hour < 7:
        return "#df946a", "dawn", False
    if 7 <= hour < 17:
        return "#80c7f5", "day", False
    if 17 <= hour < 19:
        return "#dc8b67", "dusk", False
    return "#17243d", "night", True


def render_room(svg: str, now: datetime) -> str:
    local_time = now.astimezone(TIMEZONE)
    sky_color, scene, is_night = scene_for(local_time)
    for pane in range(1, 5):
        svg = set_attribute(svg, f"window-pane-{pane}", "fill", sky_color)

    svg = set_attribute(svg, "window-sun", "display", "none" if is_night else "inline")
    svg = set_attribute(svg, "window-moon", "display", "inline" if is_night else "none")
    svg = set_attribute(svg, "window-stars", "display", "inline" if is_night else "none")

    minute_angle = local_time.minute * 6 + local_time.second / 10
    elapsed_hour_seconds = (
        (local_time.hour % 12) * 3600
        + local_time.minute * 60
        + local_time.second
    )
    hour_angle = elapsed_hour_seconds / 120
    minute_text = f"{minute_angle:.1f}"
    hour_text = f"{hour_angle:.1f}"
    svg = set_attribute(
        svg, "clock-hour-hand", "transform", f"rotate({hour_text} 830 126)"
    )
    svg = set_attribute(
        svg, "clock-minute-hand", "transform", f"rotate({minute_text} 830 126)"
    )
    svg = set_attribute(
        svg,
        "clock-hour-sweep",
        "from",
        f"{hour_text} 830 126",
    )
    svg = set_attribute(
        svg,
        "clock-hour-sweep",
        "to",
        f"{hour_angle + 360:.1f} 830 126",
    )
    svg = set_attribute(
        svg,
        "clock-minute-sweep",
        "from",
        f"{minute_text} 830 126",
    )
    svg = set_attribute(
        svg,
        "clock-minute-sweep",
        "to",
        f"{minute_angle + 360:.1f} 830 126",
    )

    clock_text = local_time.strftime("%I:%M %p").lstrip("0")
    description = (
        "A pixel-art coding room at "
        f"{clock_text} {TIMEZONE.key}, with a {scene} sky outside the window."
    )
    svg = re.sub(
        r'<desc id="description">.*?</desc>',
        f'<desc id="description">{html.escape(description)}</desc>',
        svg,
        count=1,
        flags=re.DOTALL,
    )
    return svg


def main() -> None:
    source = SVG_PATH.read_text(encoding="utf-8")
    updated = render_room(source, datetime.now(TIMEZONE))
    if updated != source:
        SVG_PATH.write_text(updated, encoding="utf-8")
        print(f"Updated room scene for {datetime.now(TIMEZONE):%Y-%m-%d %H:%M %Z}")
    else:
        print("Room scene is already current.")


if __name__ == "__main__":
    main()
