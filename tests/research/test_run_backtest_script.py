from pathlib import Path

from scripts.run_backtest import load_candles, run_backtest_file

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "eurusd_m1_sample.csv"


def test_load_candles_from_fixture():
    candles = load_candles(FIXTURE, "EURUSD")
    assert len(candles) == 240
    assert candles[0].symbol == "EURUSD"
    assert candles[0].time.tzinfo is not None


def test_run_backtest_file_reports(settings, capsys):
    exit_code = run_backtest_file(str(FIXTURE), settings)
    captured = capsys.readouterr()
    assert exit_code == 0
    assert "Backtest Report" in captured.out


def test_run_backtest_missing_file(settings):
    assert run_backtest_file("does_not_exist.csv", settings) == 2
