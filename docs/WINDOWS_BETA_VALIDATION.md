# Windows Controlled-Beta Validation (M1 / five pairs / MT5, read-only)

**Applies to:** Binary Bot v0.1.0 controlled beta.
**Audience:** The person who will run the app on a real Windows machine with a
MetaTrader 5 terminal (typically the beta coordinator or a trusted tester).
**Purpose:** Establish, with written evidence, that the app works correctly on
Windows with a live (demo or small-risk) MT5 session — before anyone talks
about production readiness. This document does **not** establish profitability,
does **not** authorise real-money trading, and does **not** replace the exit
criteria in [BETA_EXIT_CRITERIA.md](BETA_EXIT_CRITERIA.md).

Binary Bot is **signal-only**. MT5 is used read-only. No step in this document
buys, sells, opens, or closes anything. If any step would do so, stop and
report it — it is a defect.

---

## 0. Ground rules for the session

1. Use a **demo account** where possible. A live account must never be used
   unless the beta exit criteria have been met and were explicitly accepted.
2. Never click *Trade* or *New Order* in MT5 during this validation. The app
   never asks you to.
3. Keep **live MT5 data** and **synthetic fixtures** separate at all times.
   Synthetic mode exists for development and tests only; every live check below
   uses the real `mt5` source. The beta log (`signal_events` table) tags every
   row with its `source`; the performance report always prints exactly one
   source and never pools them.
4. Record wall-clock times for anything that looks wrong (a stuck badge, a
   missing signal). Timestamps in diagnostics are UTC.
5. Take screenshots and keep the diagnostics file at the end (Part 12).
   These are the beta evidence, and they are what the exit criteria consume.
6. Do not edit `%LOCALAPPDATA%\BinaryBot\binary_bot.db` by hand. Use
   **Tools → Backup database** first if anything needs intervention.

---

## 1. Prerequisites

| Item | Requirement | Verification |
|---|---|---|
| OS | Windows 10 or 11, 64-bit | `winver` |
| MT5 | MetaTrader 5 terminal installed, logged in (demo preferred) | Launch MT5, File → Login to Trade Account |
| Pairs | EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD available on your broker | MT5 → Market Watch shows them |
| Python | 3.11.x (only for running from source; not needed for the EXE) | `python --version` |
| Disk | ~300 MB free | — |
| Network | Outbound to the broker server (no other outbound needed) | — |

If your broker uses suffixed symbols (e.g. `EURUSD.a`), note the exact Market
Watch names before you start — Part 5 needs them.

---

## 2. Install and launch

### Option A — prebuilt EXE (preferred for testers)

1. Obtain `BinaryBot-0.1.0-win64.zip` from the release page. The EXE is
   **unsigned**; SmartScreen may warn. Only proceed if you trust the source of
   the build.
2. Extract to a folder you own, e.g. `C:\BinaryBot`.
3. Run `BinaryBot.exe`.

### Option B — from source (for engineers)

```powershell
git clone <repo-url> BinaryBot
cd BinaryBot
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[mt5]"
python -m binary_bot.main
```

### Install checklist

- [ ] The window title bar shows `Binary Bot 0.1.0`.
- [ ] No import error appears (e.g. a missing `MetaTrader5` module). If the
      GUI refuses to start with `GUI unavailable: PySide6/Qt could not be
      loaded`, the install is broken — reinstall and see
      [DEVELOPMENT.md](DEVELOPMENT.md). Do not run with `--synthetic` as a
      substitute for a live session.
- [ ] The status bar shows `Ready`.

---

## 3. Environment diagnostic (one command, machine-readable)

```powershell
python -m binary_bot.main --diagnose
```

(EXE equivalent: `BinaryBot.exe --diagnose` if invoked with the flag; otherwise
rely on the in-app diagnostics in Part 12.)

Expected (indicative, not exhaustive):

```
Binary Bot - environment check
================================================
Python: 3.11.x
Platform: Windows-...
Dependencies:
  numpy: ok (...)
  pandas: ok (...)
  scipy: ok (...)
  pydantic: ok (...)
  PySide6: ok (...)
  pyqtgraph: ok (...)
  MetaTrader5: ok (...)
Configuration:
  Data source: mt5
  Symbols: EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD
  Database: C:\Users\<you>\AppData\Local\BinaryBot\binary_bot.db
  Terminal path: (auto-detect)          # or your configured path
```

- [ ] `MetaTrader5: ok`. If it says `MISSING`, `pip install MetaTrader5` into
      the environment you are using, or use the EXE build.
- [ ] Data source is `mt5`, **not** `synthetic`.
- [ ] The five symbols are listed.
- [ ] The database path is under `%LOCALAPPDATA%\BinaryBot`.

**Fail:** any `MISSING` dependency that the app needs → stop, fix, re-run.

---

## 4. MT5 terminal: detection, launch, and connection

Do this **with MT5 closed first**, then with MT5 running.

### 4.1 Detection with the terminal closed

1. Close MT5 entirely (check the tray icon — MT5 sometimes keeps running).
2. Start Binary Bot.
3. The MT5 page (or the dashboard header) must report a non-live status:
   `not_running` (terminal installed) or `not_installed` (no `terminal64.exe`
   found). It must **not** show `ready`.
4. **Expected behaviour:** Binary Bot logs a connection event and shows a
   non-live badge; it does not generate signals.

### 4.2 Launch / connect with MT5 running

1. Start MetaTrader 5 and log in **inside MT5** (Server/Login/Password).
2. Wait for the Market Watch panel to show live bid/ask for the five pairs.
3. Start Binary Bot (or restart it).

### 4.3 Terminal path

Binary Bot auto-detects `terminal64.exe` in the default install locations and
via the registry. If detection fails:

1. Open **Settings → MT5 → Terminal path**, click **Browse…**, and select
   `C:\Program Files\MetaTrader 5\terminal64.exe` (or your custom path).
2. Close and reopen Settings, or **restart the app** — most settings apply on
   restart, and the page says so.

- [ ] MT5 page → **Terminal** shows the full path to `terminal64.exe`.
- [ ] **Broker** and **Server** show your broker and server name (not `—`).
- [ ] **Server UTC offset** shows a plausible value (e.g. `+2.0h`, `+3.0h`).
      If it shows `—`, leave it empty (auto) and rely on the candle-timestamp
      anchoring; see
      [TROUBLESHOOTING.md](TROUBLESHOOTING.md#candle-alignment-looks-off).
- [ ] Status badge shows `ready` (green) or `market_closed` outside session
      hours — never `ready` while MT5 is actually disconnected.

### 4.4 Connection states you may legitimately see

| State | Meaning | Action |
|---|---|---|
| `ready` | Login + feed OK | Continue |
| `market_closed` | Logged in, market shut | Wait for the session |
| `not_running` / `not_installed` | Terminal not up / not found | Start MT5 / fix path |
| `disconnected` | `initialize()` failed | Restart MT5 |
| `broker_disconnected` | MT5 not connected to broker | Log in inside MT5 |
| `stale_data` | No recent ticks | Check session hours / broker feed |
| `symbol_unavailable` | A pair is not offered | Part 5 |
| `insufficient_history` | Not enough M1 candles | Wait or download history in MT5 |
| `error` | Unexpected failure | Part 12, report |

---

## 5. Verify the five pairs and the Market Watch subscription

Brokers frequently suffix symbols (`EURUSD.a`, `EURUSD.pro`, `EURUSD_i`).

1. In **MT5 → Market Watch**, confirm exact names for EURUSD, GBPUSD, USDJPY,
   USDCHF, AUDUSD.
2. In Binary Bot → **MT5** page, read the **Symbol mapping** table:
   - Left column: canonical name (what the app uses).
   - Right column: broker symbol it resolved to.
   - Status: `mapped`.
3. If any pair shows unresolved or missing, symbol overrides are configured
   via the **configuration file** (there is no symbol-override field in the
   GUI today):
   1. Edit `%LOCALAPPDATA%\BinaryBot\config\config.toml`:
      ```toml
      [mt5.symbol_overrides]
      EURUSD = "EURUSD.a"
      ```
      (`config.toml` must live in the config directory, i.e. it overrides the
      defaults — see [INSTALLATION.md](INSTALLATION.md) for the exact path on
      your machine.)
   2. **Restart the app**, then re-check the mapping table.
4. **Subscription:** at startup Binary Bot explicitly subscribes every resolved
   pair via `symbol_select()` so MT5 streams ticks for symbols absent from an
   *already-open* Market Watch. Verify in the log file (Part 12): there is an
   info line for the symbol subscription, and no `symbol_select failed` error.
   The diagnostics bundle (`diagnostics_*.json`) records
   `subscribed N/N pairs to tick streaming` if any pair failed to subscribe.

- [ ] All five pairs show `mapped` with the correct broker symbol.
- [ ] Diagnostics shows `subscribed 5/5 pairs` (or no subscription warning).
- [ ] The log contains no `symbol_select failed` lines.

**Fail:** any unresolved pair → the app cannot publish signals for it; map it
before proceeding, or report it.

---

## 6. Live tick freshness

With MT5 running and the market open:

1. Watch the dashboard pair cards for ~30 seconds.
2. Each card must show:
   - a **price** that changes at least every few seconds during liquid hours;
   - **last tick** within ~10 seconds of "now" (UTC);
   - a data-health value, not `missing tick` / `invalid tick`.
3. In the **MT5** page, **Last tick (UTC)** must advance between refreshes.
4. Cross-check the price against MT5 Market Watch — they should match to the
   broker's quote precision. (Small differences due to bid price selection are
   expected; the app uses the **bid**.)

- [ ] All five cards show ticking prices.
- [ ] No card is stuck with a stale `last tick` (> 10 s old) for more than a
      few minutes during liquid hours.
- [ ] If a pair legitimately goes quiet (illiquid hour or spread spike), the
      card reports it (`stale_data` / quality below threshold) and **no signal
      is published** for that pair. That is correct behaviour, not a bug.

### 6.1 Timestamp forensics (added for the v0.1.0-beta.1 defect)

Every tick is logged as one structured line on the `data.tick_diagnostics`
logger (visible in the console and in `%LOCALAPPDATA%\BinaryBot\logs\binary_bot.log`).
Watch it live with:

```powershell
Get-Content "$env:LOCALAPPDATA\BinaryBot\logs\binary_bot.log" -Wait |
  Select-String "tick_diag"
```

Example for a UTC+3 broker (e.g. most MetaQuotes servers in Europe):

```
... | data.tick_diagnostics | tick_diag symbol=EURUSD raw_time=1765053600 raw_time_msc=1765053600123 time_mode=server-clock offset_h=+3.00 interpreted_utc=2026-12-06T09:00:00.123+00:00 local_display=2026-12-06T15:00:00.123+06:00 now_utc=2026-12-06T09:00:00.200+00:00 age_ms=77 future_diff_ms=-77 result=accepted reason=-
```

Read it left to right: `raw_time`/`raw_time_msc` are the exact epochs the
terminal returned; `time_mode`/`offset_h` are what the connector concluded
(`server-clock` = broker wall clock carried as a Unix epoch, corrected by the
detected offset; `native-utc` = terminal reports true UTC epochs);
`interpreted_utc` is the internal UTC instant everything (validation, candles,
strategies) uses; `local_display` is the Windows local wall clock, display
only; `age_ms`/`future_diff_ms` are signed millisecond deltas vs `now_utc`;
`result` is `accepted` or `rejected` with the validator's `reason`.

- [ ] The five pairs log `result=accepted` ticks with `age_ms` in the hundreds
      to few-thousand range during liquid hours.
- [ ] `time_mode=server-clock` with a whole/half/quarter-hour `offset_h`
      (e.g. `+2.00`, `+3.00`) — most forex brokers. The startup log must show
      `Detected MT5 broker server clock` or `offset pinned by config`.
- [ ] Any line with `result=rejected` — note the `symbol`, `reason` and the
      surrounding `Detected ...` / `re-detected` warnings, and attach them to
      the issue. Do not "fix" it by deleting logs.
- [ ] If your broker is US-based (server clock **behind** UTC, e.g. UTC-5) or
      you launched while the market was closed (no tick to measure), the
      connector deliberately stays in `native-utc` and ticks look stale by
      hours. Pin the offset in `%LOCALAPPDATA%\BinaryBot\config\config.toml`:
      ```toml
      [mt5]
      server_utc_offset_hours = -5.0   # your broker's offset; +2.0 / +3.0 typical
      ```
      Restart and re-check. Do **not** work around it by expecting
      freshness warnings to disappear on their own.
- [ ] To silence the per-tick line: `tick_diagnostics = false` under `[mt5]`.
- [ ] Timestamps everywhere in the UI (cards, MT5 page, History, beta log) are
      shown in Windows local time; stored values are UTC. Spot-check: open the
      History page and confirm `Signal time` matches your local wall clock.

**Report back:** the exact `tick_diag` lines for all five pairs, the startup
`Detected MT5 ...` / `offset ...` lines, and the broker + server names from
the MT5 page. These one-line diagnostics are the evidence for whether the fix
holds on your machine — unit tests alone cannot establish it.

### 6.2 Historical candles and broker DST (audit additions for the fix build)

The official MetaQuotes Python documentation states that terminal time data
are UTC; observed broker behavior (and our own diagnostics) show the broker
*server wall clock* carried inside Unix-shaped epoch fields. Binary Bot
therefore does not trust either claim — it detects the offset empirically per
terminal and converts per row. Historical candles spanning a broker DST
transition are assigned per-segment offsets; the ambiguous autumn hour is
resolved from raw epochs, and the skipped spring hour (a Sunday with no
candles) is only corrected with a configured calendar rule. Nothing is ever
dropped, invented, or reordered.

**Requirements for the tester (mandatory):**

1. **Windows automatic time sync must stay ON** (Settings → Time & language
   → Date & time → "Set time automatically" = On). A PC clock running behind
   UTC by a broker-plausible whole or quarter hour cannot be told apart from
   a broker server clock using MT5 data alone. If that happens, native-UTC
   data is re-tagged as broker-server time; trade ordering and strategy
   logic are unaffected, but wall-clock session features and every local
   display shift by the same skew. After launch, confirm the
   `Detected MT5 broker server clock (+X.XX h)` startup line matches your
   broker's known offset (ask your broker; most European brokers run +2/+3).
   If it does not match, your PC clock or the broker's published offset is
   the culprit — pin `server_utc_offset_hours` and investigate.
2. **For exact historical candles across a broker DST transition**, set the
   calendar rule under `[mt5]` in `%LOCALAPPDATA%\BinaryBot\config\config.toml`:
   ```toml
   broker_dst_rule = "eu"   # EU: last Sun Mar 2026-03-29 → last Sun Oct 2026-10-25
   # broker_dst_rule = "us" # US: 2nd Sun Mar → 1st Sun Nov (needed only with a pinned negative offset)
   ```
   EU brokers: `"eu"`. Without a rule, warm-up candles from before the last
   broker DST transition may be stamped ±1 h (live ticks and their validation
   are unaffected; candle order is preserved). With the rule, winter/summer
   segments are converted exactly and the duplicated fall-back hour is
   resolved from the raw epoch step-back.
3. **Broker DST transition days.** The broker moves its clock exactly 1 h.
   At the **spring** transition you may see **one rejected tick per symbol**
   (`reason=future timestamp`) before the re-anchor adopts the new offset —
   this is the anti-future protection working, not a defect, and it
   self-recovers on the next poll. At the **autumn** transition ticks look
   up to 1 h stale until the periodic re-check (≤300 s) adopts the new
   offset, then freshness recovers. Do not disable future-timestamp
   validation, do not enlarge its tolerance, and do not delete the logs —
   attach them to the issue instead.
4. **`keeping the previous offset` in the log** means the connector measured
   the broker clock 2 h or more (quarter/half/hour aligned or not) away from
   the active offset. A DST move is exactly 1 h, so anything larger is
   refused loudly rather than applied silently. If the broker genuinely
   re-based its server clock, set `server_utc_offset_hours` to the new value;
   do not assume corruption without checking the broker's announcement.
5. **Closed-market launch.** With no live tick there is no evidence of the
   broker clock. The connector stays in `native-utc` until the first live
   tick, or until warm-up sees forming bars (the queried bound now looks
   ahead, so a broker ahead of UTC is still detected from candles). If the
   market is closed, candle timestamps in that window may be off by the
   broker offset and stored candles are **not** retroactively re-stamped
   (by design — stored history is never rewritten silently). Pin
   `server_utc_offset_hours` before launch if you need exactness then.
6. **The detected offset must agree across all five pairs.** One terminal,
   one broker clock. If one pair detects a different offset than the others,
   the symbol's history is corrupt — capture the logs and attach them.
7. **Ticks emitted earlier are never re-stamped** when the offset later
   changes. Detected offsets apply only to subsequently received data.
8. After the fix build runs once, capture: the full startup sequence, the
   first 20 `tick_diag` lines per pair, any `re-detected` / `keeping the
   previous offset` warnings, and one History page screenshot showing local
   wall-clock times. Unit/integration tests cannot establish any of this on
   your machine.

**When automatic detection is reliable — and when it is not (summary):**

| Situation | Detection outcome | Action required |
|---|---|---|
| European/Asian broker, clock ahead of UTC (≥ +0:15), market open | Detected on first tick (or from warm-up forming bars) | None |
| European broker on pure UTC winter time (GMT, offset +0.00) | Indistinguishable from native UTC — correct anyway | None |
| Launch while market closed (no ticks at all) | Cannot detect; stays `native-utc`; forming-bar lookahead applies only once a bar exists | Pin `server_utc_offset_hours` if exactness is needed immediately |
| US-based broker, clock behind UTC (e.g. −5.00) | Undetectable from ticks by design (indistinguishable from stale) | Pin `server_utc_offset_hours = -5.0` — mandatory |
| PC clock behind UTC by 15/30/45/60 min/+ whole hours | Aligned skews are indistinguishable from a broker offset (quarter-hour test cannot reject them); trade logic unaffected, wall-clock displays shifted | Keep Windows time sync ON; pin offset if PC clock is compromised |
| Broker moves clock exactly ±1 h at DST | Re-anchored automatically (1 h clamp); spring may reject 1 tick first | None |
| Broker re-bases its clock by ≥ 2 h (never a DST move) | Refused loudly (`keeping the previous offset`) | Pin `server_utc_offset_hours` if the re-base is real |
| Multi-season history fidelity (pre-transition candles ±1 h) | Spring seam undetectable from candle data without a calendar | Set `broker_dst_rule = "eu"` / `"us"` |
| Custom/exotic offset not a multiple of 15 minutes | Legitimately rejected as "not a broker offset"; kept `native-utc` + warning | Report to broker; pin offset explicitly |

Explicitly pinning `server_utc_offset_hours` bypasses detection entirely and
is always honoured (config wins). Auto-detection exists for convenience, not
as a guarantee; when in doubt, pin.

---

## 7. M1 candle synchronisation and publication latency

### What the engine does (so you can verify it)

- Before each M1 boundary (e.g. 14:03:00), a worker pre-computes candidates
  using only data **before** the boundary.
- The signal is **published only after a tick confirms the new minute has
  started**. If no tick confirms it within the tolerance window, the signal is
  **suppressed** with a reason — never back-filled or fabricated.
- `publication_latency_ms = (observed_time − boundary) × 1000` is recorded per
  signal; signals whose latency exceeds `signals.max_publication_latency_seconds`
  (default 8 s) are marked `late` but still recorded.
- One signal per pair per candle, enforced by the deduplicator.

### How to verify

1. Keep the app running for at least **three full M1 boundaries** during a
   liquid session (e.g. 14:00–14:03 UTC).
2. On the **History** page, check the grid:
   - `Signal time` is **after** the boundary, never before it.
   - `Latency` is a small number (typically 0–3000 ms); `validity` is `valid`.
   - `Candle ID` looks like `M1-YYYYMMDDTHHMMZ` and each pair appears at most
     once per candle.
3. On the **MT5** page or in the log, the boundary/publish lines show the
   observed candle time.
4. In the diagnostics bundle (Part 12), `beta_events_by_source.mt5` rows carry
   `boundary_utc`, `cutoff_utc`, `publication_latency_ms`, and `created_at`.
   `created_at` must never be earlier than `boundary_utc`.

- [ ] At least one signal (or a suppression with a reason) exists per active
      pair per boundary you watched.
- [ ] No signal is timestamped **before** its candle boundary.
- [ ] Published signals have `validity = valid` within the 8 s budget (log the
      observed latencies in the session notes — see Part 13).

**Fail:** a signal timestamped before the boundary, or a latency consistently
above 8 s with no `late` flag → capture the diagnostics bundle and stop.

---

## 8. Connection interruption and recovery

Perform this **once per pair set** (it affects all five). Do it during a live
session if safely possible; otherwise any time MT5 is running.

### 8.1 Broker-side drop (simulate)

1. Note the current time (UTC) and the status badge.
2. In MT5, **File → Login to Trade Account → disconnect**, or close MT5
   entirely.
3. Watch Binary Bot for up to 2 minutes:
   - the badge transitions to `disconnected` / `not_running`;
   - the log shows `Reconnect monitor` attempts with exponential backoff
     (1 s → 2 s → 4 s → … capped at 60 s, max 12 attempts, then parked at the
     capped delay);
   - **no signals are published** while disconnected (fail-closed by design);
   - existing unresolved signals remain `UNRESOLVED` in the beta log — they are
     **not** guessed.
4. Reconnect MT5 (re-login / restart the terminal).
5. Watch for recovery:
   - badge returns to `ready`;
   - the log shows `Reconnected to market data source`;
   - symbols are re-subscribed and history re-warmed automatically
     (`on_recovered`);
   - `connection_events` (in diagnostics bundle) show the lost/restored
     transitions.

### 8.2 Network drop (optional, engineers)

Disable the network adapter briefly, observe the same transitions, re-enable,
and confirm recovery. Do not do this on a machine you cannot reconnect.

- [ ] Disconnect detected and badged within ~10 s (poll interval + reader
      timeout).
- [ ] Reconnect happens automatically without an app restart.
- [ ] After recovery, the next M1 boundary produces a signal/suppression as
      usual.
- [ ] No order/execution API was invoked at any point (there is none — verify
      nothing in MT5 shows a trade).

**Fail:** app never recovers without restart, or publishes signals while
disconnected → report with the diagnostics bundle.

---

## 9. Application restart and SQLite persistence

1. With some signals (or suppression events) already recorded, close Binary Bot
   via **File → Exit** (or the window close button if "confirm on exit" is
   disabled).
2. Reopen the app.
3. Check:
   - **History** page still lists the previous signals (from
     `%LOCALAPPDATA%\BinaryBot\binary_bot.db`).
   - **Performance** page shows the same totals as before the restart.
   - The beta log still contains earlier `PUBLISHED` rows with their
     `signal_id`, and unresolved ones remain `UNRESOLVED` until a qualifying
     tick is observed.
   - A fresh signal at the next boundary appends (not replaces) rows.
4. **Backup:** Tools → **Backup database** creates
   `%LOCALAPPDATA%\BinaryBot\backup_<UTC timestamp>.db` (a full, consistent
   SQLite copy next to the live database). Verify the file exists and has a
   non-zero size.
5. **Restart integrity:** on startup the app runs `PRAGMA integrity_check`; if
   the database is corrupt the app refuses to start and says so. To test (only
   on a throwaway copy): copy the backup, truncate it, point the app at the
   copy — it must fail loudly, not silently corrupt. **Do not corrupt your real
   database.**

- [ ] History/Performance persist across restart.
- [ ] Backup file is created and non-empty.
- [ ] After restart, no duplicate publication for the same
      `(pair, candle_id)` (deduplicator is persistent).

---

## 10. GUI responsiveness and Windows scaling

### 10.1 Responsiveness

1. While monitoring is active, click through **Dashboard → History →
   Strategies → Performance → MT5 → Settings**. Each page must render within
   ~1 s of click.
2. Resize the window continuously from minimum (1280×800) to full screen. The
   layout must not glitch into permanently broken states; tables remain
   scrollable.
3. Open the **History** page with ≥ 500 rows and apply filters (pair, status,
   date range). The table updates without freezing the window.
4. Watch **Task Manager → Details → BinaryBot.exe**: memory should plateau
   (deque-bounded feeds); CPU should be modest (readers poll at ~2 Hz per
   symbol).
5. Leave the app running for **at least 60 minutes** and re-check the History
   count and memory usage. No unbounded growth is expected.

### 10.2 Display scaling

Repeat the launch at three Windows display-scale settings
(**Settings → System → Display → Scale**):

| Scale | What to check |
|---|---|
| 100% | Baseline layout |
| 125% | Text not clipped; tables columns fit; buttons clickable |
| 150% | Dialogs (export, about, confirm-exit) fully visible; no cut-off buttons |

- [ ] No page shows clipped text or unreachable buttons at any of the three
      scales.
- [ ] The 100/125/150% screenshots are attached to the beta report.

### 10.3 DPI-awareness note

The EXE is built with PyInstaller; if the packaged binary renders blurry at
125/150%, note the exact scale and monitor. Do not attempt to fix DPI by
changing system settings — record it as an issue.

---

## 11. Signal outcomes and the controlled-beta log

Outcomes are settled by the **outcome resolver** using the **first valid tick
at or after the signal's expiry** (entry + 60 s). Nothing is guessed; a signal
with no qualifying tick stays `UNRESOLVED` and is retried.

### 11.1 What gets recorded per candidate (all sources)

Every eligible candidate, plus every rejection/suppression, is written to
`signal_events` with: pair, candle_id, boundary_utc, cutoff_utc, status
(CANDIDATE/REJECTED/SUPPRESSED/PUBLISHED/RESOLVED/UNRESOLVED), source
(`mt5` | `synthetic`), direction, strength, confidence, regime, data_quality,
reason, triggered_strategy, supporting_strategies, publication_latency_ms,
signal_id, entry_price, entry_time_utc, expiry_time_utc, exit_price,
exit_time_utc, resolved_at_utc, outcome. Per-strategy results go to
`strategy_evaluation_events`.

### 11.2 Read the report (never combine sources)

```powershell
cd C:\BinaryBot   # or your source checkout
python scripts\performance_report.py --source mt5 --payout 0.80
python scripts\performance_report.py --source mt5 --json --output beta_report.json
```

The report prints: candidate/rejected/suppressed counts; total/resolved/pending;
CALL/PUT split; win rate (ties excluded) with a Wilson 95% CI; break-even at
the **assumed payout** (e.g. 0.80 → 0.5556); expected value per unit staked;
and slices by pair, strategy, and market regime. It always carries a
"no profitability claim" banner and **never** merges `mt5` with `synthetic`.

- [ ] `--source mt5` works after a live session.
- [ ] `--source synthetic` returns a "no events" error or a clearly-labelled
      fixture report — **never** a combined number.
- [ ] The report's overall win rate is computed only from `WIN`/`LOSS` rows
      (ties excluded), and the CI is shown alongside it.

### 11.3 Interpretation rules (mandatory)

- A 60% win rate on 12 signals is **not evidence** of anything. Sample size
  and the Wilson interval travel together or not at all.
- The break-even rate depends on the payout your broker's binary platform
  actually pays. The app defaults to 0.80 (break-even 55.56%). If your
  platform pays less, the break-even is higher.
- **Do not** use the report to claim the app is profitable, and do not
  re-tune strategies against it during the beta — that is overfitting.

---

## 12. Export the diagnostic bundle (the beta artefact)

1. Menu **Tools → Export diagnostics…** (or the button on the **MT5** page).
2. Choose a destination, e.g. `Documents\BinaryBot-beta\diagnostics.json`.
3. The bundle contains:
   - in-memory diagnostic/suppression entries (recent reasons, capped);
   - `connection_events` — connect/lost/restored transitions with timestamps;
   - `beta_events_by_source` — the recent beta event rows **grouped by
     source** (`mt5`, `synthetic`, …), never pooled.
4. File logs also live at `%LOCALAPPDATA%\BinaryBot\logs\` (rotating). Keep
   the newest two during a beta incident.
5. Attach **both** the diagnostics bundle and the performance report to the
   beta issue. Redact nothing — there are no credentials in these files by
   design (the app never stores any).

- [ ] Bundle exported and non-empty.
- [ ] Bundle contains `connection_events` and `beta_events_by_source`.
- [ ] `logs\` contains today's `binary_bot.log` (or the configured name).

---

## 13. Session evidence sheet (fill in, attach to the issue)

```
Date (UTC):                       Tester:                    Windows build:
Broker / server:                  Account type: demo / live  Server UTC offset:
App build (EXE SHA-256 or commit):                            Source: mt5

Environment:  MetaTrader5 ok  numpy/pandas/scipy ok  data source: mt5
Terminal path:                    Symbols mapped: 5/5  Subscription: 5/5

Tick freshness (observed): EURUSD ___s  GBPUSD ___s  USDJPY ___s  USDCHF ___s  AUDUSD ___s

M1 boundaries observed:            Latencies (ms):                Signals published:
Suppressions and reasons:

Disconnect/recovery test:  drop detected at ___  recovered at ___  auto re-subscribe: yes/no
Restart persistence:       history kept yes/no   backup file created yes/no

GUI: 100% ok/issue   125% ok/issue   150% ok/issue   60-min soak: mem ___ MB, leaks? yes/no

Performance report (--source mt5): total ___  resolved ___  pending ___  win rate ___ (CI ___-___)
Break-even at payout ___:          Regime split attached as: beta_report.json

Issues found (numbers, severities):
Overall verdict: PASS / FAIL / PARTIAL
```

---

## 14. Pass criteria for this validation run

All of the following must hold for a run to be marked **PASS**:

1. Environment diagnostic reports a fully working MT5/Python stack.
2. All five pairs mapped and subscribed.
3. Live ticks fresher than 10 s during liquid hours on all five pairs.
4. At least three observed M1 boundaries with no signal timestamped before its
   boundary, and latencies within the 8 s budget (or correctly flagged `late`).
4b. Windows automatic time sync is ON; the startup `Detected MT5 broker server
   clock` offset matches the broker's known offset (or `server_utc_offset_hours`
   is pinned); `broker_dst_rule` is set when historical fidelity across a
   broker DST transition matters; no `keeping the previous offset` warnings
   remain unexplained.
5. Disconnect detected and automatic recovery with re-subscription — no app
   restart required.
6. Restart persistence of history/performance; backup works.
7. GUI responsive; scaling pass at 100/125/150%.
8. Diagnostics bundle + performance report exported, attached, and showing
   `mt5`-only results.
9. No order/trade/position API invoked anywhere (there is no such code path).

A **FAIL** on items 1–5 or 9 blocks progression. A FAIL on 6–8 blocks sign-off
but not diagnosis. Any issue found must be logged before the beta can exit —
see [BETA_EXIT_CRITERIA.md](BETA_EXIT_CRITERIA.md).

---

## 15. What this validation does *not* establish

- Profitability, accuracy, or any edge. The report is descriptive, not a
  guarantee.
- Correctness of your **execution platform's** prices, slippage, payout or
  expiry. Binary Bot signals are generated from MT5 data only.
- Readiness for real-money use. Controlled beta → production is governed by
  [BETA_EXIT_CRITERIA.md](BETA_EXIT_CRITERIA.md) and is not automatic.
