"""Restart and bounded-lifetime regression tests for persistent Gateway sessions."""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


GATEWAY_PATH = Path(__file__).with_name("gateway.py")


def load_fresh_gateway(module_name):
    """Load a clean module instance, modelling a new Gateway process."""
    spec = importlib.util.spec_from_file_location(module_name, GATEWAY_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class GatewaySessionRestartTests(unittest.TestCase):
    def test_device_session_survives_restart_and_logout_revokes_it(self):
        with tempfile.TemporaryDirectory() as directory:
            database = str(Path(directory) / "sessions.sqlite3")
            first = load_fresh_gateway("hes_gateway_restart_one")
            password_hash = first.password_hash("restart test password with sufficient length")
            token = "restart-persistent-device-session-token"
            key = first._digest(token)
            now = 1_900_000_000

            with patch.dict(os.environ, {
                "HES_GATEWAY_SESSION_DB": database,
                "HES_GATEWAY_PASSWORD_HASH": password_hash,
            }):
                with patch.object(first.time, "time", return_value=now):
                    first._store_session(key, now)

                second = load_fresh_gateway("hes_gateway_restart_two")
                with patch.object(second.time, "time", return_value=now + 1):
                    self.assertTrue(second._session_valid(token))

                second._revoke_session(key)
                third = load_fresh_gateway("hes_gateway_restart_three")
                with patch.object(third.time, "time", return_value=now + 2):
                    self.assertFalse(third._session_valid(token))

    def test_rolling_idle_expiry_is_persisted_and_capped_by_absolute_lifetime(self):
        with tempfile.TemporaryDirectory() as directory:
            database = str(Path(directory) / "sessions.sqlite3")
            first = load_fresh_gateway("hes_gateway_refresh_one")
            password_hash = first.password_hash("refresh test password with sufficient length")
            token = "refresh-persistent-device-session-token"
            now = 1_900_000_000

            with patch.dict(os.environ, {
                "HES_GATEWAY_SESSION_DB": database,
                "HES_GATEWAY_PASSWORD_HASH": password_hash,
            }):
                with patch.object(first.time, "time", return_value=now):
                    first._store_session(first._digest(token), now)

                # Refresh at hour 7: cookie expiry is capped by the 12-hour
                # absolute deadline, leaving 5 hours rather than another 8.
                with patch.object(first.time, "time", return_value=now + 7 * 60 * 60):
                    cookie = first._refresh_session(token)
                self.assertIn("Max-Age=" + str(5 * 60 * 60), cookie)

                restarted = load_fresh_gateway("hes_gateway_refresh_two")
                with patch.object(
                    restarted.time, "time",
                    return_value=now + 8 * 60 * 60 + 1,
                ):
                    self.assertTrue(restarted._session_valid(token))
                with patch.object(
                    restarted.time, "time",
                    return_value=now + restarted.SESSION_MAX_LIFETIME,
                ):
                    self.assertFalse(restarted._session_valid(token))

    def test_absolute_lifetime_expires_even_after_idle_refresh(self):
        with tempfile.TemporaryDirectory() as directory:
            database = str(Path(directory) / "sessions.sqlite3")
            first = load_fresh_gateway("hes_gateway_absolute_one")
            password_hash = first.password_hash("absolute expiry password sufficiently long")
            token = "absolute-lifetime-device-session-token"
            key = first._digest(token)
            now = 1_900_000_000

            with patch.dict(os.environ, {
                "HES_GATEWAY_SESSION_DB": database,
                "HES_GATEWAY_PASSWORD_HASH": password_hash,
            }):
                with patch.object(first.time, "time", return_value=now):
                    first._store_session(key, now)
                restarted = load_fresh_gateway("hes_gateway_absolute_two")
                with patch.object(
                    restarted.time, "time",
                    return_value=now + 7 * 60 * 60,
                ):
                    cookie = restarted._refresh_session(token)
                self.assertIn("Max-Age=" + str(5 * 60 * 60), cookie)
                with patch.object(
                    restarted.time, "time",
                    return_value=now + restarted.SESSION_MAX_LIFETIME - 1,
                ):
                    self.assertTrue(restarted._session_valid(token))
                with patch.object(
                    restarted.time, "time",
                    return_value=now + restarted.SESSION_MAX_LIFETIME,
                ):
                    self.assertFalse(restarted._session_valid(token))

    def test_session_ttl_policy_is_bounded(self):
        gateway = load_fresh_gateway("hes_gateway_ttl_policy")
        self.assertEqual(gateway.SESSION_TTL, 8 * 60 * 60)
        self.assertEqual(gateway.SESSION_MAX_LIFETIME, 12 * 60 * 60)


if __name__ == "__main__":
    unittest.main()
