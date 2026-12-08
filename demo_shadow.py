#!/usr/bin/env python3
# Copyright © 2026 Josue Ivan Sanchez. All rights reserved.
"""Demo: guardian v1 in SHADOW against fake services (subprocess approach,
same as the prototype). Nothing real is touched, nothing is restarted.

What it shows:
  1. All checks green while the fakes are up.
  2. Kill the fake Ollama (ctl file -> "die") -> 2 failures -> INCIDENT
     -> WOULD_RECOVER logged (exact schtasks argv) -> nothing executed.
  3. Restart the fake Ollama by hand -> RECOVERED logged (closing
     verdict, without_action=True: the guardian would have acted,
     but the service came back alone).
  4. Kill the fake edge service -> 502-style failure -> WOULD_RECOVER
     with action "alert-only".

Run:  python3 demo_shadow.py
Then read guardian.jsonl in this folder.
"""

import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from guardian import Guardian  # noqa: E402

OLLAMA_PORT = 18080
EDGE_PORT = 18082


def start_fake(mode, port, ctl):
    """Start a fake service; wait until it answers HTTP (any status —
    a 404 response still proves the server is up)."""
    proc = subprocess.Popen(
        [sys.executable, str(HERE / "fake_service.py"),
         "--mode", mode, "--port", str(port), "--ctl", str(ctl)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(20):
        time.sleep(0.25)
        try:
            import urllib.error
            import urllib.request
            try:
                with urllib.request.urlopen(
                        f"http://127.0.0.1:{port}/", timeout=1):
                    return proc
            except urllib.error.HTTPError:
                return proc  # answered (e.g. 404) — server is up
        except Exception:
            if proc.poll() is not None:
                raise RuntimeError(f"fake {mode} exited early")
    return proc


def main():
    for name in ("guardian.jsonl", "guardian_state.json",
                 "guardian_heartbeat.json"):
        p = HERE / name
        if p.exists():
            p.unlink()
    ollama_ctl = HERE / "demo-ollama.ctl"
    edge_ctl = HERE / "demo-edge.ctl"
    ollama_ctl.write_text("live")
    edge_ctl.write_text("live")
    procs = []
    try:
        print("== starting fake ollama (:%d) and fake edge (:%d)"
              % (OLLAMA_PORT, EDGE_PORT))
        procs.append(start_fake("ollama", OLLAMA_PORT, ollama_ctl))
        procs.append(start_fake("edge", EDGE_PORT, edge_ctl))
        checks = [
            {"name": "ollama", "kind": "ollama",
             "url": f"http://127.0.0.1:{OLLAMA_PORT}",
             "timeout_seconds": 2,
             "tier0": ["schtasks", "/Run", "/TN", "LocalAI-Ollama"],
             "tier0_verify": "ollama", "tier0_wait_seconds": 0},
            {"name": "phone-control-bridge", "kind": "http_edge",
             "url": f"http://127.0.0.1:{EDGE_PORT}/mcp",
             "expect_status": None, "timeout_seconds": 2, "tier0": None},
        ]
        alerts = []
        g = Guardian(base_dir=str(HERE), mode="shadow", checks=checks,
                     notify_fn=lambda m, title=None, priority="default",
                     tags=None: alerts.append((priority, title, m)))
        g.interval = 1.0
        print("== tick 1-2: all green")
        g.tick()
        g.tick()
        print("== killing fake ollama (ctl -> die)")
        ollama_ctl.write_text("die")
        time.sleep(1.0)
        g.tick()
        g.tick()  # incident -> WOULD_RECOVER
        g.tick()
        print("== restarting fake ollama by hand (simulating self-recovery)")
        # The ctl file still says "die" from the kill step — reset it to
        # "live" BEFORE starting the new process, or the watcher thread
        # kills it on sight.
        ollama_ctl.write_text("live")
        procs.append(start_fake("ollama", OLLAMA_PORT, ollama_ctl))
        g.tick()
        g.tick()  # RECOVERED (closing verdict, without_action=True)
        print("== killing fake edge service")
        edge_ctl.write_text("die")
        time.sleep(1.0)
        g.tick()
        g.tick()  # incident -> WOULD_RECOVER alert-only
        print()
        print("== guardian.jsonl (decisions; PROBE rows omitted) ==")
        rows = [json.loads(line)
                for line in (HERE / "guardian.jsonl").read_text().splitlines()]
        n_probes = sum(1 for e in rows if e["event"] == "PROBE")
        for e in rows:
            if e["event"] == "PROBE":
                continue
            print(" ", e["event"], e.get("check", ""),
                  e.get("detail", e.get("action", ""))[:90])
        print(f"   ({n_probes} PROBE rows omitted — same file, event PROBE)")
        print()
        print("== alerts captured (ntfy NOT called in this demo) ==")
        for priority, title, msg in alerts:
            print(" ", priority, "|", title, "|", msg[:80])
        print()
        print("Recovery commands executed by the guardian: NONE (shadow).")
        print("Demo done. Read guardian.jsonl for the full audit trail.")
        return 0
    finally:
        for p in procs:
            try:
                p.terminate()
            except Exception:
                pass
        for ctl in (ollama_ctl, edge_ctl):
            try:
                ctl.unlink()
            except OSError:
                pass


if __name__ == "__main__":
    sys.exit(main())
