#!/usr/bin/env python3
"""Make Android's launcher explicitly use the generated circular HES icon."""

from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ANDROID_NS = "http://schemas.android.com/apk/res/android"
ET.register_namespace("android", ANDROID_NS)


def configure_manifest(path: Path, check_only: bool = False) -> bool:
    """Set android:roundIcon without changing the existing launcher icon."""
    tree = ET.parse(path)
    root = tree.getroot()
    application = root.find("application")
    if application is None:
        raise ValueError("AndroidManifest.xml has no application element")

    key = f"{{{ANDROID_NS}}}roundIcon"
    expected = "@mipmap/ic_launcher_round"
    current = application.get(key)
    if current == expected:
        return False
    if check_only:
        raise ValueError("android:roundIcon is not mapped to @mipmap/ic_launcher_round")

    application.set(key, expected)
    tree.write(path, encoding="utf-8", xml_declaration=True)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        changed = configure_manifest(args.manifest, check_only=args.check)
    except (OSError, ET.ParseError, ValueError) as exc:
        print(f"Android round-icon configuration failed: {exc}", file=sys.stderr)
        return 1
    print("Android round icon verified." if args.check else (
        "Android round icon configured." if changed else "Android round icon already configured."
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
