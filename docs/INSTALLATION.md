# Installation

## System requirements

- Windows 10 or Windows 11, 64-bit.
- MetaTrader 5 terminal installed and logged in to your broker.
- ~300 MB free disk.
- The five pairs available on your broker.

## Option A — prebuilt executable

1. Go to the [Releases](../../releases) page.
2. Download `BinaryBot-<version>-win64.zip`.
3. Extract to a folder such as `C:\BinaryBot`.
4. Run `BinaryBot.exe`.

The executable is **unsigned**. Windows SmartScreen may show a warning; choose
"More info → Run anyway" if you trust this build. See
[RELEASE_PROCESS.md](RELEASE_PROCESS.md) for the code-signing path.

No Python installation is required.

## Option B — run from source

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[mt5]"
python -m binary_bot.main
```

## First run

1. Start MetaTrader 5 and log in **inside MT5**.
2. Add the five pairs to Market Watch.
3. Start Binary Bot.
4. Open **Settings → MT5**:
   - leave **Terminal path** empty for auto-detection, or browse to `terminal64.exe`;
   - optionally enable auto-start (the app will only launch MT5 if you approve);
   - map any broker-specific symbol names under symbol overrides.
5. Check the **MT5** page: status, broker, server, last tick, symbol mapping.
6. Wait for the first M1 boundary. The dashboard shows per-pair data health.

## Data location

All runtime data lives under `%LOCALAPPDATA%\BinaryBot`:

```
BinaryBot\
  binary_bot.db
  config\config.toml
  logs\
  diagnostics\
  backups\
```

The installation folder is never written to at runtime.

## Uninstall

Delete the application folder and `%LOCALAPPDATA%\BinaryBot`. No registry keys
or services are installed.

## Troubleshooting

See [TROUBLESHOOTING.md](TROUBLESHOOTING.md).
