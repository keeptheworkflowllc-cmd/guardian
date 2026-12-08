# Copyright © 2026 Josue Ivan Sanchez. All rights reserved.
"""Guardian v1.2 configuration — data only, no secrets.

SHADOW IS THE DEFAULT. A fresh checkout or an accidental restart must
never silently become live. Promote a check to live-tier0 only after
the criteria in README.md are met for that check.

NEVER put a token, password, URL with a secret, or any credential in
this file. The ntfy topic comes from the NTFY_TOPIC env var. The two
public share URLs (phone-control bridge, Alexa MCP) are EMPTY by
default on purpose: fill them in during setup on the laptop, after
observing what each URL returns when healthy, and record the observed
healthy status in `expect_status`. Do not hard-code a guess.
"""
import os

# shadow (default) | live-tier0 | off. --dry-run is an alias for shadow.
# Kill switch: set guardian_enabled to False, or pass --mode off.
GUARDIAN_ENABLED = True
DEFAULT_MODE = os.environ.get("GUARDIAN_MODE", "shadow")

INTERVAL_SECONDS = 60        # guardian loop interval (all checks, 60 s)
FAIL_THRESHOLD = 2           # consecutive failures before an incident
MAX_RECOVERY_ATTEMPTS = 3    # failed recoveries -> breaker opens (PARKED)
BREAKER_COOLDOWN_SECONDS = 300  # fixed cooldown while PARKED (v1.1: no escalation)
BACKOFF_JITTER = 0.25        # each delay x (1 + random 0..0.25)
DAILY_RECOVERY_CAP = 3       # successful recoveries/check/24 h -> PARKED
CLOSE_AFTER_SUCCESSES = 2    # consecutive good probes to close an incident
REMINDER_SECONDS = 3600      # STILL_OPEN reminder while an incident is open
HEARTBEAT_MAX_AGE_SECONDS = 360  # watchdog: heartbeat older than 6 min = stalled

# Public ntfy.sh, random unguessable topic. Generate once:
#   python -c "import secrets; print('guardian-' + secrets.token_hex(16))"
# Store it in the NTFY_TOPIC env var. Never put it in a message or a log.
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "")
NTFY_SERVER = os.environ.get("NTFY_SERVER", "https://ntfy.sh")
NTFY_TIMEOUT_SECONDS = 10

STATE_FILE = "guardian_state.json"
# One JSONL log for decisions AND probes (v1.1): probe rows carry
# event "PROBE". Review with: grep WOULD_RECOVER guardian.jsonl
LOG_FILE = "guardian.jsonl"
HEARTBEAT_FILE = "guardian_heartbeat.json"

# ADB path for the MobileMCP Tier 0 exception (re-assert the reverse).
# On the laptop this is the platform-tools adb.exe; "adb" works if it
# is on PATH. The exception only runs when `adb devices` shows the phone.
ADB_PATH = os.environ.get("GUARDIAN_ADB_PATH", "adb")

# WebUI backup heartbeat marker: a timestamp file webui-backup.py
# writes on SUCCESS. Fill in on the laptop with the real marker path.
# Empty = the check is disabled (logged, not failed).
BACKUP_MARKER_FILE = os.environ.get("GUARDIAN_BACKUP_MARKER", "")

# One row per service. Probe through the edge (public share URL), not
# localhost, for anything reached through a tunnel. tier0 is the exact
# recovery action (argv list, or a dict for the adb_reverse_once
# exception) or None for alert-only. tier0_verify names the probe that
# must pass AFTER recovery — a restart command exiting 0 is NOT success.
CHECKS = [
    {"name": "ollama", "kind": "ollama", "url": "http://127.0.0.1:11434",
     "timeout_seconds": 5,
     "tier0": ["schtasks", "/Run", "/TN", "LocalAI-Ollama"],
     "tier0_verify": "ollama", "tier0_wait_seconds": 20},
    {"name": "open-webui", "kind": "webui", "url": "http://127.0.0.1:8080",
     "timeout_seconds": 10,
     "tier0": ["schtasks", "/Run", "/TN", "LocalAI-WebUI"],
     "tier0_verify": "webui_ready", "tier0_wait_seconds": 60,
     # Split-stack rule: WebUI up + Ollama down = Ollama incident.
     # Never restart WebUI for an Ollama failure.
     "depends_on": "ollama"},
    {"name": "phone-control-bridge", "kind": "http_edge",
     # FILL IN on the laptop: the bridge's public share URL. Empty = disabled.
     "url": os.environ.get("GUARDIAN_BRIDGE_URL", ""),
     # expect_status: the OBSERVED healthy status, recorded during
     # shadow. None means "any HTTP response except 502/503/504 = alive".
     "expect_status": None, "timeout_seconds": 10,
     "tier0": None},  # alert-only in v1: the fix may be on the phone
    {"name": "mobilemcp-hub", "kind": "tcp", "host": "127.0.0.1",
     "port": 17692, "timeout_seconds": 3,
     # Tier 0 exception ONLY: if `adb devices` shows the phone, re-run
     # the reverse once. If ADB shows no device, alert-only.
     "tier0": {"action": "adb_reverse_once", "port": 17692},
     "tier0_verify": "tcp", "tier0_wait_seconds": 5},
    {"name": "alexa-mcp", "kind": "http_edge",
     # FILL IN on the laptop: the Alexa MCP public share URL.
     "url": os.environ.get("GUARDIAN_ALEXA_URL", ""),
     "expect_status": None, "timeout_seconds": 10,
     "tier0": None},  # alert-only in v1: server runs on the phone
    {"name": "webui-backup", "kind": "backup_marker",
     "max_age_seconds": 26 * 3600,  # daily task + 2 h slack
     "tier0": None},  # alert-only: never auto re-run a backup blind
    {"name": "keepthetunnelflow", "kind": "self",
     "url": "http://127.0.0.1:8421/", "timeout_seconds": 5,
     "tier0": None},  # external only: the 5-min watchdog task watches us
]
