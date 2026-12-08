# Copyright © 2026 Josue Ivan Sanchez. All rights reserved.
"""ntfy alerts — stdlib urllib POST. The helper swallows its own errors
and has a timeout: a broken notification must never break the job it is
reporting on.

Channel: public ntfy.sh, random unguessable topic (v1). The topic comes
from the NTFY_TOPIC env var (see config.py) — never in a message, never
in a log line. Messages carry service names and "down/recovered" only —
no URLs, tokens, or addresses.

Alert policy (avoid alert fatigue, which kills the channel):
  one alert per incident (on trip), one on recovery, one on
  breaker-open/escalation; deduplicate while an incident is ongoing;
  the backup-heartbeat check alerts at most once per day while stale.
Priorities: high (4) service down, default (3) recovered, max (5) only
for breaker-open / daily-cap escalation.
"""

import urllib.error
import urllib.request


def notify(topic, server, message, title=None, priority="default",
           tags=None, timeout=10):
    """POST one ntfy message. Returns True if the server accepted it.
    Never raises. If topic is empty, does nothing and returns False."""
    if not topic:
        return False
    url = server.rstrip("/") + "/" + topic
    headers = {}
    if title:
        headers["Title"] = title
    if priority:
        headers["Priority"] = str(priority)
    if tags:
        headers["Tags"] = ",".join(tags)
    req = urllib.request.Request(
        url, data=message.encode("utf-8"), method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False
