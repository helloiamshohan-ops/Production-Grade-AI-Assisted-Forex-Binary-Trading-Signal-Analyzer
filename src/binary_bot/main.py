"""Binary Bot entry point."""

from __future__ import annotations

import argparse
import sys


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="binary-bot",
        description=(
            "AI-assisted Forex binary options signal analyzer. "
            "Signal-only: never places trades."
        ),
    )
    parser.add_argument("--version", action="version", version="%(prog)s 0.1.0")
    parser.add_argument(
        "--config",
        default=None,
        help="Path to a TOML configuration file.",
    )
    parser.add_argument(
        "--synthetic",
        action="store_true",
        help="Use the synthetic development data source (never for live use).",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run without the GUI (engine only). Useful for diagnostics.",
    )
    parser.add_argument(
        "--diagnose",
        action="store_true",
        help="Print an environment diagnostic report and exit.",
    )
    parser.add_argument(
        "--backtest",
        default=None,
        help="Run a backtest over a CSV file of M1 candles and print a report.",
    )
    return parser


def _apply_overrides(settings, args) -> object:
    data_source = settings.data_source
    signals = settings.signals
    if args.synthetic:
        from binary_bot.config.settings import DataSourceSettings, SignalSettings

        data_source = DataSourceSettings(source="synthetic")
        signals = SignalSettings(
            **{**signals.model_dump(), "allow_synthetic_source": True}
        )
    return settings.model_copy(update={"data_source": data_source, "signals": signals})


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    from binary_bot.config.settings import load_settings

    try:
        settings = load_settings()
        settings = _apply_overrides(settings, args)
    except Exception as exc:  # noqa: BLE001
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    if args.diagnose:
        from scripts.environment_check import environment_report

        print(environment_report(settings))
        return 0

    if args.backtest:
        from scripts.run_backtest import run_backtest_file

        return run_backtest_file(args.backtest, settings)

    if args.headless:
        from binary_bot.core.application import Application

        application = Application(settings, headless=True)
        application.start()
        print("Binary Bot engine running (headless). Press Ctrl+C to stop.")
        try:
            import time

            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        finally:
            application.stop()
        return 0

    try:
        from binary_bot.gui.app import run_gui
    except ImportError as exc:
        print(
            "GUI unavailable: PySide6/Qt could not be loaded "
            f"({exc}). On Windows, reinstall the packaged app.",
            file=sys.stderr,
        )
        return 3

    return run_gui(settings)


if __name__ == "__main__":
    raise SystemExit(main())
