#!/usr/bin/env python3
"""Create the Ed25519-authenticated manifest for a HES Android GitHub Release."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

REPOSITORY = "beheshti2025hesam-prog/btc_tabdeal_public_test"
APK_ASSET = "HES-Android-ARM64-Signed-Release.apk"
STABLE_VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")


def build_signed_manifest(
    apk_path: Path,
    version: str,
    version_code: int,
    release_notes: str,
    private_key_hex: str,
    expected_public_key_hex: str,
    published_at: int | None = None,
) -> dict[str, Any]:
    if not STABLE_VERSION.fullmatch(version):
        raise ValueError("Only stable MAJOR.MINOR.PATCH versions can be published.")
    if version_code <= 0:
        raise ValueError("Android versionCode must be positive.")
    if not release_notes.strip() or len(release_notes) > 4000:
        raise ValueError("Release notes must contain 1-4000 characters.")
    if not apk_path.is_file() or apk_path.stat().st_size <= 0:
        raise ValueError("Signed Android APK is missing or empty.")

    try:
        private_bytes = bytes.fromhex(private_key_hex)
        expected_public_bytes = bytes.fromhex(expected_public_key_hex)
    except ValueError as error:
        raise ValueError("Manifest signing key material must be hexadecimal.") from error
    if len(private_bytes) != 32 or len(expected_public_bytes) != 32:
        raise ValueError("Ed25519 private seed and pinned public key must each be 32 bytes.")

    private_key = Ed25519PrivateKey.from_private_bytes(private_bytes)
    actual_public_bytes = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    if actual_public_bytes != expected_public_bytes:
        raise ValueError("Manifest private key does not match the app-pinned public key.")

    tag = f"hes-android-v{version}"
    download_url = (
        f"https://github.com/{REPOSITORY}/releases/download/{tag}/{APK_ASSET}"
    )
    manifest = {
        "version": version,
        "version_code": version_code,
        "package_id": "com.hes.tradeagent",
        "abi": "arm64-v8a",
        "download_url": download_url,
        "sha256": hashlib.sha256(apk_path.read_bytes()).hexdigest(),
        "release_notes": release_notes,
        "published_at": int(time.time()) if published_at is None else int(published_at),
    }
    # Keep this key order and compact JSON encoding aligned with Rust serde_json::to_vec(UpdateManifest).
    payload = json.dumps(
        manifest, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    signature_hex = private_key.sign(payload).hex()
    return {"manifest": manifest, "signature_hex": signature_hex}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apk", type=Path, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--version-code", type=int, required=True)
    parser.add_argument("--release-notes", required=True)
    parser.add_argument("--expected-public-key-hex", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--private-key-env",
        default="HES_UPDATE_MANIFEST_SIGNING_KEY_HEX",
    )
    args = parser.parse_args()
    private_key_hex = os.environ.get(args.private_key_env, "")
    if not private_key_hex:
        raise SystemExit(f"Required protected environment variable is missing: {args.private_key_env}")
    envelope = build_signed_manifest(
        args.apk,
        args.version,
        args.version_code,
        args.release_notes,
        private_key_hex,
        args.expected_public_key_hex,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(envelope, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
