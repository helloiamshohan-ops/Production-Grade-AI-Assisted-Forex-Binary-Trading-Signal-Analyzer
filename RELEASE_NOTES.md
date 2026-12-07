# Binary Bot — Release Notes

## What this is

Binary Bot is a **signal-only** Windows desktop application that reads market
data from a local MetaTrader 5 terminal and presents research CALL/PUT signals
for a one-minute horizon. It **never places trades** and never controls a
broker account.

## What this is not

- Not financial advice.
- Not a guarantee of profit or accuracy.
- Not a replacement for your own analysis and risk management.

## Installation

1. Extract `BinaryBot-<version>-win64.zip`.
2. Run `BinaryBot.exe`.
3. Ensure MetaTrader 5 is installed and logged in.
4. Check **Settings → MT5** for the terminal path and symbol mapping.

The executable is **unsigned**; Windows SmartScreen may warn. Choose "More info
→ Run anyway" if you trust this build.

## Requirements

- Windows 10/11 64-bit
- MetaTrader 5 terminal with a broker login
- The five pairs available on your broker (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD)

## Known limitations

- Signals are research output, not execution.
- The MT5 feed is the reference feed; your execution platform may differ.
- Strategy activation is gated by documented acceptance criteria. Strategies
  that fail validation are disabled or labelled research-only.
- Live-market validation requires a real MT5 terminal and a live session.

## Controlled beta status

0.1.0 is a **controlled beta**. Before any consideration of production use, the
live-terminal validation in `docs/WINDOWS_BETA_VALIDATION.md` must be executed
and the gates in `docs/BETA_EXIT_CRITERIA.md` must be met with written sign-off.
Strategy performance results are reported per data source (`mt5` vs synthetic
fixtures) with Wilson 95% intervals and a stated break-even rate at the assumed
payout. No result shown by the app or in the beta report is a forecast of
future performance, and nothing in this release implies an edge or profit.

## Verification

See `provenance.txt` for build commit, timestamp, and runner. Tests run in CI
on Ubuntu and Windows.
