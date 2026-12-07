# Troubleshooting

## Connection states

| State | Meaning | What to do |
|---|---|---|
| `not_installed` | No `terminal64.exe` found | Install MT5, or set the path in Settings → MT5 |
| `not_running` | Terminal installed but closed | Start MT5, or enable auto-start (with approval) |
| `disconnected` | `initialize()` failed | Restart MT5; check it is logged in |
| `broker_disconnected` | MT5 has no broker connection | Log in inside MT5 |
| `symbol_unavailable` | A pair is not offered | Map the broker symbol in Settings |
| `stale_data` | No recent ticks | Check market session / broker feed |
| `insufficient_history` | Too few M1 candles | Wait, or download history in MT5 |
| `market_closed` | Outside trading hours | Wait for the session |
| `ready` | Data flowing | Nothing |

## No signals

Open **MT5 → diagnostics**. Every suppression has a reason. The most common:

- `no candidate prepared` — no strategy aligned; this is normal in quiet markets.
- `material conflict` — opposing signals of comparable weight; suppressed by design.
- `data quality … below …` — ticks stale or history thin.
- `regime … unsuitable` — abnormal volatility/spread.
- `no tick observed within …s of boundary` — the M1 candle could not be confirmed
  (thin market or feed gap); the app will not invent a candle.
- `duplicate candle …` — one signal per pair per candle.

## GUI is frozen

The GUI polls a snapshot on a timer; workers never block the Qt thread. If it
still freezes: export diagnostics, note the time, and restart. Report the issue
with the log attached.

## Database errors

- The database lives at `%LOCALAPPDATA%\BinaryBot\binary_bot.db` (WAL mode).
- Use **Tools → Backup database** before any manual intervention.
- If it is corrupted, restore the latest backup from
  `%LOCALAPPDATA%\BinaryBot\backups`.

## Symbols not found

Brokers suffix symbols. The app tries exact, prefix, and contains matching and
prefers the plainest name. If it still fails, set an explicit override in
Settings → MT5 or edit `config.toml`:

```toml
[mt5.symbol_overrides]
EURUSD = "EURUSD.a"
```

## Candle alignment looks off

Since v0.1.0-beta.2 the connector auto-detects the broker's clock mode and
offset from live tick epochs (see the `data.tick_diagnostics` `tick_diag` log
lines and the `Detected MT5 broker server clock` startup message). If
timestamps are still off by a whole number of hours — e.g. a US broker whose
server clock is **behind** UTC and therefore undetectable from ticks, or you
launched while the market was closed — pin the offset in
`%LOCALAPPDATA%\BinaryBot\config\config.toml`:

```toml
[mt5]
server_utc_offset_hours = 2.0   # e.g. +2.0 / +3.0 forex Europe, -5.0 US (EST)
```

Restart the app and verify the `tick_diag` lines show `result=accepted`.

If your **warm-up history spans the broker's DST transition** and candles
before it look one hour off, set the broker's calendar rule (live ticks are
not affected):

```toml
[mt5]
broker_dst_rule = "eu"   # or "us"; replaces \u00b1 1 h across the seam
```

Without the rule the connector never guesses — it logs a seam warning and
leaves the pre-transition rows at the current offset (documented limitation).

## Synthetic mode

`--synthetic` is development-only. Every record is tagged `synthetic` and the
configuration validator refuses it unless explicitly enabled. Never trade from
synthetic output.

## Getting help

Export diagnostics and attach `logs\binary_bot.log`. Never include credentials.
