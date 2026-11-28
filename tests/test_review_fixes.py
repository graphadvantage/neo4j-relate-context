import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import uuid

from relate_tap.collector import ContainerRoutes
from relate_tap.remote_capture import RemoteCapture

REPO = str(Path(__file__).resolve().parent.parent)


def _dead_url():
    # A bound-then-closed port refuses connections immediately and deterministically.
    probe = socket.socket()
    probe.bind(('127.0.0.1', 0))
    port = probe.getsockname()[1]
    probe.close()
    return f'http://127.0.0.1:{port}'


def _spooled_events(directory):
    events = []
    for path in list(directory.glob('*.pending.jsonl')) + list(directory.glob('*.inflight.jsonl')):
        for line in path.read_text().splitlines():
            if line.strip():
                events.append(json.loads(line))
    return events


class RemoteCaptureResilienceTest(unittest.TestCase):
    def test_bad_console_url_raises_valueerror_not_oserror(self):
        # tap.main() catches ValueError so the wrapped MCP server still launches.
        for url in ('ftp://host/x', 'http://user:secret@host'):
            with patch.dict(os.environ, {'RELATE_TAP_CONSOLE_URL': url}):
                with self.assertRaises(ValueError):
                    RemoteCapture()

    def test_delivery_failure_spools_and_never_blocks_the_hot_path(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {
                'RELATE_TAP_CONSOLE_URL': _dead_url(), 'RELATE_TAP_HOME': folder}):
            capture = RemoteCapture()
            event = {'id': str(uuid.uuid4()), 'kind': 'request', 'password': 'fixture-secret'}
            started = time.monotonic()
            capture.post('event', event)
            self.assertLess(time.monotonic() - started, 0.5)
            for _ in range(80):
                if _spooled_events(capture.directory):
                    break
                time.sleep(0.05)
            events = _spooled_events(capture.directory)
            self.assertEqual(events[0]['event']['password'], '[REDACTED]')
            capture.close()

    def test_concurrent_taps_do_not_delete_each_others_events(self):
        # Finding #1: separate processes share the spool directory but own their files.
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {
                'RELATE_TAP_CONSOLE_URL': _dead_url(), 'RELATE_TAP_HOME': folder}):
            tap_a, tap_b = RemoteCapture(), RemoteCapture()
            event_b = {'event': {'id': str(uuid.uuid4()), 'kind': 'request'}}
            tap_b._spool([event_b])
            # A runs a full claim/flush cycle; B is alive, so A must not adopt its file.
            tap_a._flush_spool()
            self.assertTrue(tap_b.pending.exists())
            self.assertIn(event_b, tap_b._read(tap_b.pending))
            tap_a.close()
            tap_b.close()

    def test_close_persists_event_blocked_in_delivery(self):
        # Finding #2: an event stuck mid-delivery must be durable after close() times out.
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {
                'RELATE_TAP_CONSOLE_URL': _dead_url(), 'RELATE_TAP_HOME': folder}):
            capture = RemoteCapture()
            started, release = threading.Event(), threading.Event()

            def blocking(_payload):
                started.set()
                release.wait(5)
            capture._deliver = blocking
            event = {'id': str(uuid.uuid4()), 'kind': 'disconnected'}
            capture.post('event', event)
            self.assertTrue(started.wait(2))
            capture.close(timeout=0.3)
            release.set()
            persisted = _spooled_events(capture.directory)
            self.assertEqual(persisted[0]['event']['id'], event['id'])

    def test_abandoned_spool_is_recovered_on_restart(self):
        # Finding #2: a tap that exits with undelivered events is adopted by the next one.
        with tempfile.TemporaryDirectory() as folder:
            env = {**os.environ, 'RELATE_TAP_CONSOLE_URL': _dead_url(), 'RELATE_TAP_HOME': folder,
                   'PYTHONPATH': REPO}
            marker = str(uuid.uuid4())
            child = ("from relate_tap.remote_capture import RemoteCapture;"
                     "c=RemoteCapture();"
                     f"c.post('event', {{'id': {marker!r}, 'kind': 'request'}});"
                     "c.close()")
            subprocess.run([sys.executable, '-c', child], env=env, check=True, timeout=30)
            with patch.dict(os.environ, {'RELATE_TAP_CONSOLE_URL': _dead_url(), 'RELATE_TAP_HOME': folder}):
                survivor = RemoteCapture()
                recovered = survivor._claim()
                self.assertTrue(any(p['event']['id'] == marker for p in recovered))
                survivor.close()

    def test_failed_retry_keeps_spool_private(self):
        # Finding #3: rewriting the spool on a failed retry must stay 0600.
        old = os.umask(0o022)
        try:
            with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {
                    'RELATE_TAP_CONSOLE_URL': _dead_url(), 'RELATE_TAP_HOME': folder}):
                capture = RemoteCapture()
                capture._spool([{'event': {'id': str(uuid.uuid4()), 'kind': 'request'}}])
                self.assertEqual(stat.S_IMODE(capture.pending.stat().st_mode), 0o600)
                capture._flush_spool()  # claim -> deliver (fails) -> rewrite remainder
                self.assertEqual(stat.S_IMODE(capture.inflight.stat().st_mode), 0o600)
                capture.close()
        finally:
            os.umask(old)


class ContainerRoutesFixesTest(unittest.TestCase):
    def test_foreign_per_agent_database_does_not_wedge_health(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {
                'RELATE_TAP_DATABASE_LAYOUT': 'per-agent', 'RELATE_TAP_VOLUME_AGENTS': 'codex'}):
            base = Path(folder)
            routes = ContainerRoutes(base / 'data', base / 'spool')
            stray = routes.directory / 'intruder' / 'intruder.rl'
            stray.parent.mkdir(parents=True)
            stray.write_bytes(b'not ours')
            routes.poll()
            routes.poll()
            self.assertEqual(routes.errors, [])
            self.assertNotIn('intruder', routes.stores)

    def test_flush_without_credentials_is_consumed_not_left_pending(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {}, clear=True):
            base = Path(folder)
            routes = ContainerRoutes(base / 'data', base / 'spool')
            self.assertIsNone(routes.credentials)
            routes.spool.mkdir(parents=True, exist_ok=True)
            request = routes.spool / 'codex.flush.json'
            request.write_text(json.dumps({'requested_at': 1.0}))
            routes.poll()
            self.assertFalse(request.exists())

    def test_flush_with_credentials_forces_replication_and_consumes_request(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            credentials = base / 'aura.env'
            credentials.write_text('NEO4J_URI=neo4j+s://x\n')
            with patch.dict(os.environ, {'RELATE_TAP_AURA_CREDENTIALS': str(credentials)}, clear=True):
                routes = ContainerRoutes(base / 'data', base / 'spool')
                routes.spool.mkdir(parents=True, exist_ok=True)
                request = routes.spool / 'codex.flush.json'
                request.write_text(json.dumps({'requested_at': 1.0}))
                with patch('aura_sync.AuraSync') as sync:
                    routes.poll()
                    sync.assert_called_once()
                    sync.return_value.flush.assert_called_once()
                self.assertFalse(request.exists())
                self.assertEqual(routes.errors, [])


class AgentSetupPartialFailureTest(unittest.TestCase):
    def test_failed_migration_does_not_flip_global_writer(self):
        # Finding #4: a malformed selected agent must not disable existing native memory.
        from relate_tap.agent_setup import plan
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            (home / '.claude').mkdir()
            (home / '.claude.json').write_text('{ not valid json ')
            native = home / '.relate-tap'
            native.mkdir()
            (native / 'config.json').write_text(json.dumps({'writer': 'native'}))
            changes, clients, skipped = plan(home, '/host/package', 'macos', ['claude-code'])
            self.assertEqual(clients, [])
            self.assertIn('claude-code', skipped)
            self.assertNotIn(native / 'config.json', changes)
            self.assertNotIn(home / '.claude.json', changes)


if __name__ == '__main__':
    unittest.main()
