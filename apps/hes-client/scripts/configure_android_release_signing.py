#!/usr/bin/env python3
"""Configure the generated Tauri Android Gradle project for protected Release signing."""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys


SIGNING_BLOCK = """
    signingConfigs {
        create("release") {
            val keystorePropertiesFile = rootProject.file("keystore.properties")
            require(keystorePropertiesFile.exists()) {
                "Android release keystore.properties is required for Release signing"
            }
            val keystoreProperties = java.util.Properties()
            keystoreProperties.load(java.io.FileInputStream(keystorePropertiesFile))
            keyAlias = keystoreProperties["keyAlias"] as String
            keyPassword = keystoreProperties["password"] as String
            storeFile = file(keystoreProperties["storeFile"] as String)
            storePassword = keystoreProperties["password"] as String
        }
    }
"""


def configure_gradle(source: str) -> str:
    if 'signingConfig = signingConfigs.getByName("release")' in source:
        if 'keyAlias = keystoreProperties["keyAlias"] as String' not in source:
            raise ValueError("Existing Release signing configuration is incomplete")
        return source

    android_open = re.search(r"(?m)^android\s*\{", source)
    build_types = re.search(r"(?m)^\s*buildTypes\s*\{", source)
    if not android_open or not build_types:
        raise ValueError("Generated app/build.gradle.kts lacks android { or buildTypes {")

    updated = source[:android_open.end()] + "\n" + SIGNING_BLOCK + source[android_open.end():]
    release_block = re.search(r'(?m)^(\s*)getByName\("release"\)\s*\{', updated)
    if not release_block:
        raise ValueError('Generated buildTypes block lacks getByName("release")')

    insertion = release_block.end()
    indent = release_block.group(1) + "    "
    signing_line = (
        f'\n{indent}signingConfig = signingConfigs.getByName("release")\n'
    )
    updated = updated[:insertion] + signing_line + updated[insertion:]

    if "import java.util.Properties" not in updated:
        updated = "import java.util.Properties\nimport java.io.FileInputStream\n" + updated
    return updated


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--gradle", required=True, type=Path)
    args = parser.parse_args()
    if not args.gradle.is_file():
        print(f"Gradle app file not found: {args.gradle}", file=sys.stderr)
        return 2
    original = args.gradle.read_text(encoding="utf-8")
    configured = configure_gradle(original)
    args.gradle.write_text(configured, encoding="utf-8")
    print("Android Release signing configured (private keystore remains outside the repository).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
