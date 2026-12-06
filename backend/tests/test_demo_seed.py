"""CLI tests using isolated fake Docker and backend executables."""
import json
import os
import signal
import time
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "scripts" / "demo_seed.py"
STARTED = "December demo seed loaded. Starting API at http://127.0.0.1:8003.\n"
FALLBACK = " Google sign-in is disabled; email/password sign-in is still available.\n"
PUBLIC_ID = "demo-test.apps.googleusercontent.com"
OTHER_ID = "other-test.apps.googleusercontent.com"


class DemoCLI(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name)
        self.root = self.project / "backend"
        (self.root / "scripts").mkdir(parents=True)
        (self.root / ".venv/bin").mkdir(parents=True)
        (self.root / "bin").mkdir()
        self.cwd = self.project / "other-cwd"
        self.cwd.mkdir()
        self.dotenv = self.project / ".env"
        shutil.copy(SOURCE, self.root / "scripts/demo_seed.py")
        self.log = self.root / "calls"
        docker = self.root / "bin/docker"
        docker.write_text('''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
assert args[:2] == ['--host', 'unix:///var/run/docker.sock']
assert 'GOOGLE_CLIENT_ID' not in os.environ
assert 'DEMO_UNRELATED_FLAG' not in os.environ
args = args[2:]
with open(LOG, 'a') as f: f.write(json.dumps(['docker', *args]) + '\\n')
if args[0] == 'port': print('0.0.0.0:45678' if os.path.exists(BAD_ADDRESS) else '127.0.0.1:45678')
if args[0] == 'exec': sys.exit(0)
if args[0] == 'run': print('fake-container-id')
'''.replace('LOG', repr(str(self.log))).replace('BAD_ADDRESS', repr(str(self.root / 'bad_address'))))
        python = self.root / ".venv/bin/python"
        python.write_text('''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
if args[:1] == ['-I']:
 assert not {'GOOGLE_CLIENT_ID', 'JWT_SECRET', 'DATABASE_URL', 'DEMO_UNRELATED_FLAG'} & os.environ.keys()
 if os.path.exists(FAIL_PARSER):
  print('synthetic-tool-stdout')
  print('synthetic-tool-stderr', file=sys.stderr)
  sys.exit(1)
 os.execv(TEST_PYTHON, [TEST_PYTHON, *args])
with open(LOG, 'a') as f: f.write(json.dumps(['python', *args, os.getcwd(), os.environ['DATABASE_URL'], os.environ['ALEMBIC_DATABASE_URL']]) + '\\n')
with open(LOG, 'a') as f: f.write(json.dumps(['google-env', 'uvicorn' in args, os.environ.get('GOOGLE_CLIENT_ID'), os.environ.get('DEMO_UNRELATED_FLAG')]) + '\\n')
with open(LOG, 'a') as f: f.write(json.dumps(['app-config', os.environ['JWT_SECRET'], os.environ['DEBUG'], os.environ.get('GOOGLE_CLIENT_SECRET')]) + '\\n')
if os.path.exists(FAIL_SEED) and 'seed_dev.py' in ' '.join(args): sys.exit(7)
if os.path.exists(WAIT_API) and 'uvicorn' in args:
 import time
 open(API_READY, 'w').close()
 time.sleep(60)
'''.replace('LOG', repr(str(self.log))).replace('TEST_PYTHON', repr(sys.executable)).replace('FAIL_PARSER', repr(str(self.root / 'fail_parser'))).replace('FAIL_SEED', repr(str(self.root / 'fail_seed'))).replace('WAIT_API', repr(str(self.root / 'wait_api'))).replace('API_READY', repr(str(self.root / 'api_ready'))))
        docker.chmod(0o755)
        python.chmod(0o755)
        self.env = {**os.environ, "PATH": str(self.root / "bin") + os.pathsep + os.environ["PATH"], "CALL_LOG": str(self.log)}
        self.env.pop("GOOGLE_CLIENT_ID", None)
        self.env.pop("DEMO_UNRELATED_FLAG", None)

    def run_cli(self, *args, **env):
        return subprocess.run([sys.executable, str(self.root / 'scripts/demo_seed.py'), *args], cwd=self.cwd, env={**self.env, **env}, text=True, capture_output=True, timeout=15)

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def assert_google(self, result, client_id=None, warning=None):
        expected_stderr = f"Warning: {warning}{FALLBACK}" if warning else ""
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, STARTED, expected_stderr))
        calls = self.calls()
        self.assertEqual([c for c in calls if c[0] == "google-env"], [
            ["google-env", False, None, None],
            ["google-env", False, None, None],
            ["google-env", True, client_id, None],
        ])
        self.assertEqual(calls[-1][1], "stop")

    def test_success_uses_isolated_postgres_migration_seed_api_and_cleans_up(self):
        result = self.run_cli('--port', '8123')
        self.assertEqual((result.returncode, result.stdout, result.stderr), (
            0, "December demo seed loaded. Starting API at http://127.0.0.1:8123.\n",
            f"Warning: GOOGLE_CLIENT_ID is not set and the project-root .env is missing.{FALLBACK}",
        ))
        calls = self.calls()
        run = calls[0]
        self.assertIn('127.0.0.1::5432', run)
        self.assertIn('postgres:18-alpine', run)
        self.assertIn('--rm', run)
        self.assertEqual(calls[-1][1], 'stop')
        self.assertEqual([c for c in calls if c[0] == "google-env"], [
            ["google-env", False, None, None],
            ["google-env", False, None, None],
            ["google-env", True, None, None],
        ])
        py = [c for c in calls if c[0] == 'python']
        self.assertEqual(len(py), 3)
        self.assertIn('alembic', py[0])
        self.assertIn('--diciembre-2026', py[1])
        self.assertIn('--confirmar-base', py[1])
        self.assertIn('uvicorn', py[2])
        self.assertIn('8123', py[2])
        for call in py:
            self.assertTrue(call[-2].startswith('postgresql+asyncpg://'))
            self.assertIn('@127.0.0.1:45678/', call[-2])
            self.assertEqual(call[-1], call[-2])
            self.assertFalse(Path(call[-3]).is_relative_to(self.root))
            password = call[-2].split(':', 2)[2].split('@')[0]
            self.assertNotIn(password, result.stdout + result.stderr)

    def test_shell_client_id_takes_precedence_and_only_reaches_the_api(self):
        self.dotenv.write_text(f"GOOGLE_CLIENT_ID={OTHER_ID}\n")
        (self.root / 'fail_parser').touch()
        result = self.run_cli(GOOGLE_CLIENT_ID=f"  {PUBLIC_ID}  ", DEMO_UNRELATED_FLAG="ignore-me")
        self.assert_google(result, client_id=PUBLIC_ID)

    def test_dotenv_client_id_is_loaded_in_isolation_from_project_root(self):
        for assignment in [
            f"GOOGLE_CLIENT_ID={PUBLIC_ID} # inline comment",
            f"export GOOGLE_CLIENT_ID='{PUBLIC_ID}' # inline comment",
            f'GOOGLE_CLIENT_ID="{PUBLIC_ID}" # inline comment',
        ]:
            with self.subTest(assignment=assignment):
                (self.cwd / '.env').write_text(f"GOOGLE_CLIENT_ID={OTHER_ID}\n")
                (self.root / '.env').write_text(f"GOOGLE_CLIENT_ID={OTHER_ID}\n")
                self.dotenv.write_text(f'''# project config
{assignment}
DATABASE_URL=postgresql://synthetic-host/old
ALEMBIC_DATABASE_URL=postgresql://synthetic-host/other
JWT_SECRET=synthetic-jwt
GOOGLE_CLIENT_SECRET=synthetic-google-secret
DEBUG=true
DEMO_UNRELATED_FLAG=synthetic-unrelated
MULTILINE="first line
GOOGLE_CLIENT_ID={OTHER_ID}
last line"
''')
                self.log.write_text("")
                self.assert_google(self.run_cli(), client_id=PUBLIC_ID)
                calls = self.calls()
                for call in (c for c in calls if c[0] == 'python'):
                    self.assertIn('@127.0.0.1:45678/transporte_demo_test', call[-2])
                    self.assertEqual(call[-1], call[-2])
                config = [c[1:] for c in calls if c[0] == 'app-config']
                jwt_secret = config[0][0]
                self.assertRegex(jwt_secret, r"^[0-9a-f]{64}$")
                self.assertEqual(config, [[jwt_secret, "false", None]] * 3)

    def test_empty_and_invalid_shell_values_never_fall_back_to_dotenv(self):
        self.dotenv.write_text(f"GOOGLE_CLIENT_ID={PUBLIC_ID}\n")
        for value, warning in [
            ("", "GOOGLE_CLIENT_ID is empty in the shell."),
            ("not-google-synthetic-secret", "GOOGLE_CLIENT_ID has an invalid format in the shell."),
        ]:
            with self.subTest(warning=warning):
                self.log.write_text("")
                self.assert_google(self.run_cli(GOOGLE_CLIENT_ID=value), warning=warning)

    def test_dotenv_does_not_match_embedded_assignments_or_interpolate(self):
        for contents, warning in [
            (f'MULTILINE="first line\nGOOGLE_CLIENT_ID={PUBLIC_ID}\nlast line"\n',
             "GOOGLE_CLIENT_ID is not set in the project-root .env."),
            ('GOOGLE_CLIENT_ID=""\n', "GOOGLE_CLIENT_ID is empty in the project-root .env."),
            (f'OTHER_CLIENT_ID={PUBLIC_ID}\nGOOGLE_CLIENT_ID=${{OTHER_CLIENT_ID}}\n',
             "GOOGLE_CLIENT_ID has an invalid format in the project-root .env."),
        ]:
            with self.subTest(warning=warning):
                self.dotenv.write_text(contents)
                self.log.write_text("")
                self.assert_google(self.run_cli(), warning=warning)

    def test_unreadable_dotenv_warns_without_preventing_the_demo(self):
        self.dotenv.mkdir()
        self.assert_google(self.run_cli(), warning="Could not read the project-root .env.")

    def test_malformed_dotenv_warns_without_exposing_contents(self):
        self.dotenv.write_text(f'PRIVATE="synthetic-unclosed-secret\nGOOGLE_CLIENT_ID={PUBLIC_ID}\n')
        self.assert_google(self.run_cli(), warning="Could not parse the project-root .env.")

    def test_dotenv_tool_failure_warns_without_echoing_tool_output(self):
        self.dotenv.write_text(f"GOOGLE_CLIENT_ID={PUBLIC_ID}\n")
        (self.root / 'fail_parser').touch()
        self.assert_google(self.run_cli(), warning="Could not run the .env parser in backend/.venv.")

    def test_seed_failure_still_stops_container_and_does_not_launch_api(self):
        (self.root / 'fail_seed').touch()
        result = self.run_cli()
        self.assertNotEqual(result.returncode, 0)
        calls = self.calls()
        self.assertEqual(calls[-1][1], 'stop')
        self.assertEqual((result.returncode, result.stdout, result.stderr), (
            1, "", "Demo failed while loading the seed: CalledProcessError\n",
        ))
        self.assertFalse(any('uvicorn' in c for c in calls))

    def test_rejects_non_loopback_docker_address_and_cleans_up(self):
        (self.root / 'bad_address').touch()
        result = self.run_cli()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls()[-1][1], 'stop')
        self.assertFalse(any(c[0] == 'python' for c in self.calls()))

    def test_sigterm_stops_container(self):
        (self.root / 'wait_api').touch()
        process = subprocess.Popen([sys.executable, str(self.root / 'scripts/demo_seed.py')], cwd=self.cwd, env={**self.env, "GOOGLE_CLIENT_ID": PUBLIC_ID}, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            deadline = time.monotonic() + 10
            while not (self.root / 'api_ready').exists() and process.poll() is None and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertTrue((self.root / 'api_ready').exists())
            process.send_signal(signal.SIGTERM)
            stdout, stderr = process.communicate(timeout=10)
            self.assertEqual((process.returncode, stdout, stderr), (130, STARTED, "Stopping demo.\n"))
            self.assertEqual(self.calls()[-1][1], 'stop')
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()

    def test_help_needs_no_dependencies_and_invalid_port_is_rejected(self):
        result = self.run_cli('--help')
        self.assertEqual(result.returncode, 0)
        self.assertIn('--port', result.stdout)
        self.assertIn('GOOGLE_CLIENT_ID', result.stdout)
        self.assertEqual(result.stderr, "")
        result = self.run_cli('--port', '65536')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.log.exists())


if __name__ == '__main__':
    unittest.main()
