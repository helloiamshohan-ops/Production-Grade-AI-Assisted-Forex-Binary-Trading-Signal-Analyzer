
from binary_bot.data.types import ConnectionState, DataSourceStatus
from binary_bot.monitoring.diagnostics import DiagnosticsCollector
from binary_bot.monitoring.health import HealthMonitor
from binary_bot.monitoring.metrics import MetricsRegistry


def test_metrics_registry():
    registry = MetricsRegistry()
    registry.incr("signals_published")
    registry.incr("signals_published")
    registry.gauge("price", 1.1)
    with registry.timeit("analysis"):
        sum(range(10))
    snapshot = registry.snapshot()
    assert snapshot["counters"]["signals_published"] == 2
    assert snapshot["gauges"]["price"] == 1.1
    assert snapshot["timers"]["analysis"]["count"] == 1


def test_health_monitor_connection():
    monitor = HealthMonitor()
    monitor.from_connection(ConnectionState(status=DataSourceStatus.READY))
    assert monitor.overall_healthy()
    monitor.from_connection(
        ConnectionState(status=DataSourceStatus.BROKER_DISCONNECTED, error="login failed")
    )
    assert not monitor.overall_healthy()


def test_diagnostics_suppression():
    collector = DiagnosticsCollector()
    collector.suppression("EURUSD", "M1-1", "material conflict")
    entries = collector.recent(category="signal_suppressed")
    assert len(entries) == 1
    assert "material conflict" in entries[0].message


def test_diagnostics_export(tmp_path):
    collector = DiagnosticsCollector()
    collector.record("test", "hello", context={"a": 1})
    path = collector.export(tmp_path / "diag.json")
    assert path.exists()
    assert "hello" in path.read_text()
