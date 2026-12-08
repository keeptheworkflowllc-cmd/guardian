# Guardian v1.2 — watchdog for KeepTheTunnelFlow (shadow by default)

A watchdog that watches the 7 services KeepTheTunnelFlow tracks, and —
once promoted — restarts the ones that have a safe, cheap, reversible
Tier 0 recovery. **Right now it only watches and logs.** It executes
nothing.

- Stdlib only, no new dependencies. Same process as KeepTheTunnelFlow
  (daemon background thread); the 5-minute external heartbeat watchdog
  (`watchdog_once.py`) is the only second process.
- Default mode is **shadow**: every incident logs a `WOULD_RECOVER`
  row (exact command it would have run + target) and takes no action.
- Kill switch: `--mode off`, or `GUARDIAN_ENABLED = False` in
  `config.py` — checked every loop iteration.

## Round 4 decision: accept 1,103 lines — corrected to 1,293 in Round 8 (Dec 7, 2026)

**Decision: 1,103 shipped lines is accepted as final. No further trim.**

The 850–950 target is redefined as a **code-lines target, already met**:
1,103 shipped = **774 code** (70%) + 57 `#` comments + 183 docstring
lines + 89 blanks (AST-classified, verified against the report —
per-file: guardian.py 450/371, state.py 126/77, probe.py 174/125,
recover.py 84/53, notify.py 42/21, config.py 95/49,
watchdog_once.py 77/52, `__init__.py`/`__main__.py` 55/26).
The ~150-line "overage" vs. the 950 top is documentation and
whitespace, not logic. The 850–950 band was derived arithmetically
(v1 minus everything trimmable) with no sizing model behind it, and
it assumed the additive safety items (state machine, reminder,
manual reset) were free — they weren't.

Neither lever from the Round 3 open question was pulled:

- **Lever (a) — drop VERIFYING: rejected in both variants.**
  Variant A1 (drop the state, keep the fresh-probe verification)
  saves only ~10–15 lines and loses the 2-consecutive-good-probes
  settle rule: incidents would close on a single good probe,
  flapping would spam `RECOVERED` + fresh `INCIDENT` +
  `WOULD_RECOVER` rows and corrupt the shadow verdicts that feed
  promotion, and the §5.4 invariant "RECOVERED only from VERIFYING
  → HEALTHY" disappears. Variant A2 (drop verification entirely,
  trust the recovery command's exit 0) saves ~65–70 lines but
  guts the core guarantee: `schtasks /Run` returns 0 when the
  trigger is *accepted*, not when Ollama/WebUI is serving, and
  `adb reverse` returns 0 when the reverse is *registered*, not
  when anything listens on the phone side — so exit-0-but-down
  would log phantom `RECOVERY_DONE`, burn the 24 h cap, reset
  `failed_attempts`, close the incident while the service stays
  down, and the breaker (which trips on *failed* recoveries)
  would go blind to exactly the failure mode it exists for. Every
  serious supervisor (systemd `ExecStartPost` health checks,
  Kubernetes readiness probes, monit post-restart verification)
  verifies with a different signal than the start command's exit
  code; Guardian's verification (different signal, and for WebUI
  the stricter `/ready` rather than the lying `/health`) is the
  strongest form of that pattern.
- **Lever (b) — strip comments/docstrings: rejected wholesale;
  the optional selective trim was also declined.** Full strip of
  probe/recover/notify saves at most 70 lines (30 + 22 + 18) and
  still lands at ~1,033, over target — while deleting "why"
  rationale with no other home ("/health returns 200
  unconditionally and does NOT prove readiness", "exit 0 alone is
  NOT success", the ntfy topic secrecy rule, the `pkill -f`
  self-kill history). A line-by-line audit for the selective
  what-only trim found the candidates are far fewer than the
  report's ~25–35 estimate: most docstring lines carry contract
  or rationale, and the genuinely what-only lines are ~9 one-line
  function summaries (`_get`'s return-tuple shape, `probe_tcp`,
  `probe_ollama`'s two-step acceptance criterion, the first lines
  of `probe_webui` / `probe_webui_ready` / `run_tier0`, the module
  summary lines). Deleting them would save ~9 lines, move the
  total nowhere meaningful, and remove the scan-summaries a solo
  maintainer reads first when debugging at 3 a.m. — so **no lines
  were trimmed in this round; the code is byte-identical to the
  v1.1 ship**. Leaving it at 1,103 is the accepted outcome.

**Round 8 correction (Dec 7, 2026): 1,293 accepted; the total-lines
target is retired.** The 1,103 figure was the v1.1 trim count. Round 6
and Round 7 then added 190 lines of real fixes — +30 in
`guardian/guardian.py` (Round 6a: NOTIFY_FAILED logging + STILL_OPEN
re-attempt) and +160 in `watchdog_once.py` (Round 6b stale-heartbeat
alerting ≈ +75–85, Round 7 fire-and-verify ≈ +70–80; the exact split
is unrecoverable without version control). The Round 8 recount
(research §2, AST-classified, confirmed against `wc -l`) is **1,293
shipped = 873 code / 91 `#` comments / 230 docstring / 99 blank**.
The Round 4 decision survives on its own terms: 873 code lines is
still inside the 850–950 band, with 77 lines of headroom, and the
~420-line "overage" vs. the 950 top is documentation and whitespace,
not logic. The 850–950 target was always arithmetic with no sizing
model behind it (verified: no evidence-based LOC target exists in
the literature; the nearest empirical result, Hatton's per-module
heuristic, is satisfied — the largest module, `guardian.py`, is 385
code / 480 physical lines), and it was not even reachable by its own
arithmetic (v1 was 1,227 lines; the trim items summed to only ~235
gross). So no new total-lines target is set — **the total-lines
target is retired**. The code-lines band (850–950) stays as a soft
tripwire; see the one-line rule in the Round 8 section below.

Unchanged in this round (deliberately): the state enum
(HEALTHY, PENDING, FIRING, RECOVERING, VERIFYING, PARKED), the
19-arrow transition table, the split-stack rule, the shadow
default, and the promotion rule (2 helped / 0 wrong OR 14
incident-free days). Tests re-run in the VM after this decision:
**24/24 pass**; the shadow demo re-run end-to-end (fake Ollama +
fake edge): INCIDENT → WOULD_RECOVER → RECOVERED
(without_action), zero commands executed.

## What changed in v1.1 (Dec 7, 2026 — trim + state machine, before shadow)

v1 was 1,227 shipped lines; v1.1 is **1,103**. The trim removed
~250 lines of machinery and comments gross, and the state machine,
the hourly still-open reminder, and the manual reset added ~125
back. Net: −124. The 850–950 target was not reached — the report's
own trim items sum to only ~235 lines gross, and the §5.4 state
machine (~50 lines) plus the reminder and manual reset are additive
on top of that. Closing the remaining ~150 lines would mean dropping the
VERIFYING state (against the §5.4 enum) or stripping comments from
the keep-list files (probe/recover/notify), so it was not done.

What was removed, per item, and why it was safe:

- **Daily-cap machinery → one counter.** `recoveries_today`,
  `alerted_today`, and the separate cap branch are gone. One counter
  (`recoveries_24h` + its UTC date) folds into the breaker: 3
  successful recoveries in 24 h → PARKED until manual reset. Safe
  because the cap's only distinct value was flap protection
  (succeed-then-fail-again loops, which the failed-recovery breaker
  cannot see), and the counter preserves exactly that. Entering
  PARKED logs + alerts once, and PARKED cannot re-enter PARKED, so
  no separate alerted-date field is needed.
- **Breaker state machine → canonical shape.** Persisted `half_open`
  state, escalating-cooldown doubling, the `BREAKER_REOPEN` path,
  and the future-cooldown clamp are gone. The breaker is now
  persisted `cooldown_until` + failure count, a fixed 300 s
  cooldown, and half-open derived from cooldown expiry (PARKED +
  cooldown expired = the single half-open probe). Same loop
  protection, less state to corrupt. A far-future cooldown is
  trusted as written — it parks a check, which is the safe
  direction — and `manual_reset` is the escape hatch.
- **Corrupt-state `.bak` restore → quarantine-only.** The `.bak`
  copy, the restore path, the quarantine file, and the
  `STATE_CORRUPT` alert's restored-from-backup branch are gone
  (the event is still logged + alerted, but always "started
  fresh"). Safe because state is reconstructible: every field is
  derivable, and losing breaker state fails open to "not parked",
  bounded by the 3-attempt breaker anyway.
- **Shadow verdict taxonomy → 2 verdicts.** `FALSE_POSITIVE` vs
  `SELF_RECOVERED_WHILE_PARKED` as separate events, and the 4-way
  verdict list in the log note, are gone. One event ("recovered
  without action", the closing `RECOVERED` row with
  `without_action` / `while_parked` flags) and two verdicts at
  review time (helped / wrong). The 4-way taxonomy was
  review-process design, not code.
- **Separate probes log → one JSONL log.** `guardian_probes.jsonl`,
  `_log_probe`, and `LOG_PROBES` are gone. Probe rows live in
  `guardian.jsonl` with event `PROBE`. Also removed: heartbeat
  fsync (the heartbeat is a best-effort freshness signal, not
  state — a torn write is detected by the watchdog as stale) and
  `LOOP_DRIFT` logging (a host sleep is already handled by the
  monotonic deadline; logging it added noise, not safety).
- **`watchdog_once.py` 107 → 77 lines.** It imports
  `guardian.notify` instead of re-implementing the POST, and
  `--ntfy-server` is gone (env var `NTFY_SERVER` only). The
  both-bad rule is untouched — it is the only guard against the
  guardian dying silently.
- **Config comments trimmed** (~48 lines). The safety-critical
  comments (ntfy topic warning, `tier0_verify`, split-stack rule)
  are kept.

What was added:

- **Explicit state machine.** One `state` field per check —
  HEALTHY, PENDING, FIRING, RECOVERING, VERIFYING, PARKED
  (HALF_OPEN derived, never stored) — plus a `TRANSITIONS` table
  (current state × event → next state) in `guardian.py`. Anything
  not in the table is refused, so illegal transitions are
  unrepresentable: `WOULD_RECOVER` fires on the single
  PENDING → FIRING edge (cannot repeat); `RECOVERED` only comes
  from VERIFYING → HEALTHY (cannot be claimed from RECOVERING);
  a probe success while PARKED cannot silently un-park. A
  transition-tour test takes every one of the 19 arrows once and
  asserts the state after each step, plus sneak-path tests.
- **Hourly still-open reminder.** A `STILL_OPEN` row once per hour
  while an incident stays open (FIRING or PARKED), so a silent
  incident can't be mistaken for a fixed one.
- **Manual reset.** `Guardian.manual_reset(name)` clears PARKED /
  FIRING back to HEALTHY — the escape hatch for the breaker and
  the 24 h cap ("open until manual reset" needs a mechanism).

## The 7 checks

| Check | Probe (what "healthy" means) | Tier 0 recovery (live mode only) |
|---|---|---|
| ollama | `GET /` = "Ollama is running" AND `/api/tags` lists ≥1 model | `schtasks /Run /TN LocalAI-Ollama`, verify via `/api/tags` |
| open-webui | `GET /health` → 200 + `{"status": true}` | `schtasks /Run /TN LocalAI-WebUI`, verify via **`/ready`** — `/health` returns 200 unconditionally and does not prove readiness |
| phone-control-bridge | `GET <share>/mcp` through the public URL — any non-5xx (e.g. 404) = alive | alert-only (no safe auto-recovery in v1) |
| alexa-mcp | `GET <share>/mcp` through the public URL — non-5xx = alive | alert-only |
| mobilemcp-hub | TCP connect to 127.0.0.1:17692 | `adb reverse tcp:17692 tcp:17692` **once**, only if `adb devices` shows a live device |
| open-webui-backup | backup marker file exists and is < 26 h old | alert-only (a missed backup is a human decision) |
| guardian-self | internal: the loop is running, heartbeat fresh | alert-only |

**Split-stack rule:** if Ollama is failing in the same cycle, a WebUI
failure is treated as an Ollama incident — WebUI is never restarted
while Ollama is down. (Ollama down + WebUI up = Ollama incident.)

**Recovery is verified with a different signal than the exit code.**
A Tier 0 command exiting 0 proves nothing; only a fresh probe
(Ollama `/api/tags`, WebUI `/ready`) proves the service is back.
A command that exits 0 while the service stays down counts as a
failed recovery.

## Safety rules (built in, not just documented)

- **Shadow by default.** `--mode shadow` (or `--dry-run`) logs
  `WOULD_RECOVER` with the exact argv and a `verdict: unreviewed`
  field. Nothing is executed. One `WOULD_RECOVER` row per incident
  (it fires on the single PENDING → FIRING edge), one alert per
  incident, one closing `RECOVERED` row per incident.
- **Incident threshold:** 2 consecutive failures before anything is
  decided (HEALTHY → PENDING → FIRING). A service that recovers on
  its own after crossing the threshold logs one closing `RECOVERED`
  row with `without_action: true` — the most informative row in
  shadow, because it shows what would have been a wasted restart.
- **Circuit breaker:** 3 failed recoveries → PARKED with a fixed
  300 s cooldown; the guardian parks that check and alerts (max
  priority). After the cooldown, exactly one half-open probe runs;
  success settles back to HEALTHY (via VERIFYING), failure re-parks
  with a fresh fixed cooldown.
- **24 h cap:** 3 successful recoveries for one check in 24 h →
  PARKED until a manual reset. A guardian that keeps restarting a
  broken service is masking a root cause.
- **Backoff:** 30 → 60 → 120 → 300 s, ×(1 + random 0–0.25 jitter).
  Cooldowns use a monotonic clock (a real NTP incident once stepped
  a clock back 9 days and a scheduler silently skipped 9 days of
  runs).
- **State:** `guardian_state.json`, atomic writes (temp + fsync +
  `os.replace`), corrupt file quarantined and started fresh. A
  far-future cooldown is trusted (safe direction). State is written
  only when it changed.
- **Alerts:** ntfy.sh, one HTTP POST. Topic comes from the
  `NTFY_TOPIC` environment variable — never in messages or logs.
  Alert failures are swallowed (a dead alerter must not kill the
  guardian) but are logged as `NOTIFY_FAILED` rows (Round 6), and
  the hourly `STILL_OPEN` reminder re-attempts the down alert
  once per hour while the incident is open. **Channel decision:** keep the ntfy.sh free tier
  (random 128-bit topic, generic message text, no URLs/tokens in
  messages). Self-hosting is not worth it for one person on
  Android. Add Pushover ($4.99 one-time) as the escalation channel
  only if a max-priority alert is ever missed or arrives >5 minutes
  late.
- **Logs:** one file, `guardian.jsonl` — decisions and probe rows
  (`PROBE` events) together, plus `guardian_heartbeat.json`
  (updated every tick — the external watchdog reads this).
  Review with: `grep WOULD_RECOVER guardian.jsonl`
- **Recovery commands never target processes by name.** The
  prototype's author killed their own shell with a `pkill -f`; v1
  only runs exact argv lists (`schtasks /Run /TN <name>`,
  `adb reverse ...`). No Tier 2/3 (share deletion, reboot) — those
  are never auto-executed.

## File layout

```
guardian-v1/
  guardian/
    __init__.py      # exports Guardian
    __main__.py      # CLI: --mode shadow|live-tier0|off, --dry-run, --once, --interval
    config.py        # the 7 checks, thresholds, backoff ladder, caps
    probe.py         # ollama / webui / webui_ready / http_edge / tcp / backup_marker
    state.py         # atomic JSON state, quarantine-only corrupt handling
    notify.py        # ntfy POST (errors swallowed)
    recover.py       # Tier 0 argv lists; adb_reverse_once only with a live device
    guardian.py      # the loop + TRANSITIONS state machine: probe -> incident -> recover/verify -> log/alert
  watchdog_once.py   # 5-minute external heartbeat watchdog (Task Scheduler)
  fake_service.py    # killable fake ollama/webui/edge/tcp services for tests
  test_guardian_v1.py# 38 unit tests, in-process fakes, no real services, no ntfy
  demo_shadow.py     # end-to-end shadow demo against subprocess fake services
  README.md          # this file
```

Size note: **1,298 shipped lines** (`guardian/` + `watchdog_once.py`),
plus tests/demo/fake service. (Recounted Dec 7, 2026, Round 8:
1,298 = 873 code / 96 `#` comments / 230 docstring / 99 blank —
Round 8 recount baseline 1,293 plus the 5 comment lines from the
concurrent poll-threshold fix; see footnote below. AST-classified
and confirmed against `wc -l`. The 1,103 figure was
the v1.1 trim count and went stale as Round 6 added the
stale-heartbeat alerting and Round 7 added the fire-and-verify
restart — +190 lines: +30 in `guardian/guardian.py` (Round 6a
NOTIFY_FAILED logging + STILL_OPEN re-attempt) and +160 in
`watchdog_once.py` (Round 6b stale-heartbeat alerting ≈ +75–85,
Round 7 fire-and-verify ≈ +70–80; the exact split is unrecoverable
without version control). Note: the concurrent Round 8
poll-threshold fix adds 5 comment lines to `watchdog_once.py`
(237 → 242), so the files as they now stand total 1,298; code lines
are unchanged at 873.) The safety rules are what make it long;
trimming them would remove the point of the tool. See "What changed
in v1.1" above for the per-item trim accounting, and "Round 4
decision: accept 1,103 lines — corrected to 1,293 in Round 8" for why
1,103 was the accepted number at that time — the 850–950 target is
met on code lines alone (873 code lines, 77 lines of headroom).
**The total-lines target is retired** (Round 8): no new total-lines
target is set. The code-lines band (850–950) stays as a soft
tripwire — see the one-line rule in the Round 8 section.

## Run it

Standalone (VM testing only — the default config points at
`127.0.0.1` ports that are empty here, so every check will show as
down; use `--once` with the demo's fake services, or the tests):

**Canonical invocation (Round 8, F11): `python -m guardian --mode
shadow --once`.** This is the one form used everywhere in this
README. `python guardian.py --once` does not work — there is no
top-level `guardian.py` file (verified in the VM Dec 7, 2026:
`python guardian.py --once` fails with "can't open file", while
`python -m guardian --mode shadow --once` runs, exit 0). On the
laptop use `python` (Python 3.12 on PATH); in the VM the same
commands run as `python3` because the VM has no `python` alias.

```bash
python -m guardian --mode shadow            # log only, act never
python -m guardian --mode shadow --once     # one tick, then exit
python -m guardian --mode live-tier0        # Tier 0 recoveries enabled
python -m guardian --mode off               # kill switch
```

Inside KeepTheTunnelFlow (drop-in, same process):

```python
from guardian import Guardian
import threading
g = Guardian(base_dir=HERE)  # HERE = folder with server.py
threading.Thread(target=g.run, daemon=True).start()
```

### Wiring it into `server.py` — where the snippet goes (Round 8, F9)

**Copy the package first.** Copy the whole `guardian/` package
directory — all eight files (`__init__.py`, `__main__.py`,
`config.py`, `guardian.py`, `notify.py`, `probe.py`, `recover.py`,
`state.py`) — into the KeepTheTunnelFlow folder, next to
`server.py`. Copy `watchdog_once.py` there too: it inserts its own
folder on `sys.path` and imports `guardian.notify`, so it must sit
next to the `guardian/` package. Do not copy only `guardian.py` —
the package imports its siblings (`config`, `probe`, `state`,
`notify`, `recover`). With `base_dir=HERE` (the KTTF folder) the
guardian's `guardian.jsonl`, `guardian_state.json`, and
`guardian_heartbeat.json` land in the KTTF folder, which is where
the watchdog's `--heartbeat` path points.

**Exact copy commands** (Round 10, G1 — run in PowerShell on the
laptop, from the extracted guardian folder):

```powershell
$src = 'C:\Users\YOURNAME\Documents\Codex\guardian-v1'   # extracted folder
$dst = 'C:\Users\YOURNAME\Documents\Codex\keep-the-tunnel-flow'
Copy-Item -Recurse "$src\guardian" "$dst\guardian"
Copy-Item "$src\watchdog_once.py" "$dst\watchdog_once.py"
```

**Post-copy verification:**

```powershell
(Get-ChildItem "$dst\guardian" -File).Name
# PASS: exactly 8 files — __init__.py, __main__.py, config.py, guardian.py,
# notify.py, probe.py, recover.py, state.py.
Test-Path "$dst\watchdog_once.py"   # PASS: True
Test-Path "$dst\guardian.jsonl", "$dst\guardian_heartbeat.json", "$dst\guardian_state.json"
# PASS: False, False, False — the three F11 artifacts must NOT be copied (see the Session 4 F11 check below).
```

**How the guardian files reach the laptop (Round 10, G1 —
distribution decision).** **Separate Drive zip
(`guardian-v1.zip`)**, uploaded via Manage versions like the
other builds. Reason: the KTTF zip is pinned as the rollback
target — folding a new build into it mixes an unproven deploy
into the rollback artifact. A separate zip keeps the rollback
target stable. (Alternative, not recommended: fold into the KTTF
zip rebuild — simpler, one download, but the KTTF rollback zip
would then contain guardian files that were never part of a
proven KTTF deploy.)

**Exact VM zip command (allowlist — cannot accidentally include
the artifacts or `__pycache__`):**

```bash
cd ~/workspace/research_notes/guardian-scripts-failproof-20261207/guardian-v1
ls guardian.jsonl guardian_heartbeat.json guardian_state.json
# MUST fail with "No such file or directory" for all three — that IS the pre-zip check.
# If any exists, delete it and re-verify before zipping (see the Session 4 F11 check below).
zip -r guardian-v1.zip guardian/__init__.py guardian/__main__.py guardian/config.py guardian/guardian.py guardian/notify.py guardian/probe.py guardian/recover.py guardian/state.py watchdog_once.py test_guardian_v1.py demo_shadow.py fake_service.py README.md
```

(Laptop equivalent if ever needed: `Compress-Archive` with the
same explicit `-Path` list — never zip the whole folder, which
would sweep in `__pycache__` and any stray artifacts.)

**Snippet location — inside `main()`, after the token check.**
In `server.py` (608 lines), add the snippet **inside `main()`**,
after the fail-closed `AUTH_TOKEN` check (`if not AUTH_TOKEN: ...
sys.exit(78)`) and before `ThreadingHTTPServer((args.host,
args.port), Handler)` is created. Put the `from guardian import
Guardian` / `import threading` imports at the top of `server.py`
with the other imports, or import inside `main()` next to the
snippet — either is fine, but the *thread start* must be in
`main()` after the token check, so that:

- the guardian only starts when the server actually starts
  (no token → exit 78 before any guardian thread exists), and
- the guardian thread inherits the server process environment
  (`NTFY_TOPIC` / `NTFY_SERVER` / `GUARDIAN_MODE` are read by
  `guardian/config.py` at import time, so they must be set before
  the server process launches — see "Watchdog scheduling" below).

**Do NOT put the snippet at module top level** (it would start the
guardian on import, before the token check, and before `main()`
has even run) **and do NOT put it inside the `if __name__ ==
"__main__":` guard itself** (the snippet belongs in `main()`,
which the guard calls). **Diff-review the `server.py` change
before restarting** — the diff must show: the two imports, the
thread-start lines inside `main()` after the token check and
before the server is created, and nothing else changed
(especially not the `AUTH_TOKEN` block, `_authorized()` /
`_require_auth()`, or the fail-closed `main()` check — see the
guardian checklist in KTTF `AUTH.md`). Then restart via the `.ps1`
launcher and re-run the full curl triple (200/200/401/401/400)
plus one real phone restart.

`Guardian(base_dir, mode=None, checks=None, notify_fn=None,
adb_path="adb")`. `mode=None` reads the mode from the environment
(`GUARDIAN_MODE`, default shadow); pass `mode="shadow"` to force it.
`notify_fn` overrides ntfy for tests.

**Server-process env vars (Round 10, G3).** **The server MUST be
restarted after `setx /M` — `setx` does not affect
already-running processes.** A server started before `setx` does
not have the new vars, no matter what a fresh console shows.
Restart via the `.ps1` launcher after setting the vars, before
the `--once` smoke test.

**Verification chain, in order:**

1. Fresh console proves the machine vars exist (already in
   "Watchdog scheduling" below):
   ```powershell
   # Open a FRESH console (new process) and run:
   echo $env:NTFY_TOPIC; echo $env:NTFY_SERVER
   # PASS: the topic prints (32 hex chars after "guardian-") and the server prints https://ntfy.sh.
   ```
2. Restart the server **after** `setx` (the rule above). A server
   process started after `setx` necessarily inherits the machine
   vars — same inheritance as the fresh console in step 1.
3. Exercise the guardian's **own** notify path with the real topic
   (README pre-shadow test step 4 — this proves the env var,
   server, and timeout in the actual code path, in a fresh process
   with the same inheritance):
   ```bash
   python -c "import os; from guardian.notify import notify; print(notify(os.environ['NTFY_TOPIC'], os.environ.get('NTFY_SERVER', 'https://ntfy.sh'), 'Guardian pre-shadow test — notify path', title='Guardian test', priority='default', tags=['guardian']))"
   # PASS: prints True and the message arrives on the phone.
   ```
4. **Detection net if the server process somehow lacks the topic:**
   `notify()` with an empty topic returns `False` without raising
   (verified in `notify.py`), and the guardian's `_alert()` logs a
   `NOTIFY_FAILED` row on an explicit `False` (Round 6). So a
   missing topic is **detectable in the log** on the first incident
   — it is not silent. If the first incident shows
   `NOTIFY_FAILED`, the env vars are the first suspect, not the
   alert code.
5. **Optional direct proof** (only if steps 1–3 leave doubt):
   Sysinternals Process Explorer → the `python.exe` server
   process → Properties → Environment tab shows the process env
   block including `NTFY_TOPIC`. Local viewing only — never
   screenshot or share it.

`GUARDIAN_MODE` follows the same rule (read by `config.py` at
import time) — if it is ever set explicitly, set it before the
server starts, same as the ntfy vars.

### Filling in the real URLs (on the laptop only)

`config.py` leaves the bridge and Alexa share URLs empty on purpose
— **never put real tunnel URLs in this repo**. On the laptop, fill in
the observed healthy status for each (e.g. bridge `/mcp` answers 404
with no token = alive; Alexa `/mcp` answers 401 = alive) and record
it next to the URL.

### Tests

```bash
python -m unittest test_guardian_v1 -v
# 38 tests: probe rules (ollama /api/tags, /health vs /ready,
# edge 4xx-alive/5xx-dead, tcp, backup marker), shadow executes
# nothing, §5.3 regression (10 ticks in one incident = exactly 1
# WOULD_RECOVER + exactly 1 closing verdict), breaker parks after 3
# failed recoveries, exit-0-but-down counts as failed, 24 h cap,
# split-stack, corrupt state quarantine-only, heartbeat, kill switch,
# transition tour (all 19 arrows), sneak paths (success while PARKED
# must not un-park, half-open settles then closes), hourly STILL_OPEN
# reminder, manual reset, Round 6: failed ntfy sends log
# NOTIFY_FAILED, STILL_OPEN re-attempts the alert once per hour
# (and while PARKED), watchdog alerts but never restarts on
# heartbeat-stale-alone (once per hour / once until fresh) and
# still restarts only when both signals are bad, Round 7:
# fire-and-verify restart (page-down returns 1 and kills the
# launcher, page-up returns 0 fast and the server survives),
# Round 8: both-bad restart with a 404 page returns 1 and kills
# the launcher.
```

### Demo (end-to-end, fake services, shadow)

```bash
python demo_shadow.py
# Starts fake Ollama + fake edge, kills Ollama (ctl file), shows
# INCIDENT -> WOULD_RECOVER (exact schtasks argv) -> nothing executed,
# restarts Ollama by hand -> RECOVERED (without_action) , kills the
# edge service -> WOULD_RECOVER alert-only. Read guardian.jsonl.
```

## Round 5 — shadow readiness (Dec 7, 2026)

No code change was needed before shadow. This section is the
first-day playbook, the verdict procedure, the alert test, the
known blind spots, the threshold rule, and the watchdog setup —
all from the Round 5 research (§3). Read it before starting the
guardian on the laptop. Nothing here was run against the real
services; the first shadow day, the ntfy test, and the watchdog
test still have to happen on the laptop.

### First-day shadow playbook

**Pre-flight (before starting it):**

1. **Confirm shadow, twice.** Start with `--mode shadow` (or
   `GUARDIAN_MODE=shadow`); confirm the `GUARDIAN_START` row in
   `guardian.jsonl` says `mode: shadow`. Shadow is the default,
   but a fresh checkout or accidental restart must never silently
   become live — verify, don't assume.
2. **Set the ntfy topic** (see "ntfy setup" below) and subscribe
   the phone app *before* starting the guardian, so the first
   real alert has somewhere to go.
3. **Fill in the two share URLs on the laptop only** (never in
   the repo — `GUARDIAN_BRIDGE_URL` and `GUARDIAN_ALEXA_URL` env
   vars, or `config.py` on the laptop), and record the *observed*
   healthy status next to each (e.g. bridge `/mcp` answers 404
   with no token = alive; Alexa `/mcp` answers 401 = alive). An
   unfilled URL disables that check silently — an empty check is
   not a passing check.
4. **Set the backup-marker path** (`GUARDIAN_BACKUP_MARKER`) or
   accept that check as disabled (empty = disabled, logged not
   failed). **Proposed default (Round 10, G5):**
   `C:\Users\YOURNAME\Documents\Codex\local-ai-setup\webui-backup.marker`
   (next to `webui-backup.py`, in the Codex local-ai-setup folder
   — the same folder as the backup script, so the two can never
   disagree about location). Set it from an elevated console,
   machine-level like the ntfy vars, before creating/restarting
   the server (same restart-after-`setx` rule as G3):
   `setx /M GUARDIAN_BACKUP_MARKER
   "C:\Users\YOURNAME\Documents\Codex\local-ai-setup\webui-backup.marker"`.
   Verify after the next backup runs:
   `(Get-Item
   'C:\Users\YOURNAME\Documents\Codex\local-ai-setup\webui-backup.marker').LastWriteTime`
   — **PASS: less than 26 hours old.** In the `--once` smoke
   test, the `webui-backup` check shows `ok: true` with detail
   "backup marker X h old" (or "not configured" if unset — the
   disabled state, logged not failed).

   **Marker-write line — exact form settled (Round 11, §1.2;
   insertion point still needs the laptop read):** the probe
   reads mtime only (`probe_backup_marker`, max age 26 h, path
   from `GUARDIAN_BACKUP_MARKER`), so the line's form is fixed.
   Add to `webui-backup.py`, on the success path ONLY — after
   the final verification passes, immediately before the success
   return/exit; never in a `finally` block, never on an exception
   path, never before verification:

   `Path(os.environ.get("GUARDIAN_BACKUP_MARKER") or Path(__file__).resolve().parent / "webui-backup.marker").write_text(datetime.now(timezone.utc).isoformat() + "\n")`

   Add `import os`, `from pathlib import Path`, `from datetime
   import datetime, timezone` only if not already present.
   `Path.write_text` creates the file if missing and updates
   mtime in one call. The marker must attest *backup written
   and verified*, not merely *backup attempted*.

   **The marker attests a backup *ran*, not that it is
   *restorable* (Round 11, §1.3):** the loose-ends audit's WAL
   concern (a live plain copy of `webui.db` alone is unsafe —
   recent writes can sit in `webui.db-wal`, and the secret key
   is needed on restore) was never closed by inspection. The
   Codex task therefore includes a one-line method assessment:
   stop WebUI or sqlite `.backup` = sound; live plain copy =
   unsafe. If the method is the unsafe live-copy, the marker
   still gets added, but the method correction becomes a
   follow-up job, not part of this task — one change, one
   verification.

   **Wrapper fallback (Round 11, §1.4 — correction to Round
   10):** Round 10 rejected the task wrapper outright; that was
   too broad. A *naive* wrapper that touches the marker
   unconditionally would lie, but an **exit-code-checking
   wrapper** would not — it runs the script and touches the
   marker only if `$LASTEXITCODE -eq 0`. It is a legitimate
   fallback, not the pick: the in-script write keeps success
   truth in one place and needs no task redefinition. Use the
   wrapper only if the script has no identifiable single success
   branch — Codex should say so explicitly rather than forcing
   an in-script placement.

   **Paste-ready Codex prompt (Round 11, §1.5 — paste into a fresh Codex chat; owner: Codex,
   on the laptop; one message, one task; keep it to the current
   fix/verification only):**

   ```text
   Small task — add a backup-success marker to webui-backup.py. Read first, edit second, verify third. Do not change the backup method in this task.

   1. Read C:\Users\YOURNAME\Documents\Codex\local-ai-setup\webui-backup.py in full, and read the LocalAI-WebUI-Backup scheduled task definition (Get-ScheduledTask -TaskName 'LocalAI-WebUI-Backup' — action, triggers, settings). Report back: (a) the script's structure in 3-5 lines — where the backup runs, where the verification (integrity + hashes) runs, and where the success return/exit is; (b) in ONE line, the backup method: does it stop WebUI or use sqlite .backup (sound), or take a live plain copy of webui.db (unsafe — WAL mode means recent writes can sit in webui.db-wal)? Do not change the method — just report it.

   2. Add a marker write on the success path ONLY — after the final verification passes, immediately before the success return/exit. Never in a finally block, never on an exception path, never before verification. Exact line (adapt imports only if missing — add `import os`, `from pathlib import Path`, `from datetime import datetime, timezone` only if not already present):

      Path(os.environ.get("GUARDIAN_BACKUP_MARKER") or Path(__file__).resolve().parent / "webui-backup.marker").write_text(datetime.now(timezone.utc).isoformat() + "\n")

      The marker path default is C:\Users\YOURNAME\Documents\Codex\local-ai-setup\webui-backup.marker (next to the script). The env var GUARDIAN_BACKUP_MARKER will be set machine-level later; the line must work with it unset.

   3. If the script has no identifiable single success branch (no one place where success is decided), STOP and say so — do not force the placement. In that case the fallback is a wrapper .ps1 that runs the script and touches the marker only if $LASTEXITCODE -eq 0; report that finding instead and do not create the wrapper unasked.

   4. Verify: run the LocalAI-WebUI-Backup task once (schtasks /Run /TN LocalAI-WebUI-Backup), wait for it to finish, then confirm (a) the backup itself still passes its own verification, and (b) (Get-Item 'C:\Users\YOURNAME\Documents\Codex\local-ai-setup\webui-backup.marker').LastWriteTime is fresh (minutes old). Report the function name + line number of the marker write, any imports added, the one-line method assessment from step 1, and the marker's LastWriteTime.

   Do not touch any other file. Do not change the task schedule, triggers, or settings. Keep the change to the marker write plus any missing imports — nothing else.
   ```

   Until the Codex task lands, the check stays disabled
   (empty = disabled, logged not failed) — that is the safe
   default, not a blocker for shadow. Verification after the
   task (Session 4): with the marker fresh and
   `GUARDIAN_BACKUP_MARKER` set, the `--once` smoke test shows
   `webui-backup` `ok: true` with detail "backup marker X h old".
5. **Check the files are writable:** `guardian.jsonl`,
   `guardian_state.json`, `guardian_heartbeat.json` in the
   KeepTheTunnelFlow folder.
6. **Run `--once` first**, read the output, then start the loop:
   `python -m guardian --mode shadow --once`, then
   `python -m guardian --mode shadow`.

**A healthy shadow day (Round 10, G4 — numbers, not just
qualitative items):**

| Quantity | Expected day 1 | Command / check |
|---|---|---|
| PROBE rows | **~10,080** (7 checks × 1,440 ticks), ±10% (allows the first-tick heartbeat blip and brief downtime) | `(Get-Content guardian.jsonl \| Select-String '"event": "PROBE"').Count` — PowerShell; or `grep -c PROBE guardian.jsonl` |
| Log file size | **~1.5–2.5 MB** after day 1 (~2 MB/day) | `(Get-Item guardian.jsonl).Length` |
| Heartbeat | Timestamp moving — check twice, 60 s apart, and confirm it advances | `(Get-Item guardian_heartbeat.json).LastWriteTime` twice, 60 s apart |
| INCIDENT / WOULD_RECOVER / STILL_OPEN / BREAKER_OPEN / DAILY_CAP rows | **Zero**, or each one explained in the review note | `Select-String -Pattern 'INCIDENT|WOULD_RECOVER|STILL_OPEN|BREAKER_OPEN|DAILY_CAP' guardian.jsonl` — expect no output |
| NOTIFY_FAILED rows | Zero, or each one explained (env vars are the first suspect — see G3) | `Select-String -Pattern 'NOTIFY_FAILED' guardian.jsonl` — expect no output |

That volume (~10,000 PROBE rows/day) is expected; review with
`grep`, never by reading the raw file. There is **no log
rotation** in the code — check file size weekly:
`(Get-Item guardian.jsonl).Length` once a week. **Threshold:
investigate if the file grows by more than ~5 MB in a day**
(indicates an alert flood or a stuck incident writing rows)
**or if it is 0 bytes after an hour of running** (the guardian
is not running — check the heartbeat, not the log). Expected
steady state is ~2 MB/day, ~14 MB/week. The weekly check is the
control, and the threshold above is what makes it actionable.

- **Split-stack rule:** the WebUI check passing on `/health`
  while Ollama is down is *not* healthy — it should log
  `SPLIT_STACK` and be treated as an Ollama incident, never
  restart WebUI. (Ollama down + WebUI up = Ollama incident.)

**A day with an incident — the exact sequence to expect:**

1. `PROBE` `ok: false` with a `detail` string → `PROBE_FAIL`
   (HEALTHY → PENDING). One failure alone does nothing else.
   This is the forgiven blip.
2. Second consecutive failure → `INCIDENT` + **one**
   `high`-priority ntfy alert ("`<name>` is down:
   `<detail>`") + **one** `WOULD_RECOVER` row naming the
   exact action and target.
3. While it stays down: state stays FIRING, one `STILL_OPEN`
   row per hour — and each hourly reminder RE-ATTEMPTS the down
   alert (Round 6), so a down alert lost at incident open arrives
   at worst an hour later, while the service is still down. No
   second `WOULD_RECOVER`, no re-attempt more often than once
   per hour.
4. Recovery: first good probe → VERIFYING; second consecutive
   good probe → one `RECOVERED` row. In shadow this always
   carries `without_action: true` — the most informative row in
   the whole log, because it shows what would have been a
   wasted restart. One `default`-priority "recovered" alert
   follows.
5. Relapse while settling (VERIFYING → FIRING) reopens the
   same incident — no new `INCIDENT` row, no second
   `WOULD_RECOVER`.

**Real incident vs false positive — the discrimination test.**
For every incident, check the `detail` string and then
independent evidence, in this order:

1. **Scope:** did *all* checks fail at once? Simultaneous
   failure of localhost + edge + TCP checks means common cause
   (laptop asleep/off, Wi-Fi down, router reboot), not a
   service fault. A single check failing while the other six
   pass is a service-level signal.
2. **Direct probe:** can you reach the service directly right
   now (localhost request for Ollama/WebUI, TCP connect for
   the hub)? If the direct probe passes but the guardian's
   failed, the fault is in the probe path, not the service.
3. **Duration:** 2 failed probes then self-recovery within
   minutes is a transient until proven otherwise. Sustained
   failure across many ticks with no self-recovery is a real
   incident.
4. **Clock correlation:** failures during laptop boot,
   wake-from-sleep, phone screen-off overnight, or while
   maintenance was happening are suspect by default.
5. **Dependency:** WebUI down + Ollama down together is an
   Ollama incident (split-stack rule). A WebUI verdict in that
   situation would be wrong by construction.

### Reviewing WOULD_RECOVER verdicts — helped vs wrong

**Weekly review procedure:**

1. `grep WOULD_RECOVER guardian.jsonl` — one row per incident,
   each with `verdict: unreviewed`.
2. For each row, pull the full incident timeline by
   `incident_id`: `INCIDENT` → all `PROBE` rows →
   `RECOVERED` / `STILL_OPEN` / `BREAKER_OPEN`.
3. Apply the discrimination test above plus the evidence
   checks below, and record **one verdict per incident in a
   separate review note — NOT in `guardian.jsonl`**: `helped`
   or `wrong`, with a one-line reason and the evidence cited.
4. Count only **Ollama** verdicts toward the 2-helped / 0-wrong
   promotion gate. Alert-only checks (bridge, Alexa, backup,
   self) have no Tier 0 action, so their verdicts are "alert
   was useful" vs "alert was noise" — track them separately;
   they inform threshold tuning, not promotion.

**What "helped" means.** The service was genuinely stuck AND
the named Tier 0 action is the action that would have fixed
(or did fix, when run manually afterward) it. Required
evidence, at least two of:

- The service was still down at review time, or stayed down
  for many ticks with no self-recovery (no `RECOVERED
  without_action` row).
- The direct probe failed the same way the guardian's probe
  did (same error, same endpoint).
- Running the named action manually afterward restored the
  service, and the verify probe (`/api/tags`, `/ready`, TCP
  connect) then passed — i.e. the recovery path itself was
  proven, not just assumed.
- No external cause explains it (laptop was awake, Wi-Fi up,
  phone awake, no maintenance window).

Concrete helped example: Ollama stops answering `/api/tags` at
02:14, fails 12 consecutive probes, no self-recovery; direct
localhost request also times out; laptop was awake and
WebUI/backup checks kept passing. Verdict: helped — a
`schtasks /Run` restart is exactly the fix, and the
`WOULD_RECOVER` row proves the guardian would have fired it
~2 minutes into a real outage.

**What "wrong" means.** The restart would not have helped, or
was unnecessary. Any one of these makes it wrong:

- **Self-recovered without action.** A closing `RECOVERED` row
  with `without_action: true` is the strongest wrong signal in
  shadow: the service came back on its own, so a restart would
  have been pure churn.
- **Probe-side fault.** Timeout too tight, single Wi-Fi drop,
  tunnel 502 transient, phone Doze — the service was fine; the
  probe path failed.
- **Dependency misattribution.** A WebUI verdict while Ollama
  was down (split-stack should have suppressed it).
- **Wrong target.** MobileMCP `WOULD_RECOVER` naming
  `adb reverse` when `adb devices` showed no live device —
  the Tier 0 action aborts in that case, so the verdict could
  never have helped.
- **External cause the action can't fix.** Laptop asleep, phone
  asleep, user rebooting, maintenance — restarting a laptop
  service cannot fix a sleeping phone or a powered-off laptop.
- **Startup window.** Failures during Ollama/WebUI boot after a
  reboot: the service was starting, not stuck. Restarting a
  starting service prolongs the outage.

Concrete wrong examples: (1) Ollama fails 2 probes at 03:02
during laptop wake-from-sleep, then `RECOVERED without_action`
at 03:04 — wrong, the machine was waking up. (2) Bridge +
Alexa + MobileMCP all fire between 01:00–06:30 while the phone
is in Doze, all self-recover when the phone is picked up —
wrong as *service* verdicts (the alert was arguably still
useful as "phone asleep" information, but no restart would
have helped). (3) WebUI fails `/health` for 3 ticks while
Ollama is down — wrong if logged as a WebUI incident; the
split-stack rule should have caught it, so flag it as a rule
bug, not just a wrong verdict.

**Verdict hygiene:**

- A **quiet 14 days promotes on no-harm** — say so explicitly
  in the review note when that path is used. "No incidents" is
  not "2 helped"; it is "no evidence of harm + the action is
  a single idempotent `schtasks /Run`."
- If the first week's verdicts are mostly wrong, that is a
  **successful shadow run, not a failed one** — it has done
  its job by exposing the noise before anything was allowed to
  act. Do not promote on a calendar; promote on the count, or
  stay alert-only (alert-only-forever is a valid end state).
- Keep the policy version fixed during shadow: the code
  reviewed is the code promoted. If thresholds change, the
  verdict count restarts for the affected check.
- For the first week specifically, use the exact procedure in
  "Round 6 — two cheap mitigations + week-1 review" below
  (counts, per-incident timelines, review-note format, decision
  rule) — including what counts as normal noise and how to read
  a mostly-"wrong" week.

### ntfy setup and pre-shadow alert test

**Generating the topic.** Use the prescription already in
`config.py` — it is correct:

```bash
python -c "import secrets; print('guardian-' + secrets.token_hex(16))"
```

`secrets.token_hex(16)` = 16 random bytes = **128 bits, 32 hex
characters**, drawn from the OS CSPRNG (`os.urandom`). 128 bits
is unguessable by brute force (2^128 possibilities); never use
`random`, dictionary words, dates, or a bare word like
`guardian`. Store it in the `NTFY_TOPIC` environment variable
only — never in a message, a log line, or the repo. The guardian
reads it from the env var at import; the watchdog takes it from
the same env var (or `--ntfy-topic`). **Rotation** (if ever
leaked or spammed): generate a new topic, update the env var
wherever the guardian and the watchdog task read it,
re-subscribe the phone app, abandon the old topic. Old cached
messages remain readable to anyone who knew the old topic for
the cache window (~12 h on the free tier).

**Alert format (as implemented).** One HTTP POST to
`<server>/<topic>`, message in the body, `Title`, `Priority`,
and `Tags` headers. Priorities follow ntfy's 5-level scale
(1 min, 2 low, 3 default, 4 high, 5 max/urgent):

| Guardian event | Priority | Tags |
|---|---|---|
| Service down (one per incident) | high (4) | `guardian, down` |
| Recovered | default (3) | `guardian, recovered` |
| Breaker open / daily cap / corrupt state / watchdog both-bad | max (5) | `guardian, breaker` / `escalation` |

Messages carry service names and "down/recovered" only — no
URLs, tokens, or addresses (enforced by the `notify.py`
docstring). Max priority breaks Do Not Disturb and vibrates
repeatedly, which is why it is reserved for escalation-only.
Free-tier limits are not a practical concern here: 250
messages/day per IP, burst 60 then 1 per 5 s; the guardian sends
at most ~1 alert per incident plus one on recovery.

**Pre-shadow alert test (safe, no spam).** Do this **before**
starting the guardian loop, **in daylight** (max priority
breaks Do Not Disturb):

1. Subscribe the phone app to the new topic first (nothing can
   be received before subscribing).
2. Send one clearly-marked test message from the laptop
   (default priority): body `Guardian pre-shadow test 1 —
   please ignore`, title `Guardian test`. Confirm it arrives
   within seconds.
3. Send one high-priority test the same way. Confirm
   sound/vibration and that it looks distinct from default.
4. Exercise the guardian's **own** notify path, not just a
   manual POST — run a one-liner calling
   `guardian.notify.notify` with the real topic and a
   `pre-shadow test` message, and confirm arrival. This proves
   the env var, server, and timeout are right in the actual
   code path:
   ```bash
   python -c "import os; from guardian.notify import notify; print(notify(os.environ['NTFY_TOPIC'], os.environ.get('NTFY_SERVER', 'https://ntfy.sh'), 'Guardian pre-shadow test — notify path', title='Guardian test', priority='default', tags=['guardian']))"
   ```
   Expect `True` and the message on the phone.
5. Negative test: call notify with an empty topic — it must
   return `False` and raise nothing:
   ```bash
   python -c "from guardian.notify import notify; print(notify('', 'https://ntfy.sh', 'should not send'))"
   ```
6. Verify no topic value appears in any log: `grep` the log
   for the topic string (it should never be there;
   `notify.py` never logs it).
7. Safe watchdog test (see below): run `watchdog_once.py`
   against a stale heartbeat copy and a dead port with **no**
   `--start-command` — expect one max-priority alert and exit
   code 1, with no restart attempted.
8. Keep the test messages few and labelled. They stay in the
   topic cache (~12 h on the free tier); that is acceptable
   and not spam. Do **not** send a max-priority test at night.

### Known limitations (blind spots — not bugs to fix in this round)

**(a) `notify()` drops alerts silently when ntfy.sh is
unreachable — mitigated, not solved (Round 6).** No queue, no
retry, no local spool — by design ("a broken notification must
never break the job it is reporting on"). Two cheap mitigations
landed before shadow: (i) every failed send now logs a
`NOTIFY_FAILED` row (event, check, priority — never the topic),
so a lost alert is countable in the weekly review instead of
invisible; (ii) the hourly `STILL_OPEN` reminder now
RE-ATTEMPTS the down alert — one re-send per hour while the
incident is open, gated by the existing reminder clock. A down
alert lost at 02:14 arrives at worst on the next hourly retry,
while the service is still down. What is still NOT built,
deliberately: a persistent local outbox/queue file with replay
(the log already *is* the outbox, and ntfy has no idempotency
key, so aggressive retries would duplicate max-priority alerts
that break Do Not Disturb), a daily "alert channel alive"
self-test, and a second channel — Pushover stays on its
documented trigger only (a max-priority alert ever missed or
>5 minutes late). The watchdog has the same property: if ntfy
is down when both signals are bad, it still runs the start
command (the restart happens, silently) but no alert arrives.
**A missing watchdog alert proves nothing on its own — check
the log.**

**(b) Thread-death-without-process-death — mitigated in the
watchdog (Round 6).** The guardian runs as a daemon thread
inside KeepTheTunnelFlow. If that thread dies but the process
(and page) stays up, the heartbeat goes stale while the page
answers 200 → only one signal bad. The watchdog now ALERTS on
that branch (high priority, once per hour, once until fresh —
rate-limited by `watchdog_state.json` next to the heartbeat
file) and does NOT run the start command: restart still
requires both signals bad. Heartbeat staleness cannot tell a
dead thread from a hung one, but for an alert that distinction
does not matter — either way a human needs to look. The
internal `keepthetunnelflow` self-check has the same blind spot
from the other side: it can only report staleness if the loop is
alive to run it. Deliberately NOT built: a supervisor thread
inside KeepTheTunnelFlow polling `Thread.is_alive()` — it could
die the same way, cannot restart the process it lives in, and
adds a second thread to watch the first. Residual risk, stated
honestly: if the guardian thread dies *and* the watchdog's own
scheduled task is broken, nothing watches the watcher — the
monthly safe watchdog test is the backstop.

### Thresholds — 2 stays for shadow

**Do NOT change the threshold now.** Threshold 2 (2 consecutive
failures to open an incident, 2 consecutive successes to close)
stays for shadow; the first week's verdicts decide. Decision
rule at the first review: if **>50% of first-week verdicts are
"wrong" BECAUSE of 2-probe blips** (as opposed to phone-sleep
or startup windows, which are environmental), raise the noisy
checks to 3 before promoting; if verdicts are mostly "helped"
or "true alert", 2 stands. The 2-success close rule matches the
common `successThreshold: 2` for readiness and is the right
anti-flap hysteresis — keep it. Note the guardian has **no
in-check retry**: a single dropped packet currently costs a
full minute, whereas a retry would cost seconds — raising the
threshold is not the same trade as adding a retry. **Threshold
2 stays in Round 6; the real gap is the missing in-check
retry.** If week 1 shows 2-probe blips, adding one immediate
retry inside the probe is a better first change than raising
the threshold to 3. Neither change is made now; the week's
verdicts decide.

**First-run failure modes, ranked by likelihood on this setup:**

1. **Phone sleep / Doze (most likely, overnight).** Android
   Doze defers background network when idle with the screen
   off; on Samsung builds the wireless-ADB socket can also be
   torn down on screen lock, and the wireless-debugging toggle
   turns off after ~120 s of inactivity or on reboot. Expect
   bridge, Alexa, and MobileMCP checks to flap overnight and
   self-recover when the phone wakes. These will read as
   incidents but are **wrong verdicts for any restart** — no
   laptop-side action fixes a sleeping phone. Mitigations are
   observational in shadow (note the clock correlation); the
   structural fixes — battery-optimization exemption, keeping
   the phone charging (Doze does not engage while charging) —
   are for after shadow has proven the pattern.
2. **Tunnel 5xx transients.** A 502 means the tunnel is
   connected but the connector cannot reach the origin. A 502
   lasting >2 min will open an incident on the edge checks.
   That is arguably a *true* alert (the service is unreachable
   from outside) but the Tier 0 is alert-only, so no harmful
   action follows — record it as "true alert, not a service
   fault."
3. **Home Wi-Fi blips.** Single dropped packets, DHCP renewal,
   router reboot. One failure is forgiven by design (PENDING →
   HEALTHY on the next good probe). Only two *consecutive*
   failures open an incident, so an isolated blip costs
   nothing.
4. **Laptop sleep / wake and reboot.** All localhost checks
   fail together; the heartbeat goes stale. Correlate with
   boot/wake times before judging any verdict from those
   windows. Slow startup is a special case: Ollama/WebUI take
   time to become ready after boot, and probes during startup
   will fail — a restart verdict there would be wrong and
   would prolong the outage.
5. **Timeout too tight.** Ollama's 5 s and WebUI's 10 s
   timeouts are reasonable, but under laptop load a slow
   response reads as a failure. If verdicts show "slow probe,
   service fine," the fix is the timeout, not the threshold.
6. **The `/health` blind spot (false negatives, not false
   positives).** The WebUI *check* probes `/health`, which
   returns 200 unconditionally and does not prove readiness,
   while only the *verification* after a restart uses strict
   `/ready`. So the WebUI check may stay green while WebUI
   isn't actually ready. Shadow should watch for the reverse
   failure: WebUI unusable in the browser while the guardian
   logs `ok: true`. If that appears, the check (not the
   threshold) needs the `/ready` probe.
7. **Flapping from a genuinely sick service.** A process that
   crashes and auto-restarts periodically produces real up/down
   oscillation. That flapping is *true* and should be fixed,
   not silenced. The 24 h cap (3 successful recoveries →
   PARKED) is the guard against the guardian masking exactly
   this.

### Watchdog scheduling (Task Scheduler)

- Task name `KeepTheTunnelFlow-Watchdog`, trigger **daily,
  repeat every 5 minutes, duration indefinitely** (create a
  daily trigger, tick "Repeat task every 5 minutes", set
  duration to Indefinitely). Set "Stop the task if it runs
  longer than" generously or leave unset — the script exits in
  seconds.
- **Multiple instances: IgnoreNew** (a second run must not pile
  up if one is slow).
- **"Run whether user is logged on or not"**, with stored
  credentials — **LogonType Password, NOT S4U** ("Do not store
  password"). The Round 3 finding was that S4U breaks adb's
  keypair because the user profile doesn't load; the watchdog
  itself doesn't call adb, but the KeepTheTunnelFlow start
  command it invokes lives in the same credential context, so
  use the Password logon type for this task too.
- Action: `python.exe` with full paths, e.g.
  `watchdog_once.py --heartbeat <KeepTheTunnelFlow
  folder>\guardian_heartbeat.json --url
  http://127.0.0.1:8421/ --start-command "<start-keep-the-tunnel-flow
  command>"`. The ntfy server comes from the `NTFY_SERVER` env
  var only; the topic from `NTFY_TOPIC` (or `--ntfy-topic`).
- **How the task gets its env vars (Round 8, F10 — canonical).**
  `watchdog_once.py` accepts the topic two ways — `--ntfy-topic`
  (verified in the code: `--ntfy-topic` defaults to
  `os.environ.get("NTFY_TOPIC", "")`) — but the server **only**
  one way: `NTFY_SERVER` env var (there is **no** `--ntfy-server`
  flag; the code reads `os.environ.get("NTFY_SERVER",
  "https://ntfy.sh")` at run time). A scheduled task does **not**
  inherit env vars set in an interactive console, so setting
  `$env:NTFY_TOPIC` in a PowerShell window does nothing for the
  task. Canonical setup on the laptop, from an **elevated**
  console, before creating the task:
  ```powershell
  setx /M NTFY_TOPIC "guardian-<32-hex-chars>"
  setx /M NTFY_SERVER "https://ntfy.sh"
  ```
  (`/M` = machine-level, so every process the task launches
  inherits them, including the guardian thread inside the server
  process — the guardian reads the same two vars from the server
  process env at import. `setx` does not affect already-running
  processes; the server and watchdog tasks start fresh processes,
  so they pick the new values up on their next launch — no reboot
  needed.) Verify before relying on it: open a **fresh** console
  and run `echo $env:NTFY_TOPIC` / `echo $env:NTFY_SERVER`
  (fresh console = new process = proves the machine vars are
  visible), then run the safe watchdog test below and confirm the
  test alert arrives. If the alert never arrives, the env vars —
  not the alert code — are the first suspect. Do **not** put the
  topic in the task action string as a substitute: it would sit in
  the task definition, visible to anyone who can query the task.
  `--ntfy-topic` in the action is an acceptable belt-and-braces
  fallback only if the machine env var proves unreliable — say so
  in the session note if it is used.

**Exact registration command (Round 10, G2).** Run from an
**elevated** Windows PowerShell 5.1 console. Note the
`--start-command` quoting: the task action string carries the
whole start command in double quotes, and the `.ps1` path inside
it is escaped as `\"` (verified against `watchdog_once.py` lines
189–202: `Popen(args.start_command)` receives the string and
passes it to CreateProcess, so the `\"` becomes a literal `"`
for `powershell.exe`'s `-File` argument):

```powershell
$kttf  = 'C:\Users\YOURNAME\Documents\Codex\keep-the-tunnel-flow'
$user  = "$env:COMPUTERNAME\$env:USERNAME"
$cred  = Get-Credential -UserName $user -Message 'Password for the KeepTheTunnelFlow-Watchdog task (stored; update after any password change)'

$wdArgs = '"' + $kttf + '\watchdog_once.py" --heartbeat "' + $kttf + '\guardian_heartbeat.json" --url http://127.0.0.1:8421/ --start-command "powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File \"' + $kttf + '\start-keep-the-tunnel-flow.ps1\" -NoPrompt"'
$action = New-ScheduledTaskAction -Execute 'python.exe' -Argument $wdArgs

$trigger = New-ScheduledTaskTrigger -Daily -At 00:00
$trigger.RepetitionInterval = New-TimeSpan -Minutes 5
$trigger.RepetitionDuration = New-TimeSpan -Days 3650   # "indefinitely" in practice (10 years)
$trigger.StopAtDurationEnd = $false

$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Password

$settings = New-ScheduledTaskSettingsSet `
    -ExecutionTimeLimit (New-TimeSpan -Seconds 0) `
    -MultipleInstances IgnoreNew `
    -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -RunOnlyIfNetworkAvailable

Register-ScheduledTask -TaskName 'KeepTheTunnelFlow-Watchdog' `
    -Action $action -Trigger $trigger `
    -Principal $principal -Settings $settings `
    -User $cred.UserName -Password $cred.GetNetworkCredential().Password
```

**Verification:**

```powershell
(Get-ScheduledTask -TaskName 'KeepTheTunnelFlow-Watchdog').Principal.LogonType
# must be Password, NOT S4U
(Get-ScheduledTask -TaskName 'KeepTheTunnelFlow-Watchdog').Settings.MultipleInstances
# must be IgnoreNew
(Get-ScheduledTask -TaskName 'KeepTheTunnelFlow-Watchdog').Triggers |
    Format-List TriggerType, RepetitionInterval, RepetitionDuration
# Daily, RepetitionInterval PT5M, RepetitionDuration ~10 years
(Get-ScheduledTask -TaskName 'KeepTheTunnelFlow-Watchdog').Actions |
    Select-Object -ExpandProperty Arguments
# must contain --start-command with the .ps1 launcher, never the .bat
Get-ScheduledTaskInfo -TaskName 'KeepTheTunnelFlow-Watchdog'   # LastTaskResult 0x0
```

**Pass criterion:** all values correct, and a manual
`Start-ScheduledTask` with the page up and heartbeat fresh
returns exit 0 with "heartbeat fresh, page up — OK" and no alert.
**Failure mode:** start command pointing at the deleted `.bat` →
restarts KTTF into an exit-78 loop with an alert every 5 min
(check the Arguments string above before the first real both-bad
event).

- Timing margin: 5-min repeat vs 6-min heartbeat age gives
  **1 minute of slack** — one missed or slow run is tolerated;
  two consecutive missed runs plus a down page is what fires.
  That is the intended dead-band, not a misconfiguration.

**Pre-shadow watchdog test (safe):**

1. With the page up and heartbeat fresh: run it manually →
   expect `heartbeat fresh, page up — OK`, exit 0, no alert.
2. With a **copy** of a stale heartbeat file and `--url`
   pointed at a dead port, and **no** `--start-command`:
   expect `BOTH BAD`, one max-priority alert, exit 1, no
   restart attempted. This proves the alert path and the
   decision logic without touching any service.
3. Stale-heartbeat-alone test (Round 6): with a **copy** of a
   stale heartbeat file and `--url` pointed at the LIVE page,
   and **no** `--start-command`: expect one high-priority
   "guardian heartbeat stale" alert, exit 0, no restart
   attempted. Run it again immediately and expect NO second
   alert (once per hour). Use a throwaway `--state-file`
   (e.g. in a temp folder) so the test does not suppress a real
   stale-heartbeat alert for an hour afterward.
4. Only then wire in the real `--start-command` and create the
   scheduled task. On the first real both-bad restart, confirm the
   log shows "server restarted, page up" and the task's Last Run
   Result is 0 — since Round 7 a 1 there means the page genuinely
   did not come up, not a spurious timeout. Verify monthly afterward
   with the safe test above, and confirm the task's "Last Run Result"
   is 0 in Task Scheduler history — nothing watches the watcher.

**What happens if the guardian itself dies:**

- **Whole process dead (laptop up):** heartbeat goes stale
  *and* the page stops answering → next watchdog run (≤5 min
  later) fires: one max alert + restart attempt. Detection
  latency is at most ~5 min + the 6-min staleness window, i.e.
  **~11 min worst case** from death to restart attempt.
- **Laptop asleep/off:** nothing runs — Task Scheduler doesn't
  fire while asleep unless "Wake the computer to run this task"
  is set. On wake, the next tick catches up. Consider enabling
  the wake setting only if unattended overnight recovery is
  actually wanted; otherwise accept the gap and let the morning
  review catch it.
- **Thread death without process death:** the watchdog now
  alerts on the heartbeat-stale-alone branch (high priority,
  once per hour, once until fresh) and does not restart — see
  Known limitation (b) above. Detection latency is at most ~5
  min (next watchdog run) + the 6-min staleness window.

### Round 8 — deployment flags, open items (Dec 7, 2026; research §5)

Flags F9, F10, and F11 are fixed above (F9: wiring location in
"Run it"; F10: task env vars in "Watchdog scheduling"; F11:
canonical `python -m guardian --mode shadow --once`). The
remaining guardian flags are open items to check at deploy time,
not fixes:

- **F12 — Dependency on the user for share URLs and healthy
  statuses (open).** The two tunnel share URLs (bridge, Alexa)
  and their observed healthy statuses must come from the user's
  live setup — fill them in on the laptop only, with the observed
  status recorded next to each (see "Filling in the real URLs").
  If the shares have changed or the user no longer knows them,
  Session 4 step 3 blocks; do not guess a URL or a healthy
  status. Also: if the MobileMCP hub is still broken when shadow
  starts, label that shadow day **degraded evidence** and do not
  count bridge verdicts from it toward promotion (see the
  dependency matrix in KTTF `AUTH.md`).
  **Recovery if the URLs/statuses cannot be supplied at step 3
  (Round 10, G7):** do **not** guess a URL or a healthy status,
  and do **not** block the whole session on it. Start shadow with
  the bridge/Alexa checks **disabled** (empty URL = disabled,
  logged not failed — `config.py` leaves them empty on purpose;
  an empty check is not a passing check, and the log says so).
  Record in the session note: "degraded — bridge/Alexa checks
  disabled, URLs to be filled within the first week." Fill them
  in within the first week (with the observed healthy status
  recorded next to each); do not count any day with disabled
  checks as a clean shadow day.
- **F13 — Laptop sleep gap (open; honest limit, not a flag to
  fix).** If the laptop sleeps overnight, the guardian sleeps
  with it — no probes, no incidents, no heartbeat. A silent night
  is not evidence the phone checks were healthy; check the
  heartbeat timestamps for gaps before concluding a night was
  quiet. "Wake the computer to run this task" on the watchdog is
  a deliberate choice, not a default — decide it at task creation
  and record the choice.
  **Recovery (Round 10, G7):** two parts, both decided at
  watchdog task creation and recorded. **Decision (exact
  setting):** in Task Scheduler, the watchdog task's Settings →
  **"Wake the computer to run this task"** — check it only if
  unattended overnight recovery is actually wanted; otherwise
  leave it unchecked and accept the gap. PowerShell form (add to
  the G2 registration block if chosen): add `-WakeToRun` to the
  `New-ScheduledTaskSettingsSet` call. Record the choice in the
  session note either way — an unrecorded choice is
  indistinguishable from a forgotten one. **Morning review (exact
  commands — check heartbeat timestamps for gaps before
  concluding a night was quiet):**
  ```powershell
  (Get-Item guardian_heartbeat.json).LastWriteTime   # when did the guardian last tick?
  # Count PROBE rows in the overnight window (timestamps are ISO UTC in the log):
  Select-String -Pattern '2026-12-1[34]T0[1-6]:' guardian.jsonl | Measure-Object
  # PASS for a "quiet night": PROBE rows present through the night (~420/hour).
  # A gap with no PROBE rows = the laptop slept — a silent night is NOT evidence
  # the phone checks were healthy.
  ```

### Round 8 (Build 1) — watchdog poll-threshold fix (Dec 7, 2026; research §3)

**Changelog.** The watchdog's fire-and-verify restart poll
accepted any status `< 500` as "page up", while the initial gate
requires exactly 200. At runtime the mismatch was inert —
`urlopen` raises `HTTPError` for any 4xx/5xx before returning a
response, so the poll could only ever see a 2xx — but the code
was only harmless by accident of `urllib` behaviour, not by
design: a future reader could conclude a 404 counts as up and
introduce a real bug (a 404 from a squatter on the port declared
a successful restart). The poll now requires exactly 200, same
as the gate and same as the guardian's `probe_self`, with a
comment recording why. No runtime behaviour change for KTTF
(it answers 200 or 500, never another 2xx). Deliberately NOT
touched: `probe_http_edge`'s `< 500` in `guardian/probe.py` —
that one is deliberate and genuinely functional (its `_get()`
catches `HTTPError` and returns the code; for tunnel checks a
4xx means the tunnel chain works).

Tests: 37 → 38 (new `test_both_bad_restart_page_404_returns_1_
and_kills_launcher`: a fake server answering 404 on GET `/`
during the both-bad restart path yields rc 1 and a killed
launcher — it would pass today via the `HTTPError` path, but it
pins the intent). Full suite 38/38 + demo pass in the VM.
Also fixed in the test helper: `_pid_alive` now reads
`/proc/<pid>/stat` and treats a zombie (`Z`) as dead —
`os.kill(pid, 0)` succeeds for zombies, and the killed launcher
lingers as a zombie child of the test process until CPython
reaps it (next `Popen` creation or process exit), which made
the second kill-assertion in a run flake.

## Round 6 — two cheap mitigations + week-1 review (Dec 7, 2026)

**Changelog.** Before shadow starts, two cheap mitigations from the
Round 6 research (§5.4) landed; nothing else changed. Thresholds,
the state enum, the transition table, the split-stack rule, and
the shadow default are all untouched. Tests: **24 → 35**
(`NotifyFailureTests`, 5; `WatchdogTests`, 6); demo re-run,
still passing.

- **(a) ntfy silently dropping alerts** — `guardian/guardian.py`:
  `_alert()` now wires `notify()`'s return value through and logs
  a `NOTIFY_FAILED` row (event, check, priority — never the
  topic) on every failed send; `_maybe_remind()` now re-attempts
  the down alert on each hourly `STILL_OPEN` reminder — one
  re-send per hour while the incident is open, gated by the
  existing `last_reminder_at` clock. No new state, no background
  thread, no blocking retry in the probe loop. Deliberately NOT
  built: a persistent local outbox/queue file with replay, a
  daily "alert channel alive" self-test, a second channel
  (Pushover stays on its documented trigger only).
- **(b) Thread-death-without-process-death** — `watchdog_once.py`
  only: the heartbeat-stale-alone branch now sends one
  high-priority alert (rate-limited to once per hour / once until
  fresh, via `watchdog_state.json` next to the heartbeat file,
  `--state-file` to override) and does NOT run the start
  command. Restart still requires both signals bad — the
  both-bad safety rule is preserved exactly. Deliberately NOT
  built: a supervisor thread inside KeepTheTunnelFlow polling
  `Thread.is_alive()`.

### What to expect in week 1 — noise, mostly from the phone

The honest answer: expect a noisy week dominated by the phone,
not by Ollama. One variable swamps all the others — whether the
phone is charging overnight. Android Doze does not engage while
charging; unplugged, screen off, and idle, Doze defers background
network and can tear down the wireless-ADB socket, and the
wireless-debugging toggle itself turns off after inactivity or
reboot. The guardian probes three phone-dependent checks every
minute (bridge, Alexa MCP, MobileMCP hub); two consecutive failed
probes open an incident each.

- **Normal noisy week: roughly 5–15 incidents**, almost all
  phone-overnight (clustered 01:00–06:30, all three phone checks
  together), almost all closing `RECOVERED … without_action:
  true`, and **zero helped Ollama verdicts**.
- **Quiet week (phone charging, laptop left on, no reboots): 0–3
  incidents.** Plausible and fine.
- **A week with 25+ incidents is still "noisy", not "broken"**,
  if they are all the overnight phone cluster.
- Other expected sources: tunnel 5xx transients (0–2, minutes-long,
  edge checks only), home Wi-Fi blips (0–1 incidents; single
  `PROBE_FAIL` rows that return to HEALTHY are forgiven blips, not
  incidents), laptop sleep/wake/reboot windows (1–2 per event, all
  localhost checks together), genuinely stuck Ollama/WebUI (**0 in
  most weeks; 1 at most**).

**Normal vs. actually broken:** normal incidents cluster by clock
(overnight, boot/wake), by scope (the three phone checks together,
or all checks together), and by outcome (self-recovery within
minutes, `without_action: true`). No `BREAKER_OPEN`, no
`DAILY_CAP`, no `STATE_CORRUPT`. Broken looks different:
sustained incidents (many consecutive failed probes, no
self-recovery), single-check while the other six pass, recurrence
at the same check across days, or escalation to breaker/cap rows.
One important non-incident: **if the laptop sleeps overnight, the
guardian sleeps with it** — no probes, no incidents, no heartbeat.
A silent night is not evidence the phone checks were healthy; it
is evidence nothing was watching. Check the heartbeat file's
timestamps for gaps before concluding a night was quiet.

### Week-1 review — exact procedure

Do the review after 7 full days, in daylight, from the
KeepTheTunnelFlow folder. Work only from `guardian.jsonl`; record
verdicts in a **separate review note, never by editing the log**.
This extends the Round 5 "Reviewing WOULD_RECOVER verdicts"
procedure above with the exact commands and decision rule.

**Step 1 — Count.** Run:

```
grep -c WOULD_RECOVER guardian.jsonl          # total incidents (one row each)
grep WOULD_RECOVER guardian.jsonl | grep -o '"check": "[^"]*"' | sort | uniq -c
grep -c INCIDENT guardian.jsonl
grep -c 'without_action": true' guardian.jsonl
grep -c STILL_OPEN guardian.jsonl
grep -c BREAKER_OPEN guardian.jsonl; grep -c DAILY_CAP guardian.jsonl; grep -c STATE_CORRUPT guardian.jsonl
grep -c PROBE_FAIL guardian.jsonl             # forgiven single blips (no incident)
grep -c NOTIFY_FAILED guardian.jsonl          # lost alerts (Round 6)
```

Also confirm the guardian was actually running:
`grep -c '"event": "PROBE"' guardian.jsonl` should be roughly
10,000/day (7 checks × 1,440 ticks), and
`guardian_heartbeat.json` should have a fresh timestamp. If PROBE
rows are far below that, the week was not a real shadow week —
the review is about coverage, not verdicts.

**Step 2 — Timeline per incident.** For each `WOULD_RECOVER` row,
take its `incident_id` and pull the full timeline:

```
grep '<incident_id>' guardian.jsonl
```

Read, in order: `INCIDENT` (time, `detail`), the `PROBE` rows
(how many consecutive failures, what the `detail` strings say),
`STILL_OPEN` rows (duration), and the closing `RECOVERED` row
(`without_action: true/false`, `while_parked`).

**Step 3 — Apply the discrimination test** (Round 5 above):
scope (all checks at once = common cause, not a service fault),
direct probe (can you reach the service directly now?), duration
(2 failures then self-recovery in minutes = transient until
proven otherwise), clock correlation (boot, wake, phone
screen-off overnight, maintenance), dependency (WebUI down +
Ollama down = Ollama incident; a WebUI verdict there is wrong by
construction).

**Step 4 — Fill in the review note, one line per incident:**

```
Week 1 shadow review — <dates> — guardian v1.2, thresholds unchanged (2/2)
Total incidents: N (Ollama: n, WebUI: n, bridge: n, Alexa: n, MobileMCP: n, backup: n, self: n)
Ollama verdicts: helped H / wrong W. Alert-only verdicts (useful/noise): …
- <incident_id> <check> <time> — helped|wrong — <one-line reason + evidence, e.g. "12 failed probes, no self-recovery, direct /api/tags timed out, laptop awake">
- …
Lost alerts: <n> incidents with no matching ntfy message received (check phone vs log)
Heartbeat gaps: <times the heartbeat went stale >6 min while the laptop was awake>
Decision: <promote / stay in shadow / change thresholds — see rule below>
```

**Step 5 — Decision rule at end of week 1.** The promotion rule
is unchanged: Ollama promotes on **2 helped / 0 wrong, or 14
incident-free days**. Seven days cannot satisfy the 14-day path,
so week 1 has exactly three outcomes:

- **Promote Ollama to live-tier0** only if it already has 2
  helped / 0 wrong. (Unlikely in week 1 — a genuinely stuck
  Ollama twice in one week with zero wrong verdicts would itself
  be news.)
- **Stay in shadow another week** — the expected outcome. This is
  the default; no action needed beyond writing the review note.
- **Change thresholds before promoting** if >50% of first-week
  verdicts are "wrong" *because of 2-probe blips* (as opposed to
  phone-sleep or startup windows, which are environmental). Raise
  only the noisy checks to 3. **If any threshold changes, the
  verdict count restarts for the affected check** — the code
  reviewed is the code promoted. Do not promote on a calendar; do
  not promote because the week "felt quiet." Alert-only-forever
  remains a valid end state, and a quiet week is "no evidence of
  harm," not "2 helped" — say which path is being used,
  explicitly, in the note.

### A mostly-"wrong" first week: broken guardian, or shadow working?

**A mostly-wrong first week is the expected outcome, and it means
shadow is working as intended — provided the "wrong" verdicts
have environmental causes. It means the guardian is broken only
if the wrongness comes from the probe or the rules themselves.**
The distinction is in the reason, not the ratio. A 0-helped /
12-wrong week in which all 12 are overnight phone-Doze
self-recoveries is a successful shadow run: it has proven, before
anything was allowed to act, that restarting a laptop service
cannot fix a sleeping phone. A 0-helped / 3-wrong week in which
all 3 are probe misconfigurations is a broken guardian that must
be fixed before promotion.

| Wrong verdict | Guardian broken, or shadow working? | What to do |
|---|---|---|
| Phone slept: bridge + Alexa + MobileMCP fire 01:00–06:30, `RECOVERED without_action` when the phone wakes | **Shadow working.** Environmental cause; no laptop action could help | Keep in shadow. Note the clock correlation. Structural fixes (battery exemption, charging overnight) come *after* shadow proves the pattern — do not change the setup mid-review |
| Laptop wake/reboot: Ollama fails 2 probes at 03:02 during wake, recovers 03:04 | **Shadow working.** Startup window, not a stuck service | Keep in shadow. A restart verdict here would have *prolonged* the outage; the wrong verdict is the system catching that |
| Tunnel 502 transient: edge checks fire for 3 minutes, self-recover | **Shadow working (with a nuance).** True alert — the service really was unreachable from outside — but no Tier 0 exists for it, so record as "true alert, not a service fault," not as a restart verdict | Track alert-only verdicts separately; they inform threshold tuning, not promotion |
| Timeout too tight: `detail` shows timeout, direct probe passes, service fine | **Guardian misconfigured.** Probe-side fault | Fix the timeout (Ollama 5 s, WebUI 10 s), not the threshold. Restart the verdict count for that check |
| Split-stack failure: WebUI verdict logged while Ollama was down | **Guardian bug.** The split-stack rule should have suppressed it | Flag as a rule bug, not just a wrong verdict; fix and restart the count |
| Wrong target: MobileMCP `WOULD_RECOVER` names `adb reverse` when no live device existed | **Guardian limitation, known.** The Tier 0 aborts in that case, so the verdict could never have helped | Record as wrong; consider whether the check should suppress the verdict when no device is present |
| WebUI green in log, unusable in browser | **Check misconfigured (false negative).** `/health` lies; only verification uses `/ready` | The check, not the threshold, needs the `/ready` probe. This is the one wrongness that hides real outages — treat it as the **highest-priority fix** if it shows up |

The trap to avoid is the reverse error: concluding from a
mostly-wrong week that the guardian is useless and abandoning it.
The wrong verdicts *are* the product of week 1. The only week-1
outcome that should worry you is a week with **no incidents at
all while the services were actually flaky** (false negatives),
or wrong verdicts whose reasons all point at the probe/rules.
Count reasons, not just verdicts.

### Threshold 2 stays — the real gap is the missing in-check retry

Threshold 2 (2 consecutive failures to open, 2 consecutive
successes to close) stays; the first week's verdicts decide
whether any noisy check moves to 3, per the rule in Step 5
above. The published guidance brackets it: Gatus defaults to
failure-threshold 3 / success-threshold 2 at a 60 s interval,
Kubernetes liveness defaults to failureThreshold 3 at 10 s,
Uptime Kuma guides recommend retries 2–3 — so Guardian's close
rule (2) matches the consensus exactly, and its open rule (2) is
one failure more impatient than Gatus's default, but far more
patient in wall-clock terms (2 min vs 30 s). The trade-off that
matters most is **retry vs. threshold**: Guardian has **no
in-check retry** — a single dropped packet costs a full minute —
so its threshold of 2 is doing the work that elsewhere is split
between a fast retry (seconds) and a threshold. **If week 1
shows 2-probe blips, adding one immediate retry inside the probe
is a better first change than raising the threshold to 3** — it
filters the same blips without delaying real detection by a
minute. That change is not made in this round; it is the
first thing to consider after the week-1 review.

## Promotion ladder (do not skip steps)

Revised rule (round 3, §3.2): **promote Ollama on 2 helped / 0 wrong
verdicts, OR after 14 incident-free days (no-harm basis)** — not a
fixed two-week minimum. Count verdicts, don't calendar them: if
shadow runs quiet for two weeks there is no evidence either way, so
promote on "no evidence of harm + the action is a single idempotent
`schtasks /Run`" rather than waiting for incidents that may never
come — or explicitly decide alert-only-forever and stop paying the
review cost. Review with one command: `grep WOULD_RECOVER
guardian.jsonl`. For each row, fill in the verdict: `helped` or
`wrong`.

1. **Shadow until 2 helped / 0 wrong for Ollama, or 14 days with
   zero incidents.** Keep the per-check promotion order (Ollama
   first).
2. **Low-risk writes.** `--mode live-tier0` with only the Ollama
   check enabled (Tier 0 = one `schtasks /Run`, verified by
   `/api/tags`). Watch a week.
3. **Scoped writes.** Enable the remaining Tier 0 checks (WebUI,
   MobileMCP reverse). Bridge/Alexa stay alert-only in v1 — there is
   no safe auto-recovery for a dead tunnel chain.
4. **Never auto-execute Tier 2/3.** Share deletion and reboots stay
   manual, logged + alerted every time.

**Alert-only forever remains a valid end state.** Four of the seven
checks (phone-control bridge, Alexa MCP, backup marker, self) are
alert-only in v1 by design — there is no safe auto-recovery. Only 3
checks ever promote. If shadow shows the Tier 0 actions are rarely
needed, staying alert-only for all 7 is a success, not a failure to
promote.

## Round 7 (Build 2) — watchdog fire-and-verify (Dec 7, 2026)

**Changelog.** The watchdog's restart used `subprocess.run(start_command,
shell=True, timeout=60)` — but the start command launches a server that
runs forever, so the timeout fired on every successful start: it killed
only the direct child (`cmd.exe`) and orphaned `powershell.exe` +
`python.exe` while logging a spurious "start command failed" and
returning 1. The restart is now **fire-and-verify**: `Popen` with
`stdin/stdout/stderr=DEVNULL` and `CREATE_NO_WINDOW`, then poll
`--url` for up to 30 s (`START_VERIFY_SECONDS`). Return **0** with
"server restarted, page up (launcher pid …)" if the page answers;
return **1** with "page did not come up in 30 s" and a
`taskkill /F /T` tree-kill if it does not. The alert still fires
*before* the start attempt. Exit-code meaning changed: 1 no longer
means "a restart was attempted" — it now means "a restart was
attempted and the page did not come up"; a successful restart exits 0.
`proc.wait()` is never called on the success path (dropping the
`Popen` object closes the handle without killing the server).

Companion fix in the launcher (`start-keep-the-tunnel-flow.ps1`):
`param([switch]$NoPrompt)` guards all three `Read-Host` calls, so a
token-missing or Python-missing start under the watchdog exits
promptly with 78/1 instead of hanging on input with no console.
The watchdog's `--start-command` and the scheduled server task's
action now use `powershell.exe -NoProfile -NonInteractive
-ExecutionPolicy Bypass -File …\start-keep-the-tunnel-flow.ps1
-NoPrompt` (`-NonInteractive` is belt-and-braces so any future prompt
fails fast instead of hanging). Double-click with no flags is
unchanged — console stays open, trailing prompt still appears.

Tests: 35 → 37 (the old `test_both_bad_still_restarts`, which
asserted the `subprocess.run` call, was replaced by three
fire-and-verify tests: early-exit start returns 1 fast; page-up
returns 0 fast with the launched server alive and still answering;
page-down returns 1 and the launcher is dead afterwards). Full
suite 37/37 + demo pass in the VM. The `.ps1` itself was not run in
the VM (no PowerShell there) — its `-NoPrompt` guard needs the
laptop double-click regression check (see "What the user still has
to do").

## External watchdog

`watchdog_once.py` is the only second process. A Task Scheduler task
(`KeepTheTunnelFlow-Watchdog`, MultipleInstances IgnoreNew, repeat
every 5 min indefinitely) runs it. It checks two things: is the
guardian heartbeat fresh (< ~6 min) and does
`http://127.0.0.1:8421/` answer? If **both** are bad, it sends ONE
ntfy alert and restarts KeepTheTunnelFlow by fire-and-verify: it
launches the start command, polls the page for up to 30 s, and
returns 0 ("server restarted, page up") only if the page answers —
otherwise it tree-kills the launcher and returns 1. If only one is
bad, it never restarts. Heartbeat stale + page up
alerts (high priority, once per hour, once until fresh — rate-limited
by `watchdog_state.json` next to the heartbeat file, override with
`--state-file`; a fresh heartbeat clears the suppression, and if
the state file cannot be written the alert repeats each run —
noisy, never silent). Heartbeat fresh + page down only logs: the
guardian is ticking, so the page problem is not a dead guardian.
It never touches services and never deletes anything. It imports
`guardian.notify` for the alert; the ntfy server comes from the
`NTFY_SERVER` env var.

```powershell
python.exe watchdog_once.py `
  --heartbeat C:\Users\YOURNAME\Documents\Codex\keep-the-tunnel-flow\guardian_heartbeat.json `
  --url http://127.0.0.1:8421/ `
  --start-command "powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File C:\Users\YOURNAME\Documents\Codex\keep-the-tunnel-flow\start-keep-the-tunnel-flow.ps1 -NoPrompt"
```

## Round 7 — Session 4 deploy plan: watch window, rollback, programme order (Dec 7, 2026; research §4)

Source: Round 7 deep-research report §4.3, §4.5, §4.8, §6. The
full dependency matrix and session order live in the KTTF
`AUTH.md` ("Round 7 — Session 1 deploy plan", the central deploy
doc); this section is this build's own session plan. It does not
replace the "Round 5 — shadow readiness" playbook above — it names
the watch window and the rollback for the session, and points at
the playbook for the detail.

### ROLLBACK — read before starting (one line)

> Stop the loop (Ctrl-C if foreground, or `Stop-ScheduledTask` on
> the `KeepTheTunnelFlow-Watchdog` task), then
> `Disable-ScheduledTask` on the watchdog so it does not restart it.
> Verify no guardian process remains.

Stopping the loop is always safe and always available — that is the
point of shadow. If in doubt, stop it; the evidence in the log
survives, and restarting shadow later costs nothing. Rollback time:
2 min. State left afterwards: KTTF auth untouched and still working;
monitoring is off. No action was ever taken by the guardian, so
there is nothing to undo in the monitored services. If the deploy
corrupted the shared `server.py` (KTTF curl triple now fails):
**unwire first** — restore `server.py` from the pre-guardian backup
(or the pinned KTTF Drive zip version), restart the KTTF server via
the `.ps1` launcher, re-run the §4.1 curl triple until green, and
only then re-attempt the guardian wiring as its own step, with a
diff review of the `server.py` change before restarting. Full
removal, if ever wanted: stop loop → disable watchdog → remove/unwire
the guardian step from `server.py` → restart KTTF → re-run the §4.1
triple → archive (don't delete) the guardian log/state if it holds
the only record of a wrong verdict.

### Session 4, step 3 — F11 check before the first `--once` (Round 10, §4)

Order within step 3 (wiring): (1) copy the guardian files (G1
commands) → (2) **F11 check (this section)** → (3) fill in share
URLs → (4) `--once` smoke test. It must run **before** the first
`--once` — the `--once` run appends to `guardian.jsonl` and
creates the heartbeat/state files, so a check after it cannot
distinguish test pollution from a stale copy.

```powershell
$kttf = 'C:\Users\YOURNAME\Documents\Codex\keep-the-tunnel-flow'
Test-Path "$kttf\guardian.jsonl", "$kttf\guardian_heartbeat.json", "$kttf\guardian_state.json"
# PASS: False, False, False — that IS the verified clean state.
```

**If any returns True** (a file already exists — e.g. copied over
by mistake in the zip, or left by an earlier `--once`):

```powershell
# If a guardian/server process is running and locking the files, stop it first
# (Ctrl-C if foreground, or Stop-ScheduledTask on the watchdog task).
# Then delete:
Remove-Item "$kttf\guardian.jsonl", "$kttf\guardian_heartbeat.json", "$kttf\guardian_state.json" -ErrorAction Stop
# Re-verify:
Test-Path "$kttf\guardian.jsonl", "$kttf\guardian_heartbeat.json", "$kttf\guardian_state.json"
# PASS: False, False, False.
```

**Locked-file recovery:** `Remove-Item` on a file locked by a
running guardian/server process fails with an access error — that
is the signal to stop the loop/server first (see the commands
above), then delete. Do **not** force-delete a locked file while
the guardian is running; the running process holds the handle
and will keep appending to the deleted name on some filesystems,
or fail its next write.

**What NOT to do:** never seed or truncate the state file — an
existing-but-unparseable `guardian_state.json` is treated as
corrupt (quarantined to
`guardian_state.json.corrupt-<timestamp>.json`, a `STATE_CORRUPT`
row logged, a max-priority alert fired). Delete it; never
`New-Item`/`Clear-Content` it. An empty `guardian.jsonl` is
functionally identical to an absent one (the guardian appends; it
never reads the log), but deletion is cleaner and unambiguous —
delete all three together.

**Why it matters (Round 9 §3.4):** a stale `guardian.jsonl`
poisons the week-1 counts (`WOULD_RECOVER` starts at 2, not 0)
and the stale ollama row is a textbook "wrong" verdict — if
counted, Ollama starts shadow at 0 helped / 1 wrong and the
2-helped/0-wrong promotion gate is poisoned from day one. The
stale heartbeat is harmless after the first tick; the stale
`guardian_state.json` (`FIRING`) is neutralised on load by the
sanitiser but still says `FIRING` on disk until something changes
state.

### Smoke → soak → promote (Session 4)

Same three gates as every build: **smoke** → **soak / watch window**
→ **promote**. **Any smoke failure is ROLLBACK, not "give it five
more minutes"** — criteria decided before the deploy, not during
the incident. **Working means:** the guardian watches the live page
for a full day, logs verdicts, sends only notifications, and
executes nothing — a wrong verdict costs a message, never an action.

- **Smoke (pass = all of):** ntfy test message received **before**
  the loop starts (if it does not arrive, STOP — do not start
  shadow with a dead alert path; a guardian that cannot notify is
  worse than no guardian); single-shot rehearsal `python -m guardian
  --mode shadow --once` against the **live** page, exit 0, one verdict per probe
  in the log, zero restart/kill/edit actions, heartbeat timestamp
  fresh; loop started via the watchdog scheduled task whose start
  command is the **`.ps1` launcher, not the deleted `.bat`**.
- **Watch window — 1 full shadow day, named.** The operator stays
  available (in the sense of checking in through the day, not
  staring at the log) for the whole first shadow day. Watch for the
  first-shadow-day checklist below. **Ends with SHIP** (to longer
  shadow — see "promote" below) if the checklist is green;
  **triggers rollback** (the one-liner above) on a crash-loop, a
  stale heartbeat, or a flood of alerts.
- **First-shadow-day checklist (end of day 1, before any promotion
  decision) — Round 10, G4, numbers added:** PROBE rows ≈ 10,080
  ±10%; log file 1.5–2.5 MB; heartbeat timestamp moving; zero
  incident/verdict rows or each explained.
  - [ ] Loop still running, heartbeat fresh (not stale — the
    watchdog's heartbeat-stale-alone alert must NOT have fired
    spuriously)
  - [ ] Every verdict in the log is plausible against the live
    page (spot-check 3–5 verdicts by hand against `/api/status`)
  - [ ] Zero actions executed (grep the log for restart/kill/edit
    — expect none)
  - [ ] ntfy alerts received for every verdict the guardian claims
    to have sent; any `NOTIFY_FAILED` entry in the log is
    explained, not ignored
  - [ ] Any `STILL_OPEN` re-attempt behaved as designed
    (re-attempt logged, no duplicate action — there is no action
    to duplicate in shadow)
  - [ ] KTTF page still passes its §4.1 curl triple (guardian
    shares `server.py`; a guardian edit must not have broken auth)
- **Promote — to longer shadow, NOT to enforcement.** Shadow never
  "promotes" to taking action in this round; shadow *is* the
  deployment. Promotion is to longer shadow, on the Round 3
  evidence rule only: **2 helped and 0 wrong verdicts, or 14
  incident-free days** (see "Promotion ladder" above). Do not
  promote on a calendar; a quiet week is "no evidence of harm,"
  not "2 helped" — say which path is being used, explicitly, in
  the review note. Alert-only-forever remains a valid end state.

### Session split and order (programme-wide, Round 7 §6)

Five short sessions, ~4.5–7 hours total, after the Dec 8 deadlines
(GitLab → Leapros I-9 → Zer0Qing uninstall). **No reboot, no deploys
on Dec 8 at all.** Session 1 KTTF auth → Session 2 MobileMCP
no-reboot (Steps 0–8) → Session 3 reboot test alone (its own
session, nothing else in it) → **Session 4 guardian shadow** →
Session 5 Gmail first run. **Never merge the reboot test into
another session.** The only safe merge is Sessions 1+2, and only
after Session 1 is verified, not during it.

### Dependency matrix (condensed, Round 7 §4.5)

The only hard coupling in the whole programme is the shared
`server.py` between KTTF auth and guardian wiring (see KTTF
`AUTH.md` for the full matrix). For this build: **do not wire
guardian into a broken or half-restored `server.py`** — restore
KTTF to a verified state (Session 1 green, or rolled back) first,
then wire guardian as its own step, with a diff review and a
re-run of the §4.1 curl triple + one real phone restart. A guardian
failure doesn't block KTTF (unless it corrupted `server.py`),
MobileMCP, or Gmail. **A broken MobileMCP hub pollutes shadow
evidence:** the guardian probes the phone-control bridge over the
tunnel, so a broken hub makes bridge verdicts read "down" for the
wrong reason — **label any shadow day with a broken hub as
*degraded evidence*; do not count bridge verdicts from that day
toward promotion** (2-helped/0-wrong). Non-bridge probes (KTTF page,
Ollama, WebUI) remain valid evidence. Fix MobileMCP before treating
guardian verdicts as clean. Gmail OAuth prep blocks only itself.

## Round 8 (Build 3) — accept 1,293, retire the total-lines target, v1.2 label (Dec 7, 2026)

**Changelog.** Docs only — no code change. Round 8 research (§2)
recounted the shipped code with an AST classifier and confirmed
**1,293 lines exactly** (also matches `wc -l`): 873 code / 91 `#`
comments / 230 docstring / 99 blank. The +190 from the v1.1 trim
count (1,103) is +30 in `guardian/guardian.py` (Round 6a:
NOTIFY_FAILED logging + STILL_OPEN re-attempt) and +160 in
`watchdog_once.py` (Round 6b stale-heartbeat alerting ≈ +75–85,
Round 7 fire-and-verify ≈ +70–80; the exact split is unrecoverable
without version control — the folder is not versioned). Breakdown of
the +190 by category: code +99, `#` comments +34, docstrings +47,
blanks +10. **Decision: 1,293 is accepted as shipped.** The
total-lines target is retired — no new total-lines target is set.
The 850–950 band survives as a **code-lines** band only, and 873
code lines is still inside it with 77 lines of headroom. The
one-line rule going forward: **future additions that would push
code lines past 950 get a justification note in the changelog, not
a trim mandate. If code lines ever do breach 950, that is the moment
to re-open the sizing question — with a real model, not arithmetic.**

Per-file counts (shipped = `guardian/*.py` + `watchdog_once.py`,
excluding tests/demo/fake_service):

| File | Total | Code | Comment | Docstring | Blank |
|---|---|---|---|---|---|
| `guardian/__init__.py` | 9 | 2 | 0 | 5 | 2 |
| `guardian/__main__.py` | 46 | 24 | 0 | 15 | 7 |
| `guardian/config.py` | 95 | 49 | 26 | 13 | 7 |
| `guardian/guardian.py` | 480 | 385 | 29 | 42 | 24 |
| `guardian/notify.py` | 42 | 21 | 0 | 18 | 3 |
| `guardian/probe.py` | 174 | 125 | 3 | 27 | 19 |
| `guardian/recover.py` | 84 | 53 | 0 | 22 | 9 |
| `guardian/state.py` | 126 | 77 | 5 | 32 | 12 |
| `watchdog_once.py` | 237 | 137 | 28 | 56 | 16 |
| **Total shipped** | **1,293** | **873** | **91** | **230** | **99** |

Note: the concurrent Round 8 poll-threshold fix (a separate build)
adds 5 comment lines to `watchdog_once.py` (237 → 242), so the
files as they now stand total 1,298; code lines are unchanged at
873. The table above is the Round 8 recount baseline, before that
fix.

**Version label: v1.2.** The header now says Guardian v1.2 — the
shipped code is post-Round 7, and the v1.1 label had drifted from
the code it described. Docs-only label change: no code changed.
Historical round notes that refer to v1.1 (the Round 4 decision,
"What changed in v1.1") still say v1.1 — they describe the code as
it was then.

## What the user still has to do

1. Review this code (it is a watchdog that will one day restart
   services — read it before trusting it).
2. Fill in the two share URLs in `config.py` **on the laptop only**,
   with the observed healthy status recorded next to each.
3. Set the ntfy topic per the "Round 5 — shadow readiness" section
   above: generate it with
   `python -c "import secrets; print('guardian-' + secrets.token_hex(16))"`
   and store it in the `NTFY_TOPIC` env var only (never in a message,
   log, or repo). Do the pre-shadow alert test in that section before
   starting the guardian loop.
4. Run it in shadow until 2 helped / 0 wrong verdicts for Ollama,
   or 14 incident-free days — then promote per the ladder above.
5. Create the Task Scheduler task for `watchdog_once.py` (5-min
   repeat) once the guardian itself is running — see the "Watchdog
   scheduling" part of the "Round 5 — shadow readiness" section
   above, and run its safe pre-shadow test first (stale heartbeat
   copy + dead port, no `--start-command`).
6. Round 7 laptop checks (after the VM pass): hand-run the watchdog
   with the both-bad condition forced and confirm "server restarted,
   page up" + exit 0; check the next 5-min cycle starts nothing
   new; double-click `start-keep-the-tunnel-flow.ps1` with no flags
   and confirm the console stays open, Ctrl-C stops the server, and
   the trailing "Press Enter to close" prompt still appears.

## Copyright

Copyright © 2026 Josue Ivan Sanchez. All rights reserved.
