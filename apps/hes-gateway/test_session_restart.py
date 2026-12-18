"""Restart-boundary regression tests for persistent HES Gateway device sessions."""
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
    def test_systemd_unit_provisions_private_persistent_session_storage(self):
        repository_root = GATEWAY_PATH.parents[2]
        unit_path = repository_root / "deploy" / "systemd" / "hes-gateway.service"
        unit = unit_path.read_text(encoding="utf-8")
        self.assertIn("DynamicUser=yes", unit)
        self.assertIn("StateDirectory=hes-gateway", unit)
        self.assertIn("StateDirectoryMode=0700", unit)
        self.assertIn(
            "Environment=HES_GATEWAY_SESSION_DB=/var/lib/hes-gateway/sessions.sqlite3",
            unit,
        )

    def test_device_session_survives_process_restart_and_logout_revokes_it(self):
        with tempfile.TemporaryDirectory() as directory:
            database = str(Path(directory) / "sessions.sqlite3")
            password_hash = load_fresh_gateway("hes_gateway_seed").password_hash(
                "restart test password with sufficient length"
            )
            environment = patch.dict(os.environ, {
                "HES_GATEWAY_SESSION_DB": database,
                "HES_GATEWAY_PASSWORD_HASH": password_hash,
            })
            with environment:
                first_process = load_fresh_gateway("hes_gateway_process_one")
                token = "restart-persistent-device-session-token"
                key = first_process._digest(token)
                now = 1_900_000_000

                with patch.object(first_process.time, "time", return_value=now):
                    first_process._store_session(key, now)

                # A separately imported module has fresh process memory. The
                # only shared state is the private SQLite session database.
                second_process = load_fresh_gateway("hes_gateway_process_two")
                self.assertEqual(second_process.SESSIONS, {})
                with patch.object(second_process.time, "time", return_value=now + 1):
                    self.assertTrue(second_process._session_valid(token))

                # Logout revocation must also survive another process restart.
                second_process._revoke_session(key)
                third_process = load_fresh_gateway("hes_gateway_process_three")
                with patch.object(third_process.time, "time", return_value=now + 2):
                    self.assertFalse(third_process._session_valid(token))

    def test_session_refresh_is_persisted_for_a_fresh_process(self):
        with tempfile.TemporaryDirectory() as directory:
            database = str(Path(directory) / "sessions.sqlite3")
            first_process = load_fresh_gateway("hes_gateway_refresh_one")
            password_hash = first_process.password_hash(
                "refresh test password with sufficient length"
            )
            token = "refresh-persistent-device-session-token"
            now = 1_900_000_000

            with patch.dict(os.environ, {
                "HES_GATEWAY_SESSION_DB": database,
                "HES_GATEWAY_PASSWORD_HASH": password_hash,
            }):
                with patch.object(first_process.time, "time", return_value=now):
                    first_process._store_session(first_process._digest(token), now)
                    cookie = first_process._refresh_session(token)

                self.assertIn("Max-Age=" + str(first_process.SESSION_TTL), cookie)
                restarted_process = load_fresh_gateway("hes_gateway_refresh_two")
                with patch.object(
                    restarted_process.time, "time",
                    return_value=now + restarted_process.SESSION_TTL - 1,
                ):
                    self.assertTrue(restarted_process._session_valid(token))


if __name__ == "__main__":
    unittest.main()
