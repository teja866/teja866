#!/usr/bin/env python3
"""Build the profile activity card with an animated contribution GIF."""

from __future__ import annotations

import base64
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    source = ROOT / "profile-activity.svg"
    gif = ROOT / "dist" / "ocean.gif"
    output = ROOT / "dist" / "profile-activity.svg"

    svg = source.read_text(encoding="utf-8")
    gif_data = base64.b64encode(gif.read_bytes()).decode("ascii")
    image = (
        '  <image x="30" y="88" width="465" height="112" '
        'preserveAspectRatio="none" '
        f'href="data:image/gif;base64,{gif_data}">'
        '<title>Animated GitHub contribution snake</title></image>\n'
    )
    pattern = re.compile(
        r'  <rect x="30" y="88".*?(?=  <text x="510" y="99")',
        re.DOTALL,
    )
    updated, count = pattern.subn(lambda _: image, svg, count=1)
    if count != 1:
        raise ValueError("Could not locate the contribution grid in profile-activity.svg")

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary_output = output.with_name(f".{output.name}.tmp")
    temporary_output.write_text(updated, encoding="utf-8")
    temporary_output.replace(output)


if __name__ == "__main__":
    main()
