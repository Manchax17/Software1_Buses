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


class DemoCLI(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "scripts").mkdir()
        (self.root / ".venv/bin").mkdir(parents=True)
        (self.root / "bin").mkdir()
        if SOURCE.exists():
            shutil.copy(SOURCE, self.root / "scripts/demo_seed.py")
        self.log = self.root / "calls"
        docker = self.root / "bin/docker"
        docker.write_text('''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
assert args[:2] == ['--host', 'unix:///var/run/docker.sock']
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
with open(LOG, 'a') as f: f.write(json.dumps(['python', *args, os.getcwd(), os.environ['DATABASE_URL'], os.environ['ALEMBIC_DATABASE_URL']]) + '\\n')
with open(LOG, 'a') as f: f.write(json.dumps(['google-env', 'uvicorn' in args, os.environ.get('GOOGLE_CLIENT_ID'), os.environ.get('DEMO_UNRELATED_FLAG')]) + '\\n')
if os.path.exists(FAIL_SEED) and 'seed_dev.py' in ' '.join(args): sys.exit(7)
if os.path.exists(WAIT_API) and 'uvicorn' in args:
 import time
 open(API_READY, 'w').close()
 time.sleep(60)
'''.replace('LOG', repr(str(self.log))).replace('FAIL_SEED', repr(str(self.root / 'fail_seed'))).replace('WAIT_API', repr(str(self.root / 'wait_api'))).replace('API_READY', repr(str(self.root / 'api_ready'))))
        docker.chmod(0o755)
        python.chmod(0o755)
        self.env = {**os.environ, "PATH": str(self.root / "bin") + os.pathsep + os.environ["PATH"], "CALL_LOG": str(self.log)}
        self.env.pop("GOOGLE_CLIENT_ID", None)
        self.env.pop("DEMO_UNRELATED_FLAG", None)

    def run_cli(self, *args, **env):
        return subprocess.run([sys.executable, str(self.root / 'scripts/demo_seed.py'), *args], cwd=self.root, env={**self.env, **env}, text=True, capture_output=True, timeout=15)

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def test_success_uses_isolated_postgres_migration_seed_api_and_cleans_up(self):
        result = self.run_cli('--port', '8123')
        self.assertEqual((result.returncode, result.stdout, result.stderr), (
            0, "December demo seed loaded. Starting API at http://127.0.0.1:8123.\n", "",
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

    def test_only_the_api_receives_the_optional_public_google_client_id(self):
        public_id = "demo-test.apps.googleusercontent.com"
        result = self.run_cli(GOOGLE_CLIENT_ID=public_id, DEMO_UNRELATED_FLAG="ignore-me")
        self.assertEqual((result.returncode, result.stdout, result.stderr), (
            0, "December demo seed loaded. Starting API at http://127.0.0.1:8003.\n", "",
        ))
        calls = self.calls()
        self.assertEqual([c for c in calls if c[0] == "google-env"], [
            ["google-env", False, None, None],
            ["google-env", False, None, None],
            ["google-env", True, public_id, None],
        ])
        self.assertEqual(calls[-1][1], "stop")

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
        process = subprocess.Popen([sys.executable, str(self.root / 'scripts/demo_seed.py')], cwd=self.root, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            deadline = time.monotonic() + 10
            while not (self.root / 'api_ready').exists() and process.poll() is None and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertTrue((self.root / 'api_ready').exists())
            process.send_signal(signal.SIGTERM)
            stdout, stderr = process.communicate(timeout=10)
            self.assertEqual(process.returncode, 130, stdout + stderr)
            self.assertEqual(self.calls()[-1][1], 'stop')
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()

    def test_help_needs_no_dependencies_and_invalid_port_is_rejected(self):
        result = self.run_cli('--help')
        self.assertEqual(result.returncode, 0)
        self.assertIn('--port', result.stdout)
        result = self.run_cli('--port', '65536')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.log.exists())


if __name__ == '__main__':
    unittest.main()
