# Copyright © 2026 Josue Ivan Sanchez. All rights reserved.
"""State persistence — a single JSON file, not SQLite (v1.2).

~7 checks x a handful of fields, one writer, human-readable for
debugging: a dict + atomic writes is fine. Crash-safe write: temp
file in the SAME directory, flush + fsync, then os.replace.

Corrupt state (v1.1: quarantine-only, no .bak restore): state is
reconstructible and losing breaker state fails OPEN to "not parked",
bounded by the 3-attempt breaker. Quarantine the corrupt file (kept
for inspection, never re-read) and start fresh — no restore path,
no restore failure modes.

One `state` field per check (see guardian.TRANSITIONS) is the
authority; counters below are supporting data. HALF_OPEN is derived
(PARKED + cooldown expired), never stored. Clocks: monotonic inside
one process run; PERSISTED state uses wall-clock UTC. A far-future
cooldown is trusted as written (wrong clock parks a check — the safe
direction); Guardian.manual_reset is the escape hatch.

Reboot: breaker state and the 24 h recovery count survive (JSON).
The consecutive-failure streak does NOT survive — after a reboot,
require 2 fresh consecutive failures, so a service merely slow to
start after boot is not "recovered" mid-start.
"""
import json
import os
import time
from datetime import datetime, timezone


def _utc_now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _utc_today():
    return datetime.now(timezone.utc).date().isoformat()


def blank_check_state():
    """Fresh per-check state. Streaks reset on restart by design."""
    return {
        "state": "HEALTHY",  # lifecycle state — the single authority
        "consecutive_failures": 0, "consecutive_successes": 0,
        "cooldown_until": None,  # wall-clock UTC ISO or None
        "recoveries_24h": 0,  # successful recoveries, this UTC day
        "recoveries_date": _utc_today(),
        "incident_id": None, "incident_since": None,  # set on FIRING entry
        "last_reminder_at": None,  # ISO, hourly STILL_OPEN reminder
        "last_success": None, "last_failure": None,
        "last_recovery": None, "last_recovery_ok": None,
        "alerted_open": False,  # dedupe: one alert per open incident
    }


def load_state(path, check_names, on_corrupt=None):
    """Load state. Corrupt/unreadable -> quarantine the file, start
    fresh, call on_corrupt(quarantine_path) if given. Never raises."""
    raw = None
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except (json.JSONDecodeError, OSError, ValueError):
            raw = None
    if raw is None and os.path.exists(path):
        corrupt = "%s.corrupt-%s.json" % (
            path, datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S"))
        try:
            os.replace(path, corrupt)
        except OSError:
            corrupt = None
        if on_corrupt is not None:
            on_corrupt(corrupt)
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    state = {}
    for name in check_names:
        entry = raw.get(name)
        if not isinstance(entry, dict):
            entry = blank_check_state()
        else:
            blank = blank_check_state()
            for key, value in blank.items():
                entry.setdefault(key, value)
            # Streaks and settle progress do not survive a restart.
            entry["consecutive_failures"] = 0
            entry["consecutive_successes"] = 0
            # A mid-incident restart starts clean: no stale incident,
            # no stale alert dedup, no stale cooldown.
            if entry.get("state") not in ("HEALTHY", "PARKED"):
                entry["state"] = "HEALTHY"
                entry["alerted_open"] = False
                entry["cooldown_until"] = None
            entry["incident_id"] = None
            entry["incident_since"] = None
            entry["last_reminder_at"] = None
        # New UTC day: reset the 24 h recovery counter (the only
        # day-rollover logic left in v1.1).
        if entry.get("recoveries_date") != _utc_today():
            entry["recoveries_24h"] = 0
            entry["recoveries_date"] = _utc_today()
        state[name] = entry
    return state


def save_state(path, state, last_saved):
    """Write state atomically, ONLY if it changed since last_saved.
    Returns the new last_saved snapshot (a dict copy)."""
    if state == last_saved:
        return last_saved
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    return json.loads(json.dumps(state))  # deep copy snapshot


def heartbeat_payload(check_name):
    """Heartbeat file content: wall timestamp (for other processes)
    plus the last check name. Wall clock only — a monotonic reading
    is meaningless to another process (and after a reboot)."""
    return {"wall_ts": time.time(), "last_check": check_name,
            "updated_utc": _utc_now_iso()}
