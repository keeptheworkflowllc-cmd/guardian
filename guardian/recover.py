# Copyright © 2026 Josue Ivan Sanchez. All rights reserved.
"""Tier 0 recovery actions — exact commands only, never fuzzy matching.

A recovery action is an exact argv list (no shell, no name matching) or
the single adb_reverse_once exception. Recovery commands are run with
subprocess.run (not spawn): the exit code is observed, but exit 0 alone
is NOT success — the guardian must verify with a *different* signal
(the check's verify probe) before counting a recovery as good.

What v1 deliberately does NOT contain: no Tier 2 (share deletion), no
Tier 3 (name deletion, reboot), no process killing by name, no recovery
for anything whose fix is not a single idempotent restart command.
"""

import subprocess


def run_argv(argv, timeout=90):
    """Run an exact argv list. Returns (ok, detail). No shell."""
    try:
        proc = subprocess.run(argv, capture_output=True, text=True,
                              timeout=timeout)
    except FileNotFoundError:
        return False, "command not found: %s" % argv[0]
    except subprocess.TimeoutExpired:
        return False, "command timed out after %ss" % timeout
    except OSError as exc:
        return False, "could not start: %s" % exc
    out = ((proc.stdout or "") + (proc.stderr or "")).strip()
    detail = out[-500:] if out else "exit %d" % proc.returncode
    return proc.returncode == 0, detail


def adb_devices(adb_path, timeout=15):
    """Parse `adb devices`. Returns a list of (serial, state) or None if
    adb itself is unavailable. Used by the MobileMCP Tier 0 exception:
    only re-assert the reverse when the phone is actually connected."""
    ok, detail = run_argv([adb_path, "devices"], timeout=timeout)
    if not ok:
        return None
    devices = []
    for line in detail.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1] in (
                "device", "offline", "unauthorized"):
            devices.append((parts[0], parts[1]))
    return devices


def adb_reverse_once(adb_path, port, timeout=20):
    """MobileMCP Tier 0 exception: if `adb devices` shows the phone in
    state `device`, re-run `adb reverse tcp:<port> tcp:<port>` once.
    Returns (ok, detail, acted). acted=False means "no device, did not
    attempt" — the caller should treat that as alert-only."""
    devices = adb_devices(adb_path)
    if devices is None:
        return False, "adb unavailable", False
    live = [s for s, st in devices if st == "device"]
    if not live:
        return False, "no device connected (re-pair needs the phone screen)", False
    serial = live[0]
    ok, detail = run_argv(
        [adb_path, "-s", serial, "reverse",
         "tcp:%d" % port, "tcp:%d" % port], timeout=timeout)
    if not ok:
        return False, "adb reverse failed: %s" % detail, True
    ok2, detail2 = run_argv(
        [adb_path, "-s", serial, "reverse", "--list"], timeout=timeout)
    if ok2 and ("tcp:%d" % port) in detail2:
        return True, "reverse tcp:%d confirmed for %s" % (port, serial), True
    return False, "reverse ran but tcp:%d missing from --list" % port, True


def run_tier0(check, adb_path):
    """Run a check's Tier 0 action. Returns (ok, detail, acted).
    tier0 None = alert-only (acted=False, ok=False)."""
    tier0 = check.get("tier0")
    if tier0 is None:
        return False, "alert-only (no safe auto-recovery in v1)", False
    if isinstance(tier0, dict) and tier0.get("action") == "adb_reverse_once":
        return adb_reverse_once(adb_path, int(tier0.get("port", 17692)))
    if isinstance(tier0, list) and tier0:
        ok, detail = run_argv(tier0)
        return ok, detail, True
    return False, "tier0 misconfigured", False
