#!/usr/bin/env python3
# Copyright © 2026 Josue Ivan Sanchez. All rights reserved.
"""Tests for guardian v1 — in-process fake services, no network beyond
localhost, no real services, no ntfy (alerts are captured, not sent).

Run:  python -m unittest test_guardian_v1 -v
"""

import json
import os
import signal
import socket
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from guardian import Guardian  # noqa: E402
from guardian import probe as probe_mod  # noqa: E402
from guardian import state as state_mod  # noqa: E402
import watchdog_once  # noqa: E402


# ------------------------------------------------------------------ fakes
def make_server(routes):
    """routes: {path: (status, body_str_or_bytes, content_type)}.
    Returns (server, port). Runs in a daemon thread."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            status, body, ctype = routes.get(
                self.path, (404, b"Not Found", "text/plain"))
            if isinstance(body, str):
                body = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_address[1]


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class TcpListener:
    def __init__(self):
        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.sock.listen(5)
        self.sock.settimeout(0.2)
        self.stop = False
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while not self.stop:
            try:
                conn, _ = self.sock.accept()
                conn.close()
            except socket.timeout:
                continue
            except OSError:
                return

    def close(self):
        self.stop = True
        self.sock.close()


# ------------------------------------------------------------- test base
class GuardianTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.alerts = []
        self.servers = []

    def tearDown(self):
        for s in self.servers:
            try:
                s.shutdown()
                s.server_close()
            except Exception:
                pass
        self.tmp.cleanup()

    def make_guardian(self, checks, mode="shadow", notify_fn=None, **kw):
        if notify_fn is None:
            def notify_fn(msg, title=None, priority="default", tags=None):
                self.alerts.append((priority, title, msg))
                return True  # real notify() returns a bool; fakes must too
        return Guardian(base_dir=str(self.dir), mode=mode, checks=checks,
                        notify_fn=notify_fn, **kw)

    def ollama_check(self, port, **over):
        c = {"name": "ollama", "kind": "ollama",
             "url": f"http://127.0.0.1:{port}",
             "timeout_seconds": 2,
             "tier0": [sys.executable, "-c",
                       "import pathlib; pathlib.Path(%r).write_text('x')"
                       % str(self.dir / "recovered-ollama")],
             "tier0_verify": "ollama", "tier0_wait_seconds": 0}
        c.update(over)
        return c

    def webui_check(self, port, **over):
        c = {"name": "open-webui", "kind": "webui",
             "url": f"http://127.0.0.1:{port}",
             "timeout_seconds": 2,
             "tier0": [sys.executable, "-c", "pass"],
             "tier0_verify": "webui_ready", "tier0_wait_seconds": 0}
        c.update(over)
        return c

    def read_log(self, name="guardian.jsonl"):
        p = self.dir / name
        if not p.exists():
            return []
        lines = p.read_text().splitlines()
        return [json.loads(line) for line in lines if line.strip()]


# ------------------------------------------------------------- probe tests
class ProbeTests(GuardianTestCase):
    def test_ollama_pass_and_fail_modes(self):
        srv, port = make_server({
            "/": (200, "Ollama is running", "text/plain"),
            "/api/tags": (200, '{"models": [{"name": "llama3.1:8b"}]}',
                          "application/json"),
        })
        self.servers.append(srv)
        ok, detail = probe_mod.probe_ollama(
            {"url": f"http://127.0.0.1:{port}", "timeout_seconds": 2})
        self.assertTrue(ok)
        self.assertIn("1 model", detail)

        srv2, port2 = make_server({"/": (200, "something else", "text/plain")})
        self.servers.append(srv2)
        ok, _ = probe_mod.probe_ollama(
            {"url": f"http://127.0.0.1:{port2}", "timeout_seconds": 2})
        self.assertFalse(ok)

        srv3, port3 = make_server({
            "/": (200, "Ollama is running", "text/plain"),
            "/api/tags": (200, '{"models": "not-a-list"}', "application/json"),
        })
        self.servers.append(srv3)
        ok, _ = probe_mod.probe_ollama(
            {"url": f"http://127.0.0.1:{port3}", "timeout_seconds": 2})
        self.assertFalse(ok)

    def test_webui_health_vs_ready(self):
        srv, port = make_server({
            "/health": (200, '{"status": true}', "application/json"),
            "/ready": (503, "not ready", "text/plain"),
        })
        self.servers.append(srv)
        check = {"url": f"http://127.0.0.1:{port}", "timeout_seconds": 2}
        # /health passes (200 + status true) while /ready is 503: this is
        # exactly why recovery verification must use /ready, not /health.
        ok, _ = probe_mod.probe_webui(check)
        self.assertTrue(ok)
        ok, _ = probe_mod.probe_webui_ready(check)
        self.assertFalse(ok)

        srv2, port2 = make_server({
            "/health": (200, '{"status": false}', "application/json"),
        })
        self.servers.append(srv2)
        ok, _ = probe_mod.probe_webui(
            {"url": f"http://127.0.0.1:{port2}", "timeout_seconds": 2})
        self.assertFalse(ok)

    def test_http_edge_4xx_alive_5xx_dead(self):
        for status, expect_ok in ((404, True), (401, True), (403, True),
                                  (502, False), (503, False), (500, False)):
            srv, port = make_server({"/mcp": (status, "x", "text/plain")})
            self.servers.append(srv)
            ok, _ = probe_mod.probe_http_edge(
                {"url": f"http://127.0.0.1:{port}/mcp",
                 "timeout_seconds": 2, "expect_status": None})
            self.assertEqual(ok, expect_ok, f"HTTP {status}")
        # Connection refused = dead chain.
        ok, _ = probe_mod.probe_http_edge(
            {"url": f"http://127.0.0.1:{free_port()}/mcp",
             "timeout_seconds": 2, "expect_status": None})
        self.assertFalse(ok)
        # expect_status: observed healthy status must match exactly.
        srv, port = make_server({"/mcp": (404, "x", "text/plain")})
        self.servers.append(srv)
        ok, _ = probe_mod.probe_http_edge(
            {"url": f"http://127.0.0.1:{port}/mcp",
             "timeout_seconds": 2, "expect_status": 404})
        self.assertTrue(ok)
        ok, _ = probe_mod.probe_http_edge(
            {"url": f"http://127.0.0.1:{port}/mcp",
             "timeout_seconds": 2, "expect_status": 200})
        self.assertFalse(ok)
        # Empty URL = not configured, returns None (skipped, not failed).
        ok, detail = probe_mod.probe_http_edge(
            {"url": "", "timeout_seconds": 2, "expect_status": None})
        self.assertIsNone(ok)
        self.assertIn("not configured", detail)

    def test_tcp_probe(self):
        listener = TcpListener()
        ok, _ = probe_mod.probe_tcp(
            {"host": "127.0.0.1", "port": listener.port, "timeout_seconds": 2})
        self.assertTrue(ok)
        listener.close()
        time.sleep(0.3)
        ok, _ = probe_mod.probe_tcp(
            {"host": "127.0.0.1", "port": listener.port, "timeout_seconds": 2})
        self.assertFalse(ok)

    def test_backup_marker(self):
        marker = self.dir / "backup-ok.marker"
        marker.write_text("2026-12-07T00:00:00")
        ok, _ = probe_mod.probe_backup_marker(
            {"max_age_seconds": 26 * 3600}, str(marker))
        self.assertTrue(ok)
        # Stale: max age 0 forces failure.
        ok, _ = probe_mod.probe_backup_marker(
            {"max_age_seconds": 0}, str(marker))
        self.assertFalse(ok)
        # Missing file = unknown (None), not a failure.
        ok, _ = probe_mod.probe_backup_marker(
            {"max_age_seconds": 3600}, str(self.dir / "nope.marker"))
        self.assertIsNone(ok)


# ----------------------------------------------------------- guardian tests
class ShadowTests(GuardianTestCase):
    def test_shadow_logs_would_recover_and_executes_nothing(self):
        # Ollama down (nothing listening). Recovery command would write a
        # marker file if it ran — in shadow it must never run.
        port = free_port()
        g = self.make_guardian([self.ollama_check(port)], mode="shadow")
        g.interval = 0.05
        g.tick()
        g.tick()  # 2nd consecutive failure -> incident -> WOULD_RECOVER
        events = self.read_log()
        kinds = [e["event"] for e in events]
        self.assertIn("INCIDENT", kinds)
        self.assertIn("WOULD_RECOVER", kinds)
        wr = [e for e in events if e["event"] == "WOULD_RECOVER"][0]
        self.assertEqual(wr["mode"], "shadow")
        self.assertEqual(wr["verdict"], "unreviewed")
        # The exact Tier 0 command is logged (here the test's marker
        # command, not schtasks — the point is the real argv is recorded).
        self.assertIn("recovered-ollama", wr["action"])
        self.assertFalse((self.dir / "recovered-ollama").exists(),
                         "shadow must never execute the recovery command")
        # One alert per incident (dedupe).
        downs = [a for a in self.alerts if a[0] == "high"]
        self.assertEqual(len(downs), 1)

    def test_self_recovery_logs_one_closing_verdict(self):
        port = free_port()
        g = self.make_guardian([self.ollama_check(port)], mode="shadow")
        g.tick()
        g.tick()  # incident
        # Service comes back on its own: start a fake Ollama now.
        srv, live_port = make_server({
            "/": (200, "Ollama is running", "text/plain"),
            "/api/tags": (200, '{"models": [{"name": "x"}]}',
                          "application/json"),
        })
        self.servers.append(srv)
        # Point the check at the live server and tick twice (close needs 2).
        g.checks[0]["url"] = f"http://127.0.0.1:{live_port}"
        g.tick()
        g.tick()
        events = self.read_log()
        kinds = [e["event"] for e in events]
        # v1.1: 2-verdict scheme — no FALSE_POSITIVE / SELF_RECOVERED
        # split; one closing RECOVERED row with without_action=True.
        self.assertNotIn("FALSE_POSITIVE", kinds)
        self.assertNotIn("SELF_RECOVERED_WHILE_PARKED", kinds)
        self.assertEqual(kinds.count("RECOVERED"), 1)
        rec = [e for e in events if e["event"] == "RECOVERED"][0]
        self.assertTrue(rec["without_action"])
        self.assertFalse(rec["while_parked"])

    def test_ten_ticks_one_incident_one_would_recover_one_verdict(self):
        # §5.3 regression: verdicts are logged on state transitions,
        # not per tick — 10 ticks inside one incident must produce
        # exactly 1 WOULD_RECOVER row and exactly 1 closing verdict.
        port = free_port()
        g = self.make_guardian([self.ollama_check(port)], mode="shadow")
        for _ in range(10):
            g.tick()
        events = self.read_log()
        self.assertEqual(
            sum(1 for e in events if e["event"] == "WOULD_RECOVER"), 1)
        self.assertEqual(
            sum(1 for e in events if e["event"] == "INCIDENT"), 1)
        self.assertEqual(
            sum(1 for e in events if e["event"] == "RECOVERED"), 0)
        srv, live_port = make_server({
            "/": (200, "Ollama is running", "text/plain"),
            "/api/tags": (200, '{"models": [{"name": "x"}]}',
                          "application/json"),
        })
        self.servers.append(srv)
        g.checks[0]["url"] = f"http://127.0.0.1:{live_port}"
        g.tick()
        g.tick()
        events = self.read_log()
        self.assertEqual(
            sum(1 for e in events if e["event"] == "WOULD_RECOVER"), 1)
        self.assertEqual(
            sum(1 for e in events if e["event"] == "RECOVERED"), 1)


class BreakerTests(GuardianTestCase):
    def test_live_recovery_verifies_then_parks_after_3_failures(self):
        # Ollama down; Tier 0 command "succeeds" (exit 0) but the service
        # stays down, so verification fails — that counts as a failed
        # recovery (exit 0 alone is not success).
        port = free_port()
        check = self.ollama_check(port)
        check["tier0"] = [sys.executable, "-c", "pass"]  # exits 0, fixes nothing
        check["tier0_wait_seconds"] = 0
        g = self.make_guardian([check], mode="live-tier0")
        # Shorten the backoff ladder for the test via the module constant.
        import guardian.guardian as gg
        orig = gg.BACKOFF_LADDER
        gg.BACKOFF_LADDER = (0, 0, 0, 0)
        try:
            for _ in range(10):
                g.tick()
                # Force the backoff deadline to pass immediately.
                for mem in g._mem.values():
                    mem["next_attempt_at"] = 0.0
            events = self.read_log()
            kinds = [e["event"] for e in events]
            self.assertIn("RECOVERY_FAILED", kinds)
            self.assertIn("BREAKER_OPEN", kinds)
            self.assertEqual(g.state["ollama"]["state"], "PARKED")
            # Breaker open: further ticks skip the probe (no new incidents).
            n_before = len(events)
            g.tick()
            g.tick()
            self.assertEqual(len(self.read_log()), n_before)
        finally:
            gg.BACKOFF_LADDER = orig

    def test_exit_zero_but_down_counts_as_failed_recovery(self):
        # Sneak path (§5.4): the Tier 0 command exits 0 but the
        # service stays down — verification fails, so it must count
        # as a FAILED recovery, never as success.
        port = free_port()
        check = self.ollama_check(port)
        check["tier0"] = [sys.executable, "-c", "pass"]  # exits 0, fixes nothing
        check["tier0_wait_seconds"] = 0
        g = self.make_guardian([check], mode="live-tier0")
        g.tick()
        g.tick()  # incident -> recovery attempted in the same tick
        self.assertEqual(g.state["ollama"]["state"], "FIRING")
        self.assertEqual(g._mem["ollama"]["failed_attempts"], 1)
        events = self.read_log()
        kinds = [e["event"] for e in events]
        self.assertIn("RECOVERY_FAILED", kinds)
        self.assertNotIn("RECOVERY_DONE", kinds)
        self.assertNotIn("RECOVERED", kinds)

    def test_daily_cap_stops_recovery_and_escalates(self):
        port = free_port()
        check = self.ollama_check(port)
        check["tier0"] = [sys.executable, "-c", "pass"]
        check["tier0_wait_seconds"] = 0
        g = self.make_guardian([check], mode="live-tier0")
        g.state["ollama"]["recoveries_24h"] = 3  # already at the cap
        g.tick()
        g.tick()  # incident, then 24 h-cap path
        events = self.read_log()
        self.assertIn("DAILY_CAP", [e["event"] for e in events])
        self.assertEqual(g.state["ollama"]["state"], "PARKED")
        self.assertTrue(any(a[0] == "max" for a in self.alerts))


class SplitStackTests(GuardianTestCase):
    def test_webui_not_restarted_when_ollama_is_down(self):
        # Both Ollama and WebUI down in the same cycle: the WebUI check
        # must log SPLIT_STACK and never attempt a WebUI recovery.
        o_port, w_port = free_port(), free_port()
        checks = [self.ollama_check(o_port),
                  self.webui_check(w_port)]
        g = self.make_guardian(checks, mode="live-tier0")
        g.tick()
        g.tick()
        events = self.read_log()
        kinds = [e["event"] for e in events]
        self.assertIn("SPLIT_STACK", kinds)
        # No WebUI recovery was started.
        self.assertFalse(any(e["event"] == "RECOVERY_START"
                             and e.get("check") == "open-webui"
                             for e in events))
        # Ollama DID get a recovery attempt (live mode).
        self.assertTrue(any(e["event"] == "RECOVERY_START"
                            and e.get("check") == "ollama"
                            for e in events))


class StateTests(GuardianTestCase):
    def test_corrupt_state_is_quarantined_and_fresh(self):
        state_path = self.dir / "guardian_state.json"
        good = {"ollama": state_mod.blank_check_state()}
        good["ollama"]["recoveries_24h"] = 2
        state_path.write_text(json.dumps(good))
        (self.dir / "guardian_state.json.bak").write_text(json.dumps(good))
        state_path.write_text("{not valid json!!!")
        notes = []
        state = state_mod.load_state(
            str(state_path), ["ollama"],
            on_corrupt=lambda c: notes.append(c))
        # v1.1: quarantine-only — the .bak is NOT restored; fresh state.
        self.assertEqual(state["ollama"]["recoveries_24h"], 0)
        self.assertEqual(state["ollama"]["state"], "HEALTHY")
        self.assertEqual(len(notes), 1)
        self.assertIn("corrupt", notes[0])
        quarantined = list(self.dir.glob("guardian_state.json.corrupt-*.json"))
        self.assertEqual(len(quarantined), 1)

    def test_save_only_on_change(self):
        state_path = str(self.dir / "s.json")
        state = {"ollama": state_mod.blank_check_state()}
        snap = state_mod.save_state(state_path, state, None)
        mtime1 = os.path.getmtime(state_path)
        time.sleep(0.05)
        snap2 = state_mod.save_state(state_path, state, snap)
        self.assertEqual(os.path.getmtime(state_path), mtime1)
        state["ollama"]["consecutive_failures"] = 1
        state_mod.save_state(state_path, state, snap2)
        self.assertGreater(os.path.getmtime(state_path), mtime1)

    def test_far_future_cooldown_is_trusted(self):
        from datetime import datetime, timedelta, timezone
        state_path = str(self.dir / "s.json")
        st = state_mod.blank_check_state()
        st["state"] = "PARKED"
        st["cooldown_until"] = (datetime.now(timezone.utc)
                                + timedelta(hours=5)).isoformat()
        (Path(state_path)).write_text(json.dumps({"ollama": st}))
        state = state_mod.load_state(state_path, ["ollama"])
        # v1.1: no clamp — a far-future cooldown parks the check until
        # it passes (the safe direction); manual_reset is the escape.
        self.assertEqual(state["ollama"]["state"], "PARKED")
        self.assertIsNotNone(state["ollama"]["cooldown_until"])

    def test_heartbeat_is_written_each_tick(self):
        port = free_port()
        g = self.make_guardian([self.ollama_check(port)], mode="shadow")
        g.tick()
        hb = json.loads((self.dir / "guardian_heartbeat.json").read_text())
        self.assertIn("wall_ts", hb)
        self.assertLess(time.time() - hb["wall_ts"], 5)


class KillSwitchTests(GuardianTestCase):
    def test_mode_off_does_nothing(self):
        port = free_port()
        g = self.make_guardian([self.ollama_check(port)], mode="off")
        self.assertEqual(g.tick(), {})
        self.assertFalse((self.dir / "guardian.jsonl").exists())


# ------------------------------------------- state machine tests (v1.1)
class TransitionTourTests(GuardianTestCase):
    def test_transition_tour_every_arrow_once(self):
        # §5.4 transition tour: every TRANSITIONS arrow taken at least
        # once, state asserted after each step.
        from guardian.guardian import TRANSITIONS
        port = free_port()
        g = self.make_guardian([self.ollama_check(port)], mode="shadow")
        taken = set()

        def go(event, expect):
            took = g.transition("ollama", event)
            self.assertIsNotNone(took, "no edge for %s" % event)
            taken.add((took[0], event))
            self.assertEqual(g.state["ollama"]["state"], expect)

        go("PROBE_OK", "HEALTHY")       # HEALTHY self-loop
        go("PROBE_FAIL", "PENDING")
        go("PROBE_OK", "HEALTHY")
        go("PROBE_FAIL", "PENDING")
        go("PROBE_FAIL", "FIRING")
        go("PROBE_FAIL", "FIRING")      # self-loop, stays FIRING
        go("PROBE_OK", "VERIFYING")
        go("PROBE_FAIL", "FIRING")      # relapse while settling
        go("RECOVER_START", "RECOVERING")
        go("RECOVER_ABORT", "FIRING")
        go("RECOVER_START", "RECOVERING")
        go("VERIFY_FAIL", "FIRING")
        go("RECOVER_START", "RECOVERING")
        go("VERIFY_OK", "VERIFYING")
        go("PROBE_OK", "HEALTHY")
        go("PROBE_FAIL", "PENDING")
        go("PROBE_FAIL", "FIRING")
        go("BREAKER_TRIP", "PARKED")
        go("HALF_OPEN_FAIL", "PARKED")
        go("HALF_OPEN_OK", "VERIFYING")
        go("PROBE_OK", "HEALTHY")
        go("PROBE_FAIL", "PENDING")
        go("PROBE_FAIL", "FIRING")
        go("CAP_REACHED", "PARKED")
        go("MANUAL_RESET", "HEALTHY")
        go("PROBE_FAIL", "PENDING")
        go("PROBE_FAIL", "FIRING")
        go("MANUAL_RESET", "HEALTHY")
        go("PROBE_FAIL", "PENDING")
        go("PROBE_FAIL", "FIRING")
        go("RECOVER_START", "RECOVERING")
        go("BREAKER_TRIP", "PARKED")
        go("MANUAL_RESET", "HEALTHY")
        self.assertEqual(taken, set(TRANSITIONS),
                         "tour missed arrows: %s"
                         % (set(TRANSITIONS) - taken,))


class SneakPathTests(GuardianTestCase):
    def test_illegal_transitions_are_refused(self):
        port = free_port()
        g = self.make_guardian([self.ollama_check(port)], mode="shadow")
        illegal = {
            "PARKED": ("PROBE_OK", "PROBE_FAIL", "RECOVER_START", "VERIFY_OK"),
            "RECOVERING": ("PROBE_OK", "PROBE_FAIL", "CAP_REACHED",
                           "HALF_OPEN_OK"),
            "HEALTHY": ("VERIFY_OK", "VERIFY_FAIL", "MANUAL_RESET",
                        "BREAKER_TRIP", "RECOVER_START"),
            "VERIFYING": ("RECOVER_START", "VERIFY_OK", "MANUAL_RESET",
                          "BREAKER_TRIP"),
            "FIRING": ("VERIFY_OK", "VERIFY_FAIL", "HALF_OPEN_OK",
                       "HALF_OPEN_FAIL"),
            "PENDING": ("RECOVER_START", "VERIFY_OK", "BREAKER_TRIP",
                        "MANUAL_RESET"),
        }
        for state, events in illegal.items():
            g.state["ollama"]["state"] = state
            for event in events:
                self.assertIsNone(g.transition("ollama", event),
                                  "%s + %s must be refused" % (state, event))
                self.assertEqual(g.state["ollama"]["state"], state)

    def _live_ollama_server(self):
        srv, live_port = make_server({
            "/": (200, "Ollama is running", "text/plain"),
            "/api/tags": (200, '{"models": [{"name": "x"}]}',
                          "application/json"),
        })
        self.servers.append(srv)
        return live_port

    def test_probe_success_while_parked_does_not_unpark(self):
        # Sneak path (§5.4): a probe success arriving while PARKED
        # (cooldown still running) must not silently un-park.
        from datetime import datetime, timedelta, timezone
        live_port = self._live_ollama_server()
        g = self.make_guardian([self.ollama_check(live_port)], mode="shadow")
        st = g.state["ollama"]
        st["state"] = "PARKED"
        st["cooldown_until"] = (datetime.now(timezone.utc)
                                + timedelta(hours=1)).isoformat()
        g.tick()
        self.assertEqual(g.state["ollama"]["state"], "PARKED")
        events = self.read_log()
        self.assertFalse(any(e["event"] == "RECOVERED" for e in events))
        self.assertFalse(any(e["event"] == "PROBE" for e in events))

    def test_half_open_success_settles_then_closes(self):
        # Cooldown expired: the single half-open probe succeeds, so the
        # check settles (VERIFYING) and only then closes — with
        # while_parked=True on the closing verdict.
        from datetime import datetime, timedelta, timezone
        live_port = self._live_ollama_server()
        g = self.make_guardian([self.ollama_check(live_port)], mode="shadow")
        st = g.state["ollama"]
        st["state"] = "PARKED"
        st["cooldown_until"] = (datetime.now(timezone.utc)
                                - timedelta(seconds=1)).isoformat()
        st["incident_id"] = "ollama@test"
        st["incident_since"] = (datetime.now(timezone.utc)
                                - timedelta(minutes=5)).isoformat()
        g.tick()
        self.assertEqual(g.state["ollama"]["state"], "VERIFYING")
        g.tick()
        self.assertEqual(g.state["ollama"]["state"], "HEALTHY")
        rec = [e for e in self.read_log() if e["event"] == "RECOVERED"]
        self.assertEqual(len(rec), 1)
        self.assertTrue(rec[0]["while_parked"])


class ReminderTests(GuardianTestCase):
    def _two_hours_ago_iso(self):
        from datetime import datetime, timedelta, timezone
        return (datetime.now(timezone.utc)
                - timedelta(hours=2)).isoformat()

    def test_still_open_reminder_once_per_hour_while_firing(self):
        port = free_port()
        g = self.make_guardian([self.ollama_check(port)], mode="shadow")
        g.tick()
        g.tick()  # incident
        st = g.state["ollama"]
        st["incident_since"] = self._two_hours_ago_iso()
        st["last_reminder_at"] = None
        g.tick()
        events = self.read_log()
        self.assertEqual(
            sum(1 for e in events if e["event"] == "STILL_OPEN"), 1)
        g.tick()
        events = self.read_log()
        self.assertEqual(
            sum(1 for e in events if e["event"] == "STILL_OPEN"), 1)

    def test_still_open_reminder_while_parked(self):
        from datetime import datetime, timedelta, timezone
        port = free_port()
        g = self.make_guardian([self.ollama_check(port)], mode="shadow")
        st = g.state["ollama"]
        st["state"] = "PARKED"
        st["cooldown_until"] = (datetime.now(timezone.utc)
                                + timedelta(hours=1)).isoformat()
        st["incident_since"] = self._two_hours_ago_iso()
        st["last_reminder_at"] = None
        g.tick()
        events = self.read_log()
        self.assertEqual(
            sum(1 for e in events if e["event"] == "STILL_OPEN"), 1)
        g.tick()
        events = self.read_log()
        self.assertEqual(
            sum(1 for e in events if e["event"] == "STILL_OPEN"), 1)


class NotifyFailureTests(GuardianTestCase):
    """Round 6 (a): failed ntfy sends leave a NOTIFY_FAILED row, and
    the hourly STILL_OPEN reminder re-attempts the alert."""

    @staticmethod
    def _two_hours_ago_iso():
        from datetime import datetime, timedelta, timezone
        return (datetime.now(timezone.utc)
                - timedelta(hours=2)).isoformat()

    def _failing_notify(self):
        def failing(msg, title=None, priority="default", tags=None):
            self.alerts.append((priority, title, msg))
            return False  # ntfy unreachable
        return failing

    def test_failed_send_logs_notify_failed(self):
        port = free_port()
        g = self.make_guardian([self.ollama_check(port)], mode="shadow",
                                notify_fn=self._failing_notify())
        g.tick()
        g.tick()  # incident -> down alert fails to send
        rows = [e for e in self.read_log()
                if e["event"] == "NOTIFY_FAILED"]
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["check"], "ollama")
        self.assertEqual(row["priority"], "high")
        # Never the topic, never the message body.
        self.assertNotIn("topic", row)
        self.assertNotIn("message", row)
        self.assertNotIn("is down", json.dumps(row))

    def test_successful_send_logs_no_notify_failed(self):
        port = free_port()
        g = self.make_guardian([self.ollama_check(port)], mode="shadow")
        g.tick()
        g.tick()  # incident, alert sends fine
        self.assertEqual(
            sum(1 for e in self.read_log()
                if e["event"] == "NOTIFY_FAILED"), 0)

    def test_still_open_reattempts_alert_once_per_hour(self):
        port = free_port()
        g = self.make_guardian([self.ollama_check(port)], mode="shadow")
        g.tick()
        g.tick()  # incident: 1 high-priority down alert
        self.assertEqual(len([a for a in self.alerts if a[0] == "high"]), 1)
        st = g.state["ollama"]
        st["incident_since"] = self._two_hours_ago_iso()
        st["last_reminder_at"] = None
        g.tick()  # first reminder: STILL_OPEN + 1 re-attempt alert
        events = self.read_log()
        self.assertEqual(
            sum(1 for e in events if e["event"] == "STILL_OPEN"), 1)
        highs = [a for a in self.alerts if a[0] == "high"]
        self.assertEqual(len(highs), 2)
        self.assertIn("still down", highs[1][2])
        g.tick()  # within the hour: no second reminder, no re-attempt
        events = self.read_log()
        self.assertEqual(
            sum(1 for e in events if e["event"] == "STILL_OPEN"), 1)
        self.assertEqual(len([a for a in self.alerts if a[0] == "high"]), 2)

    def test_still_open_reattempt_failure_logs_notify_failed(self):
        port = free_port()
        g = self.make_guardian([self.ollama_check(port)], mode="shadow",
                                notify_fn=self._failing_notify())
        g.tick()
        g.tick()  # incident; down alert fails -> NOTIFY_FAILED #1
        st = g.state["ollama"]
        st["incident_since"] = self._two_hours_ago_iso()
        st["last_reminder_at"] = None
        g.tick()  # reminder fires; re-attempt fails -> NOTIFY_FAILED #2
        events = self.read_log()
        self.assertEqual(
            sum(1 for e in events if e["event"] == "STILL_OPEN"), 1)
        failed = [e for e in events if e["event"] == "NOTIFY_FAILED"]
        self.assertEqual(len(failed), 2)
        self.assertTrue(all(e["check"] == "ollama" for e in failed))

    def test_still_open_reattempt_while_parked_has_no_detail(self):
        # PARKED branch: no probe ran this tick, so the re-attempt
        # message carries no fresh detail — but it still re-attempts.
        from datetime import datetime, timedelta, timezone
        port = free_port()
        g = self.make_guardian([self.ollama_check(port)], mode="shadow")
        st = g.state["ollama"]
        st["state"] = "PARKED"
        st["cooldown_until"] = (datetime.now(timezone.utc)
                                + timedelta(hours=1)).isoformat()
        st["incident_since"] = self._two_hours_ago_iso()
        st["last_reminder_at"] = None
        g.tick()
        events = self.read_log()
        self.assertEqual(
            sum(1 for e in events if e["event"] == "STILL_OPEN"), 1)
        highs = [a for a in self.alerts if a[0] == "high"]
        self.assertEqual(len(highs), 1)
        self.assertIn("still down (incident open since", highs[0][2])


class WatchdogTests(GuardianTestCase):
    """Round 6 (b): heartbeat-stale-alone alerts (once per hour,
    once until fresh) and never restarts; restart still needs both
    signals bad."""

    def setUp(self):
        super().setUp()
        self.hb_path = self.dir / "guardian_heartbeat.json"
        self.state_path = self.dir / "watchdog_state.json"

    def write_heartbeat(self, age_seconds):
        self.hb_path.write_text(json.dumps({
            "wall_ts": time.time() - age_seconds,
            "last_check": "tick",
            "updated_utc": "2026-12-07T00:00:00+00:00"}))

    def run_watchdog(self, url, start_command="", verify_seconds=None):
        argv = ["--heartbeat", str(self.hb_path), "--url", url,
                "--ntfy-topic", "test-topic",
                "--state-file", str(self.state_path)]
        if start_command:
            argv += ["--start-command", start_command]
        with mock.patch.object(watchdog_once, "ntfy_notify") as mock_notify, \
                mock.patch.object(watchdog_once.subprocess,
                                  "run") as mock_run, \
                mock.patch.object(watchdog_once, "START_VERIFY_SECONDS",
                                  verify_seconds if verify_seconds is not None
                                  else watchdog_once.START_VERIFY_SECONDS):
            rc = watchdog_once.main(argv)
        return rc, mock_notify, mock_run

    def _sleeper_command(self, pidfile, serve_port=0):
        """A long-running start command: writes its own pid, then
        sleeps. `exec` so the shell's pid IS the python pid (no
        wrapper process left to orphan). Mirrors the real chain's
        foreground server, minus PowerShell (no pwsh on the VM).
        With serve_port set, it also serves HTTP 200 on that port
        in a thread — the page the watchdog's poll waits for — so
        the success-path test starts with the page genuinely down
        and watches it come up after launch."""
        script = self.dir / "sleeper.py"
        script.write_text(
            "import os, sys, threading, time\n"
            "from http.server import BaseHTTPRequestHandler, "
            "ThreadingHTTPServer\n"
            "port = int(sys.argv[2]) if len(sys.argv) > 2 else 0\n"
            "if port:\n"
            "    class H(BaseHTTPRequestHandler):\n"
            "        def do_GET(self):\n"
            "            self.send_response(200)\n"
            "            self.send_header('Content-Length', '2')\n"
            "            self.end_headers()\n"
            "            self.wfile.write(b'ok')\n"
            "        def log_message(self, *a):\n"
            "            pass\n"
            "    threading.Thread(target=ThreadingHTTPServer(\n"
            "        ('127.0.0.1', port), H).serve_forever,\n"
            "        daemon=True).start()\n"
            "open(sys.argv[1], 'w').write(str(os.getpid()))\n"
            "time.sleep(120)\n")
        cmd = "exec %s %s %s" % (sys.executable, script, pidfile)
        if serve_port:
            cmd += " %d" % serve_port
        return cmd

    def _wait_pidfile(self, pidfile, timeout=5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                return int(pidfile.read_text().strip())
            except (OSError, ValueError):
                time.sleep(0.1)
        self.fail(f"pidfile {pidfile} never appeared")

    @staticmethod
    def _pid_alive(pid):
        # A zombie is dead, not alive: os.kill(pid, 0) still
        # succeeds for it, so check /proc state first. The killed
        # launcher becomes a zombie child of the test process until
        # its Popen object is reaped (CPython only reaps it when
        # the next Popen is created or the process exits), so
        # without this the failure-path tests flake: the killed
        # launcher's zombie can linger past the poll window even
        # though nothing is actually still running.
        try:
            with open(f"/proc/{pid}/stat", "r") as f:
                state = f.read().rsplit(") ", 1)[1].split()[0]
            return state != "Z"
        except FileNotFoundError:
            return False
        except (OSError, ValueError, IndexError):
            pass  # /proc unavailable (non-Linux): fall back below
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True

    def _kill_pid(self, pid):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    def test_stale_heartbeat_page_up_alerts_without_restart(self):
        srv, port = make_server({"/": (200, "ok", "text/plain")})
        self.servers.append(srv)
        self.write_heartbeat(age_seconds=1000)
        rc, notify, run = self.run_watchdog(
            f"http://127.0.0.1:{port}/", start_command="echo SHOULD-NOT-RUN")
        self.assertEqual(rc, 0)
        self.assertEqual(notify.call_count, 1)
        self.assertEqual(notify.call_args.kwargs["priority"], "high")
        self.assertIn("no restart", notify.call_args.args[2])
        run.assert_not_called()
        # Rate-limit state was recorded.
        state = json.loads(self.state_path.read_text())
        self.assertIn("last_stale_alert_ts", state)

    def test_stale_alert_rate_limited_once_per_hour(self):
        srv, port = make_server({"/": (200, "ok", "text/plain")})
        self.servers.append(srv)
        self.write_heartbeat(age_seconds=1000)
        url = f"http://127.0.0.1:{port}/"
        rc1, notify1, run1 = self.run_watchdog(url, "echo SHOULD-NOT-RUN")
        rc2, notify2, run2 = self.run_watchdog(url, "echo SHOULD-NOT-RUN")
        self.assertEqual((rc1, rc2), (0, 0))
        self.assertEqual(notify1.call_count, 1)
        self.assertEqual(notify2.call_count, 0)  # same hour: silent
        run1.assert_not_called()
        run2.assert_not_called()

    def test_stale_alert_fires_again_after_an_hour(self):
        srv, port = make_server({"/": (200, "ok", "text/plain")})
        self.servers.append(srv)
        self.write_heartbeat(age_seconds=1000)
        self.state_path.write_text(json.dumps(
            {"last_stale_alert_ts": time.time() - 3700}))
        rc, notify, run = self.run_watchdog(
            f"http://127.0.0.1:{port}/", start_command="echo SHOULD-NOT-RUN")
        self.assertEqual(rc, 0)
        self.assertEqual(notify.call_count, 1)
        run.assert_not_called()

    def test_fresh_heartbeat_resets_suppression(self):
        srv, port = make_server({"/": (200, "ok", "text/plain")})
        self.servers.append(srv)
        url = f"http://127.0.0.1:{port}/"
        self.write_heartbeat(age_seconds=1000)
        _, notify, _ = self.run_watchdog(url)
        self.assertEqual(notify.call_count, 1)
        self.write_heartbeat(age_seconds=0)  # fresh again: both good
        rc, notify, run = self.run_watchdog(url)
        self.assertEqual(rc, 0)
        self.assertEqual(notify.call_count, 0)
        run.assert_not_called()
        self.assertNotIn("last_stale_alert_ts",
                         json.loads(self.state_path.read_text()))
        self.write_heartbeat(age_seconds=1000)  # stale again, new episode
        rc, notify, run = self.run_watchdog(url)
        self.assertEqual(rc, 0)
        self.assertEqual(notify.call_count, 1)  # immediate, not after an hour
        run.assert_not_called()

    def test_both_bad_restart_page_down_returns_1(self):
        # Round 7: the watchdog now returns 1 only when the page
        # never comes up (start command exits at once, dead port).
        # It must NOT wait out the full 30 s verify window.
        self.write_heartbeat(age_seconds=1000)
        start = time.monotonic()
        rc, notify, run = self.run_watchdog(
            f"http://127.0.0.1:{free_port()}/",
            start_command=f"{sys.executable} -c \"import sys; sys.exit(78)\"")
        self.assertLess(time.monotonic() - start, 10)
        self.assertEqual(rc, 1)
        self.assertEqual(notify.call_count, 1)
        self.assertEqual(notify.call_args.kwargs["priority"], "max")

    def test_both_bad_restart_page_up_returns_0_fast_and_server_survives(self):
        # Round 7 (fire-and-verify success path): the page is down
        # at the first check, the launched process brings it up, so
        # the watchdog returns 0 promptly and the launched server
        # is still alive — and still answering — after it exits
        # (no proc.wait() on success).
        port = free_port()
        self.write_heartbeat(age_seconds=1000)
        pidfile = self.dir / "sleeper.pid"
        start = time.monotonic()
        rc, notify, run = self.run_watchdog(
            f"http://127.0.0.1:{port}/",
            start_command=self._sleeper_command(pidfile, serve_port=port))
        elapsed = time.monotonic() - start
        self.assertEqual(rc, 0)
        self.assertLess(elapsed, 10)
        self.assertEqual(notify.call_count, 1)
        self.assertEqual(notify.call_args.kwargs["priority"], "max")
        pid = self._wait_pidfile(pidfile)
        try:
            self.assertTrue(self._pid_alive(pid),
                            "launched server died with the watchdog")
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
        finally:
            self._kill_pid(pid)

    def test_both_bad_restart_page_down_returns_1_and_kills_launcher(self):
        # Round 7 (fire-and-verify failure path): the page never
        # comes up, so the watchdog returns 1 within the verify
        # window and the launched process is dead afterwards — no
        # orphan left behind.
        self.write_heartbeat(age_seconds=1000)
        pidfile = self.dir / "sleeper.pid"
        start = time.monotonic()
        rc, notify, run = self.run_watchdog(
            f"http://127.0.0.1:{free_port()}/",
            start_command=self._sleeper_command(pidfile),
            verify_seconds=3)
        elapsed = time.monotonic() - start
        self.assertEqual(rc, 1)
        self.assertEqual(notify.call_count, 1)
        self.assertLess(elapsed, 10)
        self.assertGreaterEqual(elapsed, 2)  # it really polled, not instant
        pid = self._wait_pidfile(pidfile)
        deadline = time.monotonic() + 5
        while self._pid_alive(pid) and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertFalse(self._pid_alive(pid),
                         "failed start left an orphaned launcher")

    def test_both_bad_restart_page_404_returns_1_and_kills_launcher(self):
        # Round 8 (poll-threshold regression): a fake server answering
        # 404 on GET / during the both-bad restart path must NOT count
        # as a successful restart — the poll requires exactly 200,
        # same as the gate. It would pass today via the HTTPError
        # path (urlopen raises for 4xx), but this pins the intent so
        # a later refactor can't silently turn a 404 (e.g. a squatter
        # on the port) into a successful restart.
        srv, port = make_server({"/": (404, b"Not Found", "text/plain")})
        self.servers.append(srv)
        self.write_heartbeat(age_seconds=1000)
        pidfile = self.dir / "sleeper.pid"
        start = time.monotonic()
        rc, notify, run = self.run_watchdog(
            f"http://127.0.0.1:{port}/",
            start_command=self._sleeper_command(pidfile),
            verify_seconds=3)
        elapsed = time.monotonic() - start
        self.assertEqual(rc, 1)
        self.assertEqual(notify.call_count, 1)
        self.assertLess(elapsed, 10)
        self.assertGreaterEqual(elapsed, 2)  # it really polled, not instant
        pid = self._wait_pidfile(pidfile)
        deadline = time.monotonic() + 5
        while self._pid_alive(pid) and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertFalse(self._pid_alive(pid),
                         "failed start left an orphaned launcher")

    def test_fresh_heartbeat_page_down_does_nothing(self):
        self.write_heartbeat(age_seconds=0)
        rc, notify, run = self.run_watchdog(
            f"http://127.0.0.1:{free_port()}/",
            start_command="echo RESTART")
        self.assertEqual(rc, 0)
        notify.assert_not_called()
        run.assert_not_called()


class ManualResetTests(GuardianTestCase):
    def test_manual_reset_unparks_and_clears(self):
        from datetime import datetime, timedelta, timezone
        port = free_port()
        g = self.make_guardian([self.ollama_check(port)], mode="shadow")
        st = g.state["ollama"]
        st["state"] = "PARKED"
        st["cooldown_until"] = (datetime.now(timezone.utc)
                                + timedelta(hours=1)).isoformat()
        st["incident_id"] = "ollama@test"
        self.assertTrue(g.manual_reset("ollama"))
        self.assertEqual(g.state["ollama"]["state"], "HEALTHY")
        self.assertIsNone(g.state["ollama"]["cooldown_until"])
        self.assertIsNone(g.state["ollama"]["incident_id"])
        self.assertFalse(g.manual_reset("ollama"))  # HEALTHY: no edge
        self.assertEqual(g.state["ollama"]["state"], "HEALTHY")


if __name__ == "__main__":
    unittest.main()
