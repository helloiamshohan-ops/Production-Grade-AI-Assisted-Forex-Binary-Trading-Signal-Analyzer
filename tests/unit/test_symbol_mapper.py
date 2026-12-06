from binary_bot.data.symbol_mapper import SymbolMapper, canonical_from_broker


def test_canonical_from_broker():
    assert canonical_from_broker("EURUSD.a") == "EURUSD"
    assert canonical_from_broker("EURUSDm") == "EURUSD"
    assert canonical_from_broker("EURUSD_RAW") == "EURUSD"


def test_resolve_prefers_plain_symbol():
    mapper = SymbolMapper()
    resolved = mapper.resolve(("EURUSD",), ("EURUSD.a", "EURUSD", "EURUSDm.raw"))
    assert resolved["EURUSD"] == "EURUSD"


def test_resolve_handles_suffix():
    mapper = SymbolMapper()
    resolved = mapper.resolve(("EURUSD", "GBPUSD"), ("EURUSD.a", "GBPUSDm"))
    assert resolved == {"EURUSD": "EURUSD.a", "GBPUSD": "GBPUSDm"}


def test_unresolved_reported():
    mapper = SymbolMapper()
    mapper.resolve(("EURUSD", "XAUUSD"), ("EURUSD",))
    assert mapper.unresolved == ["XAUUSD"]


def test_override():
    mapper = SymbolMapper({"EURUSD": "EURUSD.pro"})
    resolved = mapper.resolve(("EURUSD",), ("EURUSD", "EURUSD.pro"))
    assert resolved["EURUSD"] == "EURUSD.pro"
