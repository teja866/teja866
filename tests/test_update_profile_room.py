import json
import unittest
from datetime import datetime
from io import BytesIO
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from xml.etree import ElementTree
from zoneinfo import ZoneInfo
from unittest.mock import patch

from scripts.update_profile_room import (
    fetch_weather,
    render_room,
    replace_activity_image_cache_key,
    replace_room_image_cache_key,
    weather_layers,
)


ROOT = Path(__file__).resolve().parents[1]
TIMEZONE = ZoneInfo("Asia/Kolkata")


def element_by_id(svg: str, element_id: str) -> ElementTree.Element:
    root = ElementTree.fromstring(svg)
    return next(element for element in root.iter() if element.get("id") == element_id)


class RoomRenderingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.svg = (ROOT / "pixel-studio.svg").read_text(encoding="utf-8")

    def test_night_weather_and_clock_are_rendered_from_ist_and_conditions(self) -> None:
        weather = {
            "temperature_2m": 22,
            "apparent_temperature": 23,
            "weather_code": 45,
            "wind_speed_10m": 35,
            "sunrise": "2027-01-01T06:30",
            "sunset": "2027-01-01T17:50",
        }

        rendered = render_room(
            self.svg,
            datetime(2027, 1, 1, 22, 34, 30, tzinfo=TIMEZONE),
            weather,
        )

        self.assertEqual(element_by_id(rendered, "window-moon").get("display"), "inline")
        self.assertEqual(element_by_id(rendered, "window-sun").get("display"), "none")
        self.assertEqual(
            element_by_id(rendered, "clock-minute-hand").get("transform"),
            "rotate(207.00 830 126)",
        )
        self.assertEqual(
            element_by_id(rendered, "clock-hour-hand").get("transform"),
            "rotate(317.25 830 126)",
        )
        self.assertEqual(
            element_by_id(rendered, "window-weather-fog").get("display"), "inline"
        )
        self.assertEqual(
            element_by_id(rendered, "window-weather-wind").get("display"), "inline"
        )
        minute_animation = element_by_id(rendered, "clock-minute-sweep")
        minute_values = minute_animation.get("values", "").split(";")
        minute_key_times = minute_animation.get("keyTimes", "").split(";")
        self.assertEqual(len(minute_values), 61)
        self.assertEqual(minute_values[0], "207.00 830 126")
        self.assertEqual(minute_values[1], "213.00 830 126")
        self.assertEqual(minute_values[-1], "567.00 830 126")
        self.assertEqual(minute_key_times[1], "0.016666667")
        self.assertEqual(minute_key_times[-1], "1.000000000")
        self.assertEqual(minute_animation.get("dur"), "3600s")
        self.assertEqual(minute_animation.get("calcMode"), "discrete")

        hour_animation = element_by_id(rendered, "clock-hour-sweep")
        self.assertEqual(len(hour_animation.get("values", "").split(";")), 721)
        self.assertEqual(hour_animation.get("dur"), "43200s")
        self.assertEqual(hour_animation.get("calcMode"), "discrete")
        self.assertEqual(
            hour_animation.get("values", "").split(";")[0],
            "317.25 830 126",
        )
        self.assertIn(
            "Guntur weather: windy, fog",
            element_by_id(rendered, "description").text,
        )

    def test_clouds_move_left_to_right_continuously(self) -> None:
        cloud_group = element_by_id(self.svg, "window-weather-clouds")
        animation = next(
            element
            for element in cloud_group
            if element.tag.endswith("animateTransform")
        )
        start_x, end_x = (
            float(value.split()[0])
            for value in animation.get("values", "").split(";")
        )

        self.assertGreater(end_x, start_x)
        self.assertEqual(animation.get("repeatCount"), "indefinite")

    def test_day_snow_uses_sun_and_snowfall_visuals(self) -> None:
        weather = {
            "temperature_2m": 1,
            "apparent_temperature": -2,
            "weather_code": 71,
            "wind_speed_10m": 4,
            "sunrise": "2027-01-01T06:30",
            "sunset": "2027-01-01T17:50",
        }

        rendered = render_room(
            self.svg,
            datetime(2027, 1, 1, 12, 0, tzinfo=TIMEZONE),
            weather,
        )

        self.assertEqual(element_by_id(rendered, "window-sun").get("display"), "inline")
        self.assertEqual(element_by_id(rendered, "window-moon").get("display"), "none")
        self.assertEqual(
            element_by_id(rendered, "window-weather-snow").get("display"), "inline"
        )

    def test_rain_and_heat_conditions_get_distinct_visual_layers(self) -> None:
        layers = weather_layers(
            {
                "weather_code": 61,
                "wind_speed_10m": 8,
                "apparent_temperature": 39,
            }
        )

        self.assertEqual(layers, {"clouds", "rain", "heat"})

    def test_monitor_shows_commits_without_project_previews(self) -> None:
        root = ElementTree.fromstring(self.svg)
        ids = {element.get("id") for element in root.iter()}

        self.assertIn("monitor-commit-1", ids)
        self.assertNotIn("monitor-cinepass", ids)
        self.assertNotIn("monitor-healthcare", ids)


class WeatherRequestTests(unittest.TestCase):
    def test_fetches_current_weather_for_guntur(self) -> None:
        today = datetime.now(TIMEZONE).date().isoformat()
        payload = {
            "current": {
                "temperature_2m": 31.2,
                "apparent_temperature": 35.1,
                "weather_code": 2,
                "wind_speed_10m": 12.3,
            },
            "daily": {
                "time": [today],
                "sunrise": [f"{today}T06:30"],
                "sunset": [f"{today}T17:50"],
            },
        }
        with patch(
            "scripts.update_profile_room.urlopen",
            return_value=BytesIO(json.dumps(payload).encode("utf-8")),
        ) as open_url:
            weather = fetch_weather()

        self.assertEqual(weather["weather_code"], 2)
        self.assertEqual(weather["sunset"], f"{today}T17:50")
        query = parse_qs(urlparse(open_url.call_args.args[0].full_url).query)
        self.assertEqual(query["latitude"], ["16.3067"])
        self.assertEqual(query["longitude"], ["80.4365"])
        self.assertEqual(query["daily"], ["sunrise,sunset"])

    def test_cache_key_tracks_the_refreshed_room_svg(self) -> None:
        markdown = '<img src="./pixel-studio.svg" alt="Room">'

        self.assertEqual(
            replace_room_image_cache_key(markdown, "new"),
            '<img src="./pixel-studio.svg?v=new" alt="Room">',
        )

    def test_cache_key_refreshes_the_published_snake_card(self) -> None:
        markdown = (
            '<img src="https://raw.githubusercontent.com/teja866/teja866/'
            'output/profile-activity.svg?v=old" alt="Activity">'
        )

        self.assertEqual(
            replace_activity_image_cache_key(markdown, "202701011500"),
            '<img src="https://raw.githubusercontent.com/teja866/teja866/'
            'output/profile-activity.svg?v=202701011500" alt="Activity">',
        )


if __name__ == "__main__":
    unittest.main()
