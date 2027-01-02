#!/usr/bin/env python3
"""Refresh the profile room's window and clock for Gnana Teja's local time."""

from __future__ import annotations

import hashlib
import html
import json
import re
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
SVG_PATH = ROOT / "pixel-studio.svg"
README_PATH = ROOT / "README.md"
TIMEZONE = ZoneInfo("Asia/Kolkata")
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
WEATHER_PARAMS = {
    "latitude": "16.3067",
    "longitude": "80.4365",
    "current": (
        "temperature_2m,apparent_temperature,weather_code,wind_speed_10m"
    ),
    "daily": "sunrise,sunset",
    "forecast_days": "2",
    "timezone": TIMEZONE.key,
    "temperature_unit": "celsius",
    "wind_speed_unit": "kmh",
}
PRECIPITATION_CODES = {
    51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99
}
SNOW_CODES = {71, 73, 75, 77, 85, 86}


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


def fetch_weather() -> dict:
    request = Request(
        f"{WEATHER_URL}?{urlencode(WEATHER_PARAMS)}",
        headers={"Accept": "application/json", "User-Agent": "teja866-profile-room"},
    )
    try:
        with urlopen(request, timeout=20) as response:
            payload = json.load(response)
    except HTTPError as error:
        raise RuntimeError(f"Current weather request failed: {error}") from error
    except URLError as error:
        raise RuntimeError(f"Current weather request failed: {error}") from error
    except json.JSONDecodeError as error:
        raise RuntimeError("Weather service returned invalid JSON.") from error

    current = payload.get("current") if isinstance(payload, dict) else None
    required = (
        "temperature_2m",
        "apparent_temperature",
        "weather_code",
        "wind_speed_10m",
    )
    if not isinstance(current, dict) or any(key not in current for key in required):
        raise RuntimeError("Weather service returned incomplete current conditions.")
    daily = payload.get("daily") if isinstance(payload, dict) else None
    if not isinstance(daily, dict):
        raise RuntimeError("Weather service returned no sunrise or sunset data.")
    dates = daily.get("time")
    sunrises = daily.get("sunrise")
    sunsets = daily.get("sunset")
    if not all(isinstance(values, list) for values in (dates, sunrises, sunsets)):
        raise RuntimeError("Weather service returned invalid sunrise or sunset data.")
    today = datetime.now(TIMEZONE).date().isoformat()
    try:
        index = dates.index(today)
        sunrise = sunrises[index]
        sunset = sunsets[index]
    except (ValueError, IndexError) as error:
        raise RuntimeError("Weather service returned no solar times for today.") from error
    if not isinstance(sunrise, str) or not isinstance(sunset, str):
        raise RuntimeError("Weather service returned invalid sunrise or sunset times.")
    return {**current, "sunrise": sunrise, "sunset": sunset}


def weather_layers(weather: dict) -> set[str]:
    code = int(weather["weather_code"])
    layers: set[str] = set()
    if code in {1, 2, 3} or code in {45, 48} or code in PRECIPITATION_CODES | SNOW_CODES:
        layers.add("clouds")
    if code in {45, 48}:
        layers.add("fog")
    if code in PRECIPITATION_CODES:
        layers.add("rain")
    if code in SNOW_CODES:
        layers.add("snow")
    if code in {95, 96, 99}:
        layers.add("storm")
    if float(weather["wind_speed_10m"]) >= 30:
        layers.add("wind")
    if float(weather["apparent_temperature"]) >= 36:
        layers.add("heat")
    return layers


def weather_label(code: int) -> str:
    if code == 0:
        return "clear"
    if code == 1:
        return "mainly clear"
    if code == 2:
        return "partly cloudy"
    if code == 3:
        return "overcast"
    if code in {45, 48}:
        return "fog"
    if code in {51, 53, 55, 56, 57}:
        return "drizzle"
    if code in {61, 63, 65, 66, 67, 80, 81, 82}:
        return "rain"
    if code in SNOW_CODES:
        return "snow"
    if code in {95, 96, 99}:
        return "thunderstorm"
    return "changing conditions"


def sky_color(layers: set[str], is_day: bool) -> str:
    if "storm" in layers:
        return "#35404f"
    if "snow" in layers:
        return "#91a9b4"
    if "rain" in layers:
        return "#526c82"
    if "fog" in layers:
        return "#87999f"
    if "clouds" in layers:
        return "#71889a" if is_day else "#26334a"
    if "heat" in layers:
        return "#e3a16b" if is_day else "#3b3540"
    return "#80c7f5" if is_day else "#17243d"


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


def replace_room_image_cache_key(markdown: str, version: str) -> str:
    pattern = re.compile(
        r'(?P<source><img\b[^>]*?\bsrc="\./pixel-studio\.svg)'
        r'(?:\?v=[^"]*)?(?P<quote>")'
    )
    updated, count = pattern.subn(
        lambda match: f'{match.group("source")}?v={version}{match.group("quote")}',
        markdown,
        count=1,
    )
    if count != 1:
        raise ValueError("Could not update the Pixel Studio image URL in README.md")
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


def minute_steps(start_angle: float, minutes_per_cycle: int) -> tuple[str, str]:
    degrees_per_minute = 360 / minutes_per_cycle
    values = ";".join(
        f"{start_angle + step * degrees_per_minute:.2f} 830 126"
        for step in range(minutes_per_cycle + 1)
    )
    key_times = ";".join(
        f"{step / minutes_per_cycle:.9f}"
        for step in range(minutes_per_cycle + 1)
    )
    return values, key_times


def render_room(svg: str, now: datetime, weather: dict) -> str:
    local_time = now.astimezone(TIMEZONE)
    sunrise = datetime.fromisoformat(weather["sunrise"])
    sunset = datetime.fromisoformat(weather["sunset"])
    if sunrise.tzinfo is None:
        sunrise = sunrise.replace(tzinfo=TIMEZONE)
    if sunset.tzinfo is None:
        sunset = sunset.replace(tzinfo=TIMEZONE)
    is_day = sunrise <= local_time < sunset
    layers = weather_layers(weather)
    color = sky_color(layers, is_day)
    for pane in range(1, 5):
        svg = set_attribute(svg, f"window-pane-{pane}", "fill", color)

    svg = set_attribute(svg, "window-sun", "display", "inline" if is_day else "none")
    svg = set_attribute(svg, "window-moon", "display", "none" if is_day else "inline")
    svg = set_attribute(svg, "window-stars", "display", "none" if is_day else "inline")
    for layer in ("clouds", "rain", "fog", "snow", "wind", "heat", "storm"):
        svg = set_attribute(
            svg,
            f"window-weather-{layer}",
            "display",
            "inline" if layer in layers else "none",
        )

    minute_angle = local_time.minute * 6 + local_time.second / 10
    elapsed_hour_seconds = (
        (local_time.hour % 12) * 3600
        + local_time.minute * 60
        + local_time.second
    )
    hour_angle = elapsed_hour_seconds / 120
    minute_text = f"{minute_angle:.2f}"
    hour_text = f"{hour_angle:.2f}"
    minute_values, minute_key_times = minute_steps(minute_angle, 60)
    hour_values, hour_key_times = minute_steps(hour_angle, 720)
    svg = set_attribute(
        svg, "clock-hour-hand", "transform", f"rotate({hour_text} 830 126)"
    )
    svg = set_attribute(
        svg, "clock-minute-hand", "transform", f"rotate({minute_text} 830 126)"
    )
    svg = set_attribute(
        svg,
        "clock-hour-sweep",
        "values",
        hour_values,
    )
    svg = set_attribute(
        svg,
        "clock-minute-sweep",
        "values",
        minute_values,
    )
    svg = set_attribute(svg, "clock-hour-sweep", "keyTimes", hour_key_times)
    svg = set_attribute(svg, "clock-hour-sweep", "calcMode", "discrete")
    svg = set_attribute(svg, "clock-hour-sweep", "dur", "43200s")
    svg = set_attribute(svg, "clock-minute-sweep", "keyTimes", minute_key_times)
    svg = set_attribute(svg, "clock-minute-sweep", "calcMode", "discrete")
    svg = set_attribute(svg, "clock-minute-sweep", "dur", "3600s")

    clock_text = local_time.strftime("%I:%M %p").lstrip("0")
    svg = replace_text(svg, "clock-time", f"{clock_text} IST")
    condition = weather_label(int(weather["weather_code"]))
    if "heat" in layers:
        condition = f"hot, {condition}"
    if "wind" in layers:
        condition = f"windy, {condition}"
    summary = (
        f"Guntur weather: {condition}, "
        f"{float(weather['temperature_2m']):.0f} C, "
        f"wind {float(weather['wind_speed_10m']):.0f} km/h"
    )
    svg = replace_text(svg, "window-weather-summary", summary)
    svg = replace_text(
        svg,
        "description",
        f"A pixel-art coding room at {clock_text} IST. {summary}.",
    )
    return svg


def main() -> None:
    source = SVG_PATH.read_text(encoding="utf-8")
    now = datetime.now(TIMEZONE)
    updated = render_room(source, now, fetch_weather())
    changed = updated != source
    if changed:
        SVG_PATH.write_text(updated, encoding="utf-8")
    version = hashlib.sha256(updated.encode("utf-8")).hexdigest()[:12]
    readme = README_PATH.read_text(encoding="utf-8")
    readme = replace_activity_image_cache_key(
        readme, now.strftime("%Y%m%d%H%M")
    )
    updated_readme = replace_room_image_cache_key(readme, version)
    if updated_readme != readme:
        README_PATH.write_text(updated_readme, encoding="utf-8")
        changed = True
    status = "Updated" if changed else "Already current"
    print(
        f"{status} Pixel Studio for {datetime.now(TIMEZONE):%Y-%m-%d %H:%M %Z} "
        "with Guntur weather."
    )


if __name__ == "__main__":
    main()
