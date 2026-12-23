#!/usr/bin/env python3
"""Generate safe-inset Android adaptive foregrounds from the approved HES icon."""
from __future__ import annotations

import argparse
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image

SVG_NS = "{http://www.w3.org/2000/svg}"
DENSITIES = {"mdpi": 108, "hdpi": 162, "xhdpi": 216, "xxhdpi": 324, "xxxhdpi": 432}
MIN_MARGIN_RATIO = 0.18


def foreground_svg(source: Path) -> str:
    root = ET.parse(source).getroot()
    defs = root.find(f"{SVG_NS}defs")
    image = root.find(f"{SVG_NS}image")
    if defs is None or image is None:
        raise ValueError("Approved icon must contain defs and one embedded image")
    x, y = float(image.get("x", "0")), float(image.get("y", "0"))
    width, height = float(image.get("width", "0")), float(image.get("height", "0"))
    if (x, y, width, height) != (106.0, 106.0, 300.0, 300.0):
        raise ValueError("Approved artwork geometry changed; refusing to generate Android icons")
    out = ET.Element(f"{SVG_NS}svg", {
        "xmlns": "http://www.w3.org/2000/svg",
        "width": "512", "height": "512", "viewBox": "0 0 512 512"
    })
    out.append(defs)
    out.append(image)
    return ET.tostring(out, encoding="unicode")


def render(source: Path, res: Path) -> None:
    svg = foreground_svg(source)
    with tempfile.TemporaryDirectory() as tmp:
        svg_path = Path(tmp) / "foreground.svg"
        svg_path.write_text(svg, encoding="utf-8")
        for density, size in DENSITIES.items():
            target = res / f"mipmap-{density}" / "ic_launcher_foreground.png"
            target.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                ["rsvg-convert", "--width", str(size), "--height", str(size),
                 "--output", str(target), str(svg_path)],
                check=True,
            )
            with Image.open(target) as image:
                rgba = image.convert("RGBA")
                alpha = rgba.getchannel("A")
                bbox = alpha.getbbox()
                if bbox is None:
                    raise RuntimeError(f"Empty foreground generated: {target}")
                left, top, right, bottom = bbox
                margin = min(left, top, size - right, size - bottom) / size
                if margin < MIN_MARGIN_RATIO:
                    raise RuntimeError(
                        f"Adaptive foreground lacks safe inset: {target} "
                        f"bbox={bbox}, margin={margin:.3f}"
                    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--res", type=Path, required=True)
    args = parser.parse_args()
    render(args.source, args.res)


if __name__ == "__main__":
    main()
