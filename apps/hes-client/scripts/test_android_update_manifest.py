from pathlib import Path
import tempfile
import unittest

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from create_android_update_manifest import build_signed_manifest


class AndroidUpdateManifestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.apk = Path(self.temp.name) / "release.apk"
        self.apk.write_bytes(b"test signed apk bytes")
        self.seed = bytes(range(32))
        self.private = Ed25519PrivateKey.from_private_bytes(self.seed)
        self.public_hex = self.private.public_key().public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        ).hex()

    def tearDown(self):
        self.temp.cleanup()

    def build(self, **overrides):
        args = {
            "apk_path": self.apk,
            "version": "0.2.0",
            "version_code": 2,
            "release_notes": "Security update",
            "private_key_hex": self.seed.hex(),
            "expected_public_key_hex": self.public_hex,
            "published_at": 1_798_000_000,
        }
        args.update(overrides)
        return build_signed_manifest(**args)

    def test_creates_manifest_with_matching_release_asset_and_sha256_signature(self):
        envelope = self.build()
        manifest = envelope["manifest"]
        self.assertEqual(manifest["version"], "0.2.0")
        self.assertEqual(manifest["version_code"], 2)
        self.assertEqual(
            manifest["download_url"],
            "https://github.com/beheshti2025hesam-prog/btc_tabdeal_public_test/releases/download/hes-android-v0.2.0/HES-Android-ARM64-Signed-Release.apk",
        )
        self.assertEqual(manifest["sha256"], __import__("hashlib").sha256(self.apk.read_bytes()).hexdigest())
        payload = __import__("json").dumps(
            manifest, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")
        self.private.public_key().verify(bytes.fromhex(envelope["signature_hex"]), payload)

    def test_rejects_private_key_that_does_not_match_pinned_public_key(self):
        other = Ed25519PrivateKey.from_private_bytes(bytes(reversed(range(32))))
        other_public = other.public_key().public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        ).hex()
        with self.assertRaisesRegex(ValueError, "does not match"):
            self.build(expected_public_key_hex=other_public)

    def test_rejects_prerelease_versions_and_invalid_version_codes(self):
        with self.assertRaisesRegex(ValueError, "stable"):
            self.build(version="0.2.0-rc.1")
        with self.assertRaisesRegex(ValueError, "versionCode"):
            self.build(version_code=0)

    def test_rejects_empty_artifacts_and_release_notes(self):
        self.apk.write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "missing or empty"):
            self.build()
        self.apk.write_bytes(b"apk")
        with self.assertRaisesRegex(ValueError, "Release notes"):
            self.build(release_notes="   ")


if __name__ == "__main__":
    unittest.main()
