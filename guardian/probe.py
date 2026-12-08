# Copyright © 2026 Josue Ivan Sanchez. All rights reserved.
"""Probes — one function per check kind. Every probe has a timeout; a
timeout is a failure, never a hang. Probes never raise: they return
(ok, detail).
"""

import json
import os
import socket
import time
import urllib.error
import urllib.request


def _get(url, timeout):
    """GET a URL. Returns (status_or_None, body_bytes, error_str_or_None)."""
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read(512), None
    except urllib.error.HTTPError as exc:
        return exc.code, b"", None
    except Exception as exc:  # noqa: BLE001 — any failure is a probe failure
        return None, b"", "%s: %s" % (type(exc).__name__, exc)


def probe_ollama(check):
    """Ollama liveness: GET / must return 'Ollama is running', then
    GET /api/tags must return 200 with a models list."""
    base = check["url"].rstrip("/")
    timeout = float(check.get("timeout_seconds", 5))
    status, body, err = _get(base + "/", timeout)
    if err is not None:
        return False, "GET / failed: %s" % err
    if status != 200 or b"Ollama is running" not in body:
        return False, "GET / -> HTTP %s (expected 200 'Ollama is running')" % status
    status, body, err = _get(base + "/api/tags", timeout)
    if err is not None:
        return False, "GET /api/tags failed: %s" % err
    if status != 200:
        return False, "GET /api/tags -> HTTP %s" % status
    try:
        data = json.loads(body.decode("utf-8", "replace"))
        models = data.get("models") if isinstance(data, dict) else None
    except ValueError:
        return False, "GET /api/tags -> unparsable body"
    if not isinstance(models, list):
        return False, "GET /api/tags -> no models list"
    return True, "Ollama is running, %d model(s)" % len(models)


def probe_webui(check):
    """Open WebUI: GET /health must return 200 + {"status": true}.
    NOTE: /health returns 200 unconditionally and does NOT prove
    readiness — recovery verification uses /ready (see probe_webui_ready)."""
    base = check["url"].rstrip("/")
    timeout = float(check.get("timeout_seconds", 10))
    status, body, err = _get(base + "/health", timeout)
    if err is not None:
        return False, "GET /health failed: %s" % err
    if status != 200:
        return False, "GET /health -> HTTP %s" % status
    try:
        data = json.loads(body.decode("utf-8", "replace"))
    except ValueError:
        return False, "GET /health -> unparsable body"
    if not (isinstance(data, dict) and data.get("status") is True):
        return False, "GET /health -> status is not true"
    return True, "health ok"


def probe_webui_ready(check):
    """Recovery verification for Open WebUI: GET /ready must return 200.
    /ready returns 503 until startup completes — that is the point."""
    base = check["url"].rstrip("/")
    timeout = float(check.get("timeout_seconds", 10))
    status, _body, err = _get(base + "/ready", timeout)
    if err is not None:
        return False, "GET /ready failed: %s" % err
    if status != 200:
        return False, "GET /ready -> HTTP %s (not ready yet)" % status
    return True, "ready (HTTP 200)"


def probe_http_edge(check):
    """Tunnel probe: GET the public share URL through the edge.
    Any HTTP response EXCEPT 502/503/504 counts as alive — a 4xx means
    the tunnel carried the request and the backend answered. A 502 from
    the share specifically means the backend behind it is not responding.
    Connection-refused / timeout / DNS failure = dead chain.
    If expect_status is set (observed healthy status, recorded during
    shadow), the response must equal it."""
    url = check.get("url") or ""
    if not url:
        return None, "not configured (no share URL set)"
    timeout = float(check.get("timeout_seconds", 10))
    status, _body, err = _get(url, timeout)
    if err is not None:
        return False, "edge probe failed: %s" % err
    expect = check.get("expect_status")
    if expect is not None:
        if status != int(expect):
            return False, "HTTP %s (expected %s)" % (status, expect)
        return True, "HTTP %s (expected)" % status
    if status >= 500:
        return False, "HTTP %s (dead chain)" % status
    return True, "HTTP %s (alive)" % status


def probe_tcp(check):
    """TCP connect; a successful connect within the timeout is healthy."""
    host = check.get("host", "127.0.0.1")
    port = int(check["port"])
    timeout = float(check.get("timeout_seconds", 3))
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True, "tcp connect ok"
    except Exception as exc:  # noqa: BLE001
        return False, "%s: %s" % (type(exc).__name__, exc)


def probe_backup_marker(check, marker_file):
    """Backup heartbeat: the marker file's age must be < max_age_seconds.
    The marker is written by webui-backup.py on SUCCESS. Missing marker
    = unknown (not a failure — the backup may never have run yet)."""
    if not marker_file:
        return None, "not configured (no marker file set)"
    try:
        mtime = os.path.getmtime(marker_file)
    except OSError:
        return None, "marker file missing"
    age = time.time() - mtime
    max_age = float(check.get("max_age_seconds", 26 * 3600))
    if age <= max_age:
        return True, "backup marker %.1f h old" % (age / 3600)
    return False, "backup marker %.1f h old (max %.1f h)" % (
        age / 3600, max_age / 3600)


def probe_self(check, heartbeat_path):
    """KeepTheTunnelFlow / laptop itself: heartbeat file fresh AND the
    status page answers 200. The guardian cannot restart itself — this
    check is informational; the external watchdog (watchdog_once.py)
    is the actor."""
    timeout = float(check.get("timeout_seconds", 5))
    try:
        with open(heartbeat_path, "r", encoding="utf-8") as f:
            hb = json.load(f)
        # Wall timestamp only: a monotonic reading is meaningless to
        # another process (and after a reboot).
        wall_age = time.time() - float(hb["wall_ts"])
        if wall_age > 360:
            return False, "guardian heartbeat %.0f s old" % wall_age
    except (OSError, ValueError, KeyError, TypeError):
        return False, "guardian heartbeat unreadable"
    status, _body, err = _get(check["url"], timeout)
    if err is not None:
        return False, "status page failed: %s" % err
    if status != 200:
        return False, "status page HTTP %s" % status
    return True, "heartbeat fresh, status page 200"


# kind -> probe function. backup_marker and self take an extra argument.
PROBES = {
    "ollama": probe_ollama,
    "webui": probe_webui,
    "http_edge": probe_http_edge,
    "tcp": probe_tcp,
}
VERIFY_PROBES = {
    "ollama": probe_ollama,
    "webui_ready": probe_webui_ready,
    "tcp": probe_tcp,
}
