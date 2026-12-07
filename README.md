# Binary Bot — AI-Assisted Forex Binary Trading Signal Analyzer

> **Signal-only software. Binary Bot never places trades, never touches your
> broker account, and never automates another platform.** It reads market data
> from your local MetaTrader 5 terminal, runs five independent quantitative
> strategies, and presents validated CALL/PUT research signals for a 1-minute
> horizon. You decide whether and how to act on them.

[![CI](https://github.com/helloiamshohan-ops/Production-Grade-AI-Assisted-Forex-Binary-Trading-Signal-Analyzer/actions/workflows/ci.yml/badge.svg)](https://github.com/helloiamshohan-ops/Production-Grade-AI-Assisted-Forex-Binary-Trading-Signal-Analyzer/actions/workflows/ci.yml)

---

## ⚠️ Risk disclosure (read first)

- Binary options and leveraged Forex trading carry a **high risk of losing
  your entire stake**. Most retail accounts lose money.
- This software provides **research signals, not financial advice**, and makes
  **no guarantee of accuracy or profit**. Any strength score shown is a
  labelled research score, not a probability of winning.
- Historical/backtested performance does **not** predict future results.
- The MT5 feed is the signal **reference feed**. Your execution platform may
  use different prices and timing, which changes real outcomes.
- Past win rates are not break-even: with a typical 70–85% payout you need a
  win rate above roughly 54–67% just to break even before costs.

---

## Features

- **Read-only MT5 integration** — discovers your terminal, connects to the
  running instance, and streams live ticks and M1 candles. No credentials
  requested, no order APIs used.
- **Five pairs monitored concurrently** — EURUSD, GBPUSD, USDJPY, USDCHF,
  AUDUSD, each with an independent analysis context.
- **Five independent strategies** — market structure/price action,
  trend/momentum/acceleration, volatility/regime, liquidity/key-levels, and
  quantitative statistical patterns. Each has a documented hypothesis and is
  validated separately.
- **Strict one-minute candle synchronisation** — pre-computes before the
  boundary using only point-in-time data, then publishes with true latency.
- **Conservative signal validation** — data-quality gates, regime suitability,
  conflict resolution, and one-signal-per-pair-per-candle deduplication.
- **Reproducible research** — point-in-time backtester with explicit
  first-observable-price expiry settlement, deterministic fixture regression,
  bootstrap uncertainty, plus walk-forward and calibration analysis modules.
- **Premium dark PySide6 dashboard** — pair cards, live feed, history,
  strategy monitor, performance, MT5 diagnostics, settings.
- **Local SQLite persistence** — signals, evaluations, snapshots, metrics,
  events, with migrations, WAL, retention and backup/restore.
- **No paid services, no telemetry, no cloud.**

## System requirements

- Windows 10 or Windows 11, 64-bit.
- MetaTrader 5 terminal installed and logged in to your broker.
- The five pairs available on your broker (symbol names may differ; the app
  maps them and reports any it cannot find).
- ~300 MB free disk for the app and its database.

## Installation (end user)

1. Download `BinaryBot-<version>-win64.zip` (or the single-file EXE) from the
   [Releases](../../releases) page.
2. Extract to a folder of your choice (e.g. `C:\BinaryBot`).
3. Run `BinaryBot.exe`.
4. On first run the app creates its database and logs under
   `%LOCALAPPDATA%\BinaryBot`.
5. Open **Settings → MT5** and confirm the terminal path, or leave it on
   auto-detect.
6. The dashboard shows connection status per pair. **No MT5 terminal running?
   The app reports it clearly and produces no signals.**

> The executable is currently **unsigned**, so Windows SmartScreen may warn
> you. Choose "More info → Run anyway" if you trust the source. See
> [docs/RELEASE_PROCESS.md](docs/RELEASE_PROCESS.md) for the code-signing path.

## MT5 setup

1. Install MT5 from your broker.
2. Log in **inside MT5** (the app does not ask for your broker password).
3. Add the five pairs to Market Watch (or ensure they are available).
4. Enable **Algo Trading** is *not* required — the app only reads data.
5. Keep MT5 running. The app will connect to the existing terminal; it can
   optionally launch MT5 if you enable that in Settings.

## Usage

1. Launch Binary Bot.
2. Watch the five pair cards: price, regime, active strategies, data health.
3. Signals appear in the **Live Signal Feed** at the start of each M1 candle.
4. Each signal shows pair, direction, entry price, intended expiry, triggered
   strategy, supporting strategies, strength score, and publication latency.
5. Use **History** to search, filter, sort, and export past signals.
6. Use **Strategy Monitor** to see each engine's current evaluation.
7. Use **Performance** for real calculated statistics from recorded outcomes.
8. Act on signals manually on your own platform — the app never trades.

## Signal explanation

A published signal contains: signal id, pair, direction, signal time, candle
time, entry observation price, intended expiry, triggered strategy, supporting
strategies, regime, data-quality status, research strength score, a short
explanation, publication latency, and validity status.

Example: *"CALL — market structure bullish, momentum expansion detected,
volatility regime acceptable, statistical confirmation passed."*
(Actual text is generated from real evaluation results, not templates.)

## Supported symbols

Canonical pairs: `EURUSD`, `GBPUSD`, `USDJPY`, `USDCHF`, `AUDUSD`.
Broker suffixes such as `EURUSD.a`, `EURUSDm`, `EURUSD_raw` are detected and
mapped automatically; unmapped pairs can be set manually in Settings.

## Troubleshooting

| Symptom | Likely cause | Action |
|---|---|---|
| "MT5 not installed" | Terminal not found | Install MT5 or set path in Settings |
| "MT5 not running" | Terminal closed | Start MT5, or enable auto-start |
| "Broker disconnected" | MT5 not logged in | Log in inside MT5 |
| "Symbol unavailable" | Broker naming | Map the symbol in Settings |
| "No recent ticks" | Market closed / stale feed | Check session; wait for market |
| "Insufficient history" | New broker/terminal | Let it collect, or load history in MT5 |
| No signals, health OK | All gates suppressing | Check Strategy Monitor for reasons |

More detail in [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md).

## Limitations

- Not a broker execution tool; signals are research output only.
- MT5 retail tick volume is not centralized exchange volume; liquidity
  observations are inferred price behaviour, not order flow.
- Strategy activation is gated by documented acceptance criteria; strategies
  that fail validation are labelled research-only or disabled.
- External platform execution results are never assumed or mixed into MT5
  backtest statistics.

## Build from source

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md). Short version:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev,mt5]"
pytest
python scripts/build_windows.py
```

## Project status

Verified on every push:

- `ruff check src tests scripts` — clean.
- `mypy src` — clean (94 source files).
- `pytest` — **183 passed, 2 skipped**. The GUI test module skips where Qt /
  `libGL` is unavailable, and the MT5 lifecycle test skips where no terminal is
  installed. Both run on the Windows CI runner.
- CI — lint/type-check, Ubuntu tests with coverage, Windows tests (unit,
  strategy, research, integration, GUI), Windows PyInstaller packaging smoke
  with EXE validation, dependency audit, secret scan.
- Research regression — deterministic fixture backtest must reproduce identical
  results across runs (`scripts/run_fixture_regression.py`).

Not yet validated in this environment: a live MetaTrader 5 session (no terminal
on the build host) and a code-signed release. See
[docs/RELEASE_PROCESS.md](docs/RELEASE_PROCESS.md).

**Latest independent audit:** [docs/FINAL_RELEASE_AUDIT.md](docs/FINAL_RELEASE_AUDIT.md)
(2026-12-06). It re-verified the whole tree, fixed five HIGH findings — explicit
first-observable-price expiry settlement, live outcome resolution, backtest/live
history alignment, exponential-backoff reconnection, and Market Watch symbol
subscription — and recommends **controlled beta**, not a production release.
The final PR review ([docs/FINAL_PR_REVIEW.md](docs/FINAL_PR_REVIEW.md)) verified
fix integration, workflow preservation and Actions permissions; it does not
authorise a merge or a release by itself.

**Controlled beta:** [docs/WINDOWS_BETA_VALIDATION.md](docs/WINDOWS_BETA_VALIDATION.md)
is the live-terminal validation runbook; [docs/BETA_EXIT_CRITERIA.md](docs/BETA_EXIT_CRITERIA.md)
defines the four-track, human-sign-off conditions for even *considering*
production. Live MT5 data and synthetic fixtures are kept distinct everywhere,
and strategy performance results are reported per source with Wilson 95%
intervals — never pooled, never extrapolated.

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Requirements](docs/REQUIREMENTS.md)
- [Development](docs/DEVELOPMENT.md)
- [Strategies](docs/STRATEGIES.md)
- [Backtesting](docs/BACKTESTING.md)
- [Installation](docs/INSTALLATION.md)
- [User guide](docs/USER_GUIDE.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)
- [Release process](docs/RELEASE_PROCESS.md)
- [Final release audit](docs/FINAL_RELEASE_AUDIT.md)
- [Final PR review](docs/FINAL_PR_REVIEW.md)
- [Windows beta validation](docs/WINDOWS_BETA_VALIDATION.md)
- [Beta exit criteria](docs/BETA_EXIT_CRITERIA.md)
- [Security](SECURITY.md)

## License

MIT — see [LICENSE](LICENSE). Trading risk remains entirely yours.
