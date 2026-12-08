#!/usr/bin/env python3
# Copyright © 2026 Josue Ivan Sanchez. All rights reserved.
"""watchdog_once.py — the 5-minute external heartbeat watchdog.

The guardian cannot restart itself, so one cheap external witness (a
Task Scheduler task, repeat every 5 min) checks two things: is the
guardian heartbeat fresh (< ~6 min old), and does
http://127.0.0.1:8421/ answer? If BOTH are bad, it sends ONE ntfy
alert and runs the existing KeepTheTunnelFlow start command.

If only one is bad, it never restarts — restart still requires both
signals bad. Round 6: the heartbeat-stale-alone branch now ALERTS
(high priority, once per hour, once until fresh) instead of doing
nothing — a dead guardian thread inside a live process used to be
invisible. The page-down-alone branch still only logs: the guardian
is ticking, so the page problem is not a dead guardian. Alert
rate-limiting is a small JSON state file (--state-file, default
watchdog_state.json next to the heartbeat file) holding the last
alert time; a fresh heartbeat clears it, so a new stale episode
alerts immediately. The state file is best-effort: if it cannot be
written, the alert repeats each run (noisy, but never silent).

It never touches services, never deletes anything. Alerting reuses
guardian.notify (v1.1); the ntfy server comes from NTFY_SERVER env
only (no --ntfy-server).

Usage: python.exe watchdog_once.py --heartbeat <guardian_heartbeat.json>
  --url http://127.0.0.1:8421/ --start-command "<start command>"
  [--ntfy-topic <topic>] [--max-heartbeat-age 360]
  [--state-file <watchdog_state.json>]
Exit codes: 0 = fine (or only one signal bad, logged — an alert may
have been sent on the heartbeat-stale-alone branch, still 0), or
both bad and the restart brought the page back up; 1 = both bad,
alert sent, restart attempted but the page did not come up in
START_VERIFY_SECONDS; 2 = usage error.

Round 7 (Dec 7, 2026): the restart is fire-and-verify, not
wait-for-exit. The start command launches a server that runs
forever by design, so subprocess.run(timeout=...) could never
succeed — on timeout it killed only the direct child (cmd.exe)
and orphaned powershell.exe + python.exe while logging a false
failure. The watchdog now launches with Popen, polls the page
for up to START_VERIFY_SECONDS, and returns 0 only if the page
answers; on failure it tree-kills the launcher. It never calls
proc.wait() on the success path.
"""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from guardian.notify import notify as ntfy_notify  # noqa: E402

STALE_ALERT_INTERVAL_SECONDS = 3600  # at most one stale-heartbeat alert/hour

# How long the fire-and-verify poll waits for the page after
# launching the start command (Round 7). The server normally binds
# within a second or two; 30 s covers a slow laptop start without
# holding the watchdog for a whole 5-min cycle.
START_VERIFY_SECONDS = 30


def _tree_kill(proc):
    """Kill the launcher and its whole tree. On Windows that is
    taskkill /F /T — proc.kill() would orphan the children again
    (the exact bug Round 7 fixed). Elsewhere (VM tests only;
    production runs on Windows) kill the direct child, if it is
    still alive. Never raises."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                           stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
        elif proc.poll() is None:
            proc.kill()
    except Exception:
        pass


def _load_watchdog_state(path):
    """Best-effort read of the rate-limit state file. Corrupt or
    missing -> {} (alert, then write fresh state). Never raises."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            state = json.load(f)
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_watchdog_state(path, state):
    """Best-effort atomic write. A failed write must not break the
    watchdog — the cost is a repeated alert next run, not silence."""
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f)
        os.replace(tmp, path)
    except OSError:
        pass


def _clear_stale_suppression(path):
    """A fresh heartbeat ends the stale episode: drop the
    suppression so the next stale episode alerts immediately
    instead of waiting out the hour. No-op if nothing is stored."""
    state = _load_watchdog_state(path)
    if "last_stale_alert_ts" in state:
        del state["last_stale_alert_ts"]
        _save_watchdog_state(path, state)


def main(argv=None):
    parser = argparse.ArgumentParser(description="KeepTheTunnelFlow watchdog")
    parser.add_argument("--heartbeat", required=True)
    parser.add_argument("--url", default="http://127.0.0.1:8421/")
    parser.add_argument("--start-command", default="",
                        help="command that starts KeepTheTunnelFlow")
    parser.add_argument("--ntfy-topic", default=os.environ.get("NTFY_TOPIC", ""))
    parser.add_argument("--max-heartbeat-age", type=float, default=360)
    parser.add_argument("--state-file", default=None,
                        help="rate-limit state file for the stale-heartbeat "
                             "alert (default: watchdog_state.json next to "
                             "the heartbeat file)")
    args = parser.parse_args(argv)
    state_path = args.state_file or os.path.join(
        os.path.dirname(os.path.abspath(args.heartbeat)),
        "watchdog_state.json")
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        with open(args.heartbeat, "r", encoding="utf-8") as f:
            hb = json.load(f)
        fresh = (time.time() - float(hb["wall_ts"])) <= args.max_heartbeat_age
    except (OSError, ValueError, KeyError, TypeError):
        fresh = False
    try:
        with urllib.request.urlopen(args.url, timeout=5) as resp:
            up = resp.status == 200
    except Exception:
        up = False
    if fresh and up:
        print(f"{stamp} watchdog: heartbeat fresh, page up — OK")
        _clear_stale_suppression(state_path)
        return 0
    if fresh or up:
        if not fresh:
            # Heartbeat stale but the page is up: the guardian thread
            # may be dead (or hung) inside a live process. Alert —
            # once per hour, and once until fresh — but NEVER run the
            # start command: restart still requires both signals bad.
            # Staleness cannot tell a dead thread from a hung one;
            # for an alert that distinction does not matter — either
            # way a human needs to look.
            state = _load_watchdog_state(state_path)
            last_alert = state.get("last_stale_alert_ts") or 0
            now = time.time()
            if now - last_alert >= STALE_ALERT_INTERVAL_SECONDS:
                ntfy_notify(args.ntfy_topic,
                            os.environ.get("NTFY_SERVER", "https://ntfy.sh"),
                            "KeepTheTunnelFlow guardian heartbeat is stale "
                            "but the page still answers — the guardian "
                            "thread may be dead or hung; no restart "
                            "attempted (restart needs both signals bad)",
                            title="Watchdog: guardian heartbeat stale",
                            priority="high")
                state["last_stale_alert_ts"] = now
                _save_watchdog_state(state_path, state)
                print(f"{stamp} watchdog: heartbeat stale, page up — "
                      "alerted (once per hour), no restart attempted")
            else:
                print(f"{stamp} watchdog: heartbeat stale, page up — "
                      "already alerted within the hour, skipping")
        else:
            print(f"{stamp} watchdog: heartbeat_fresh={fresh} page_up={up} — "
                  "only one signal bad (page down, guardian ticking), "
                  "doing nothing")
            _clear_stale_suppression(state_path)
        return 0
    print(f"{stamp} watchdog: BOTH BAD (heartbeat stale, page down) — "
          "alerting and restarting KeepTheTunnelFlow", flush=True)
    ntfy_notify(args.ntfy_topic, os.environ.get("NTFY_SERVER", "https://ntfy.sh"),
                "KeepTheTunnelFlow is down (heartbeat stale, page not "
                "answering) — attempting restart",
                title="Watchdog: KeepTheTunnelFlow down", priority="max")
    if args.start_command:
        # Fire-and-verify (Round 7): the server runs forever, so
        # waiting for the start command to *exit* can never succeed.
        # Launch it, then confirm the page answers. Do NOT use
        # subprocess.run(timeout=...) here — on timeout it kills
        # only the direct child (cmd.exe) and orphans powershell.exe
        # + python.exe while logging a false failure.
        # stdin/stdout/stderr=DEVNULL stops the child inheriting the
        # watchdog's console/stdin (so a stray Read-Host can't block
        # on it); CREATE_NO_WINDOW keeps the watchdog-launched server
        # windowless (Windows only — getattr falls back to 0 on the
        # VM, where the flag does not exist).
        proc = subprocess.Popen(
            args.start_command,
            shell=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        deadline = time.monotonic() + START_VERIFY_SECONDS
        up = False
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                break  # launcher died early: token missing, bad path, etc.
            try:
                with urllib.request.urlopen(args.url, timeout=2) as resp:
                    # Same bar as the gate above: exactly 200. (urlopen
                    # raises HTTPError for 4xx/5xx, so a "< 500" test
                    # here could never have seen a 4xx anyway — it only
                    # ever accepted 2xx, and KTTF answers 200 or 500,
                    # never another 2xx.)
                    if resp.status == 200:
                        up = True
                        break
            except Exception:
                time.sleep(1)
        if up:
            print(f"{stamp} watchdog: server restarted, page up "
                  f"(launcher pid {proc.pid})")
            # Do NOT call proc.wait() here — dropping the Popen
            # object closes the handle without killing the server.
            return 0
        print(f"{stamp} watchdog: start command failed: page did not "
              f"come up in {START_VERIFY_SECONDS} s")
        # Failed start: kill the whole tree (cmd -> powershell ->
        # python), not just proc.kill() — that would orphan the
        # children again.
        _tree_kill(proc)
    return 1


if __name__ == "__main__":
    sys.exit(main())
