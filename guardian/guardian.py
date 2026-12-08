# Copyright © 2026 Josue Ivan Sanchez. All rights reserved.
"""Guardian v1.2 — watchdog thread for KeepTheTunnelFlow. SHADOW IS THE
DEFAULT: logs what it WOULD have done, executes nothing. Live Tier 0
needs --mode live-tier0, per check, after the README promotion
criteria are met for that check. Loop (60 s, monotonic deadline):
probe each check; 2 consecutive failures -> incident; shadow logs
WOULD_RECOVER once; live runs the Tier 0 action then VERIFIES with a
different signal than exit code (exit 0 while the service stays down
= FAILED recovery); 3 failed recoveries -> PARKED, fixed cooldown,
then exactly one half-open probe; 3 successful recoveries in 24 h ->
PARKED until manual reset (the flap guard the breaker cannot see);
close needs 2 consecutive good probes, and the closing RECOVERED row
is logged exactly once per incident, with without_action /
while_parked flags (2-verdict shadow scheme: helped / wrong).

State machine: one `state` field per check + TRANSITIONS (current
state x event -> next state). Anything not in the table is refused:
WOULD_RECOVER fires on the single PENDING -> FIRING edge; RECOVERED
only from VERIFYING -> HEALTHY; a probe success while PARKED cannot
un-park (no PROBE_OK edge out of PARKED — only HALF_OPEN_OK, after
the cooldown). HALF_OPEN is derived (PARKED + cooldown expired),
never stored. Split-stack rule: WebUI up + Ollama down = Ollama
incident, never restart WebUI for an Ollama failure. Kill switch:
--mode off, or guardian_enabled=false, checked every loop iteration.
"""
import json
import os
import random
import signal
import time
from datetime import datetime, timedelta, timezone

from . import config as cfg
from . import notify as notify_mod
from . import probe as probe_mod
from . import recover as recover_mod
from . import state as state_mod

BACKOFF_LADDER = (30, 60, 120, 300)  # seconds, capped at 300
# (current state, event) -> next state. Absent = illegal, refused.
HEALTHY, PENDING, FIRING = "HEALTHY", "PENDING", "FIRING"
RECOVERING, VERIFYING, PARKED = "RECOVERING", "VERIFYING", "PARKED"
TRANSITIONS = {
    (HEALTHY, "PROBE_FAIL"): PENDING, (HEALTHY, "PROBE_OK"): HEALTHY,
    (PENDING, "PROBE_FAIL"): FIRING, (PENDING, "PROBE_OK"): HEALTHY,
    (FIRING, "PROBE_FAIL"): FIRING, (FIRING, "PROBE_OK"): VERIFYING,
    (FIRING, "RECOVER_START"): RECOVERING, (FIRING, "BREAKER_TRIP"): PARKED,
    (FIRING, "CAP_REACHED"): PARKED, (FIRING, "MANUAL_RESET"): HEALTHY,
    (RECOVERING, "VERIFY_OK"): VERIFYING, (RECOVERING, "VERIFY_FAIL"): FIRING,
    (RECOVERING, "RECOVER_ABORT"): FIRING, (RECOVERING, "BREAKER_TRIP"): PARKED,
    (VERIFYING, "PROBE_OK"): HEALTHY, (VERIFYING, "PROBE_FAIL"): FIRING,
    (PARKED, "HALF_OPEN_OK"): VERIFYING, (PARKED, "HALF_OPEN_FAIL"): PARKED,
    (PARKED, "MANUAL_RESET"): HEALTHY,
}


def _now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Guardian:
    def __init__(self, base_dir=None, mode=None, checks=None,
                 notify_fn=None, enabled=None):
        self.base_dir = base_dir or os.path.dirname(
            os.path.dirname(os.path.abspath(__file__)))
        self.mode = (mode or cfg.DEFAULT_MODE).lower()
        if self.mode == "dry-run":
            self.mode = "shadow"
        self.enabled = cfg.GUARDIAN_ENABLED if enabled is None else enabled
        self.checks = checks if checks is not None else cfg.CHECKS
        self.interval = float(cfg.INTERVAL_SECONDS)
        self.notify_fn = notify_fn or (lambda m, title=None, priority="default",
                                       tags=None: notify_mod.notify(
                                           cfg.NTFY_TOPIC, cfg.NTFY_SERVER, m,
                                           title=title, priority=priority,
                                           tags=tags,
                                           timeout=cfg.NTFY_TIMEOUT_SECONDS))
        self.state_path = os.path.join(self.base_dir, cfg.STATE_FILE)
        self.log_path = os.path.join(self.base_dir, cfg.LOG_FILE)
        self.heartbeat_path = os.path.join(self.base_dir, cfg.HEARTBEAT_FILE)
        self.marker_file = cfg.BACKUP_MARKER_FILE
        self.adb_path = cfg.ADB_PATH
        self.shutdown = False
        self._last_saved = None
        self._mem = {}  # in-memory per-check: backoff, failed attempts
        self.state = state_mod.load_state(
            self.state_path, [c["name"] for c in self.checks],
            on_corrupt=self._on_corrupt_state)
        self._last_saved = json.loads(json.dumps(self.state))

    def _on_corrupt_state(self, corrupt_path):
        self.log("STATE_CORRUPT", corrupt_path=corrupt_path,
                 note="quarantined corrupt state file; started fresh "
                      "(state is reconstructible; breaker bounds the risk)")
        self._alert(None, "guardian state file was corrupt; quarantined "
                    "and started fresh", priority="max")

    def log(self, event, check=None, **fields):
        entry = {"ts": _now_iso(), "event": event, "mode": self.mode}
        if check:
            entry["check"] = check
        entry.update(fields)
        line = json.dumps(entry)
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        print(line, flush=True)

    def _alert(self, check, message, priority="default", tags=None):
        # Wire notify()'s return value through: a failed send must
        # leave a trace. Round 6: log a NOTIFY_FAILED row (event,
        # check, priority — never the topic, never the message) so a
        # silently dropped alert is countable in the weekly review
        # instead of invisible. Only an explicit False counts as a
        # failure — a notify_fn returning None (e.g. a test fake)
        # is "unknown", not a failure.
        sent = self.notify_fn(message, title="Guardian: %s" % (check or "guardian"),
                              priority=priority, tags=tags or ["guardian"])
        if sent is False:
            self.log("NOTIFY_FAILED", check, priority=priority,
                     note="ntfy send returned False — the alert may "
                          "never have arrived; the hourly STILL_OPEN "
                          "reminder re-attempts it while the incident "
                          "is open")
        return sent

    def _save_state(self):
        self._last_saved = state_mod.save_state(
            self.state_path, self.state, self._last_saved)

    def _mem_for(self, name):
        return self._mem.setdefault(name, {"next_attempt_at": 0.0,
                                           "failed_attempts": 0,
                                           "recovery_ran": False,
                                           "was_parked": False})

    def transition(self, name, event):
        """Apply one TRANSITIONS edge; (old, new) if taken, None if
        illegal (state unchanged). Pure state change — logging and
        alerting are the caller's job."""
        st = self.state[name]
        nxt = TRANSITIONS.get((st["state"], event))
        if nxt is None:
            return None
        old = st["state"]
        st["state"] = nxt
        return old, nxt

    def _park(self, st):
        """Enter PARKED with a fixed (non-escalating) cooldown."""
        st["cooldown_until"] = (datetime.now(timezone.utc)
                                + timedelta(seconds=cfg.BREAKER_COOLDOWN_SECONDS)
                                ).isoformat(timespec="seconds")

    def manual_reset(self, name):
        """Human escape hatch for PARKED / FIRING: clear breaker and
        incident, back to HEALTHY. True if it applied."""
        st = self.state[name]
        if self.transition(name, "MANUAL_RESET") is None:
            return False
        self._close_incident(name, st, self._mem_for(name))
        self.log("MANUAL_RESET", name, note="breaker/incident cleared by hand")
        self._save_state()
        return True

    def _close_incident(self, name, st, mem):
        st.update(incident_id=None, incident_since=None, last_reminder_at=None,
                  alerted_open=False, cooldown_until=None,
                  consecutive_failures=0, consecutive_successes=0)
        mem.update(failed_attempts=0, recovery_ran=False, was_parked=False,
                   next_attempt_at=0.0)

    def _maybe_remind(self, check, st, detail=None):
        """Hourly STILL_OPEN row while an incident stays open, so a
        silent incident can't be mistaken for a fixed one. Round 6:
        the reminder also RE-ATTEMPTS the down alert — one re-send
        per hour, bounded and deduplicated by the existing
        once-per-hour gate (last_reminder_at). No new state, no
        background thread, no blocking retry inside the probe loop.
        A down alert lost when the incident opened then arrives at
        worst on the next hourly retry, while the service is still
        down — exactly when it still matters. `detail` is the fresh
        probe detail (FIRING branch); the PARKED branch calls this
        with no probe, so it sends a detail-less message."""
        if st["state"] not in (FIRING, PARKED) or not st.get("incident_since"):
            return
        try:
            since = datetime.fromisoformat(st["incident_since"])
            last = datetime.fromisoformat(
                st.get("last_reminder_at") or st["incident_since"])
        except ValueError:
            return
        now = datetime.now(timezone.utc)
        if (now - since).total_seconds() < cfg.REMINDER_SECONDS or \
                (now - last).total_seconds() < cfg.REMINDER_SECONDS:
            return
        st["last_reminder_at"] = _now_iso()
        self.log("STILL_OPEN", check["name"], incident_id=st.get("incident_id"),
                 open_seconds=int((now - since).total_seconds()),
                 state=st["state"],
                 note="incident still open after 1 h; reminder, not a new incident")
        if detail:
            message = "%s still down: %s" % (check["name"], detail)
        else:
            message = "%s still down (incident open since %s)" % (
                check["name"], st.get("incident_since"))
        self._alert(check["name"], message, priority="high",
                    tags=["guardian", "down"])

    def _probe(self, check):
        kind = check["kind"]
        if kind == "backup_marker":
            return probe_mod.probe_backup_marker(check, self.marker_file)
        if kind == "self":
            return probe_mod.probe_self(check, self.heartbeat_path)
        fn = probe_mod.PROBES.get(kind)
        return (False, "unknown probe kind %r" % kind) if fn is None else fn(check)

    def tick(self):
        """One pass over all checks."""
        if not self.enabled or self.mode == "off":
            return {}
        # Ollama first: the split-stack rule needs its result before
        # deciding on WebUI (WebUI up + Ollama down = Ollama incident).
        ordered = sorted(self.checks,
                         key=lambda c: 0 if c["name"] == "ollama" else 1)
        ollama_failing = False
        for check in ordered:
            name = check["name"]
            st = self.state[name]
            mem = self._mem_for(name)
            today = datetime.now(timezone.utc).date().isoformat()
            if st.get("recoveries_date") != today:  # midnight rollover
                st["recoveries_24h"] = 0
                st["recoveries_date"] = today
            parked = st["state"] == PARKED
            cd = st.get("cooldown_until")
            try:
                cooling = bool(cd) and datetime.now(timezone.utc) < \
                    datetime.fromisoformat(cd)
            except ValueError:
                cooling = False
            if parked and cooling:
                self._maybe_remind(check, st)  # no probe, no un-park
                continue
            ok, detail = self._probe(check)
            self.log("PROBE", name, ok=ok, detail=detail)
            if ok is None:
                continue
            if parked:
                # Cooldown expired: this probe IS the single half-open
                # probe — exactly one, then re-park or settle.
                if ok:
                    self.transition(name, "HALF_OPEN_OK")
                    mem["was_parked"] = True
                    st["consecutive_failures"] = 0
                    st["consecutive_successes"] = 1
                    st["cooldown_until"] = None
                else:
                    self.transition(name, "HALF_OPEN_FAIL")
                    self._park(st)
                    st["consecutive_successes"] = 0
                    st["consecutive_failures"] += 1
                    self.log("HALF_OPEN_FAIL", name, detail=detail,
                             cooldown_seconds=cfg.BREAKER_COOLDOWN_SECONDS)
                continue
            if name == "ollama" and ok is False:
                ollama_failing = True
            self._on_probe(check, st, mem, ok, detail,
                           suppressed=(name == "open-webui" and ollama_failing))
        self._save_state()
        tmp = self.heartbeat_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state_mod.heartbeat_payload("tick"), f)
        os.replace(tmp, self.heartbeat_path)

    def _on_probe(self, check, st, mem, ok, detail, suppressed=False):
        name = check["name"]
        old = st["state"]
        if ok:
            st["consecutive_failures"] = 0
            st["consecutive_successes"] += 1
            st["last_success"] = _now_iso()
            if old == HEALTHY:
                return
            if old in (PENDING, FIRING):
                # PENDING: single failure forgiven. FIRING: first success
                # after the incident — settling, not closed.
                self.transition(name, "PROBE_OK")
                return
            if old == VERIFYING:
                if st["consecutive_successes"] < cfg.CLOSE_AFTER_SUCCESSES:
                    return  # still settling; need one more good probe
                self.transition(name, "PROBE_OK")
                without_action = not mem["recovery_ran"]
                self.log("RECOVERED", name, detail=detail,
                         successes=st["consecutive_successes"],
                         without_action=without_action,
                         while_parked=mem["was_parked"],
                         note="closing verdict: recovered without action"
                              if without_action else
                              "closing verdict: recovered after Tier 0")
                self._alert(name, "%s recovered: %s" % (name, detail),
                            priority="default", tags=["guardian", "recovered"])
                self._close_incident(name, st, mem)
            # RECOVERING + PARKED have no PROBE_OK edge. Refused.
            return
        st["consecutive_failures"] += 1
        st["consecutive_successes"] = 0
        st["last_failure"] = _now_iso()
        if old == HEALTHY:
            self.transition(name, "PROBE_FAIL")
            self.log("PROBE_FAIL", name, detail=detail,
                     consecutive=st["consecutive_failures"],
                     threshold=cfg.FAIL_THRESHOLD)
            return
        if old == PENDING:
            # Second consecutive failure: the incident opens, once.
            self.transition(name, "PROBE_FAIL")
            st["incident_id"] = "%s@%s" % (name, _now_iso())
            st["incident_since"] = _now_iso()
            st["last_reminder_at"] = None
            self.log("INCIDENT", name, detail=detail,
                     incident_id=st["incident_id"],
                     consecutive=st["consecutive_failures"])
            if not st["alerted_open"]:
                st["alerted_open"] = True
                self._alert(name, "%s is down: %s" % (name, detail),
                            priority="high", tags=["guardian", "down"])
            if suppressed:
                self.log("SPLIT_STACK", name, detail=detail,
                         note="Ollama is failing this cycle — treating as "
                              "an Ollama incident, not restarting WebUI")
            elif self.mode == "shadow":
                # Shadow decision, logged ONCE per incident: this runs
                # only on the single PENDING -> FIRING edge.
                tier0 = check.get("tier0")
                if tier0 is None:
                    action, target = "alert-only (no safe auto-recovery in v1)", name
                elif isinstance(tier0, dict):
                    action = "adb_reverse_once port %s" % tier0.get("port")
                    target = "adb reverse tcp:%s" % tier0.get("port")
                else:
                    action, target = " ".join(tier0), tier0[-1] if tier0 else name
                self.log("WOULD_RECOVER", name, detail=detail, action=action,
                         target=target, mode="shadow", verdict="unreviewed",
                         note="shadow: logged only, nothing executed. Fill "
                              "in verdict at review: helped / wrong")
            elif check.get("tier0") is None:
                self.log("ALERT_ONLY", name, detail=detail,
                         note="no safe auto-recovery in v1")
            if not suppressed:
                # Same-tick recovery attempt (v1 timing): in shadow this
                # is a no-op (the decision was just logged); in live it
                # runs the Tier 0 action now, not a tick later.
                self._maybe_recover(check, st, mem, detail)
            return
        if old == VERIFYING:
            # Relapse while settling: back to FIRING, same incident —
            # no new INCIDENT row, no second WOULD_RECOVER.
            self.transition(name, "PROBE_FAIL")
            self.log("PROBE_FAIL", name, detail=detail,
                     note="relapsed while settling; incident stays open")
            return
        if old == FIRING:
            self.transition(name, "PROBE_FAIL")  # self-loop, stays FIRING
            self._maybe_remind(check, st, detail)
            if not suppressed:
                self._maybe_recover(check, st, mem, detail)
        # RECOVERING + PARKED have no PROBE_FAIL edge. Refused.

    def _maybe_recover(self, check, st, mem, detail):
        name = check["name"]
        # 24 h cap, folded into the breaker: too many successful
        # recoveries today -> PARKED until a manual reset.
        if st["recoveries_24h"] >= cfg.DAILY_RECOVERY_CAP:
            self.transition(name, "CAP_REACHED")
            self._park(st)
            self.log("DAILY_CAP", name, recoveries_24h=st["recoveries_24h"],
                     note="24 h recovery cap reached — parked until manual "
                          "reset, escalating instead of masking a root cause")
            self._alert(name, "%s hit its 24 h recovery cap (%d) — manual "
                        "attention needed" % (name, st["recoveries_24h"]),
                        priority="max", tags=["guardian", "escalation"])
            return
        if time.monotonic() < mem["next_attempt_at"]:
            return  # backoff: wait quietly for the next attempt deadline
        if self.mode != "shadow":
            self._live_recovery(check, st, mem, detail)

    def _live_recovery(self, check, st, mem, detail):
        name = check["name"]
        tier0 = check.get("tier0")
        if tier0 is None:
            return  # alert-only: logged once at incident open
        wait = float(check.get("tier0_wait_seconds", 20))
        if self.transition(name, "RECOVER_START") is None:
            return
        self.log("RECOVERY_START", name, detail=detail,
                 action=tier0 if isinstance(tier0, list) else tier0,
                 wait_seconds=wait)
        ok, rdetail, acted = recover_mod.run_tier0(check, self.adb_path)
        if not acted:
            self.transition(name, "RECOVER_ABORT")
            self.log("RECOVERY_SKIPPED", name, detail=rdetail,
                     note="Tier 0 did not act (e.g. no ADB device) — "
                          "alert-only for this incident")
            self._alert(name, "%s needs manual action: %s" % (name, rdetail),
                        priority="high", tags=["guardian", "manual"])
            mem["next_attempt_at"] = time.monotonic() + BACKOFF_LADDER[0]
            return
        # Wait, then VERIFY with a different signal than the exit code.
        mem["recovery_ran"] = True
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline and not self.shutdown:
            time.sleep(min(1.0, deadline - time.monotonic()))
        vk = check.get("tier0_verify")
        fn = probe_mod.VERIFY_PROBES.get(vk) if vk else None
        vok, vdetail = fn(check) if fn else self._probe(check)
        if vok and ok:
            st["recoveries_24h"] += 1
            st["last_recovery"] = _now_iso()
            st["last_recovery_ok"] = True
            mem["failed_attempts"] = 0
            mem["next_attempt_at"] = 0.0
            st["consecutive_failures"] = 0
            st["consecutive_successes"] = 1
            self.transition(name, "VERIFY_OK")
            self.log("RECOVERY_DONE", name, verify=vdetail,
                     note="verified with a fresh probe, not the exit code")
            return
        # Recovery failed — or the command exited 0 but the service is
        # still down, which counts as failed.
        mem["failed_attempts"] += 1
        st["last_recovery"] = _now_iso()
        st["last_recovery_ok"] = False
        idx = min(mem["failed_attempts"] - 1, len(BACKOFF_LADDER) - 1)
        delay = BACKOFF_LADDER[idx] * (1 + random.uniform(0, cfg.BACKOFF_JITTER))
        mem["next_attempt_at"] = time.monotonic() + delay
        self.log("RECOVERY_FAILED", name, detail=rdetail, verify=vdetail,
                 failed_attempts=mem["failed_attempts"],
                 next_attempt_in_seconds=round(delay, 1))
        if mem["failed_attempts"] >= cfg.MAX_RECOVERY_ATTEMPTS:
            self.transition(name, "BREAKER_TRIP")
            self._park(st)
            self.log("BREAKER_OPEN", name, failed_attempts=mem["failed_attempts"],
                     cooldown_seconds=cfg.BREAKER_COOLDOWN_SECONDS)
            self._alert(name, "%s breaker open after %d failed recoveries "
                        "— parked, manual restart needed"
                        % (name, mem["failed_attempts"]),
                        priority="max", tags=["guardian", "breaker"])
        else:
            self.transition(name, "VERIFY_FAIL")

    def run(self):
        for sig in (signal.SIGTERM, signal.SIGINT):
            try:
                signal.signal(sig, self._on_signal)
            except (ValueError, OSError, AttributeError):
                pass
        self.log("GUARDIAN_START", mode=self.mode, enabled=self.enabled,
                 checks=[c["name"] for c in self.checks])
        while not self.shutdown:
            if not self.enabled or self.mode == "off":
                time.sleep(1.0)
                continue
            loop_start = time.monotonic()
            self.tick()
            self._sleep_or_shutdown(
                max(0.0, self.interval - (time.monotonic() - loop_start)))
        self.log("GUARDIAN_STOP")
        return 0

    def _sleep_or_shutdown(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self.shutdown:
                return
            time.sleep(min(0.2, end - time.monotonic()))

    def _on_signal(self, signum, frame):
        self.shutdown = True
