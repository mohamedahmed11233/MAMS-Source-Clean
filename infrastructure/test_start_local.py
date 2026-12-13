"""Focused launcher checks; no service or database mutations."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import start_local as launcher


class LauncherTests(unittest.TestCase):
    def test_healthy_services_are_reused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            vite = root / "frontend/node_modules/vite/bin/vite.js"
            vite.parent.mkdir(parents=True)
            vite.touch()
            with (
                patch.object(launcher, "ROOT", root),
                patch.object(launcher, "RUNTIME", root / ".runtime"),
                patch.object(launcher, "local_environment", return_value={}),
                patch.object(launcher.shutil, "which", return_value="existing-tool"),
                patch.object(launcher, "ensure_database"),
                patch.object(launcher, "ensure_redis"),
                patch.object(launcher, "ensure_worker"),
                patch.object(launcher, "http_ok", return_value=True),
                patch.object(launcher, "start_background") as spawn,
                patch.object(launcher.webbrowser, "open") as browser,
            ):
                launcher.start(no_browser=True)
                spawn.assert_not_called()
                browser.assert_not_called()
                launcher.start()
                browser.assert_called_once_with(launcher.UI_URL)

    def test_missing_http_services_start_and_wait(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            vite = root / "frontend/node_modules/vite/bin/vite.js"
            vite.parent.mkdir(parents=True)
            vite.touch()
            with (
                patch.object(launcher, "ROOT", root),
                patch.object(launcher, "RUNTIME", root / ".runtime"),
                patch.object(launcher, "local_environment", return_value={}),
                patch.object(launcher.shutil, "which", return_value="existing-tool"),
                patch.object(launcher, "ensure_database"),
                patch.object(launcher, "ensure_redis"),
                patch.object(launcher, "ensure_worker"),
                patch.object(launcher, "http_ok", return_value=False),
                patch.object(launcher, "wait_for") as wait,
                patch.object(launcher, "start_background") as spawn,
            ):
                launcher.start(no_browser=True)
                self.assertEqual(spawn.call_count, 2)
                self.assertEqual(wait.call_count, 3)
                self.assertIn("runserver", spawn.call_args_list[0].args[0])
                self.assertEqual(spawn.call_args_list[1].args[1], "local-ui")

    def test_existing_database_is_not_reinitialized(self):
        env = {
            "POSTGRES_HOST": "127.0.0.1",
            "POSTGRES_PORT": "55432",
            "POSTGRES_DB": "mams_phase2",
            "POSTGRES_USER": "test",
            "POSTGRES_PASSWORD": "test",
        }
        with (
            patch("psycopg.connect") as connect,
            patch.object(launcher, "run_quiet") as run,
        ):
            launcher.ensure_database(env)
            connect.assert_called_once()
            run.assert_not_called()

    def test_existing_redis_does_not_start_docker(self):
        with patch("redis.Redis") as redis, patch.object(launcher, "run_quiet") as run:
            redis.return_value.__enter__.return_value.ping.return_value = True
            launcher.ensure_redis({"REDIS_PASSWORD": "test"})
            run.assert_not_called()

    def test_redis_start_uses_only_existing_compose_redis_service(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(launcher, "RUNTIME", Path(directory)),
            patch("redis.Redis") as redis,
            patch.object(launcher.shutil, "which", return_value="docker"),
            patch.object(launcher, "run_quiet", return_value=True),
            patch.object(
                launcher.subprocess, "run", return_value=Mock(returncode=0)
            ) as run,
            patch.object(launcher, "wait_for"),
        ):
            redis.return_value.__enter__.return_value.ping.return_value = False
            launcher.ensure_redis({"REDIS_PASSWORD": "test"})
            self.assertEqual(run.call_args.args[0][-3:], ["up", "-d", "redis"])

    def test_wait_timeout_is_explicit(self):
        with (
            patch.object(launcher.time, "monotonic", side_effect=[0, 10]),
            self.assertRaisesRegex(RuntimeError, "did not become ready"),
        ):
            launcher.wait_for(lambda: False, "Test service", timeout=1)


if __name__ == "__main__":
    unittest.main()
