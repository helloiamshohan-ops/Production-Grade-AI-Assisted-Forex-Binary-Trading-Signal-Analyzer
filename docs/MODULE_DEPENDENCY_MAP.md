# Module Dependency Map

Arrows mean "may import". Cycles are forbidden.

```
binary_bot.main
  └─ core.application
       ├─ core.lifecycle
       ├─ core.event_bus
       ├─ core.exceptions
       ├─ config.settings ── config.defaults ── config.validation
       ├─ utils.logging · utils.paths · utils.helpers
       ├─ storage.database ── storage.migrations ── storage.repositories
       ├─ monitoring.health · monitoring.diagnostics · monitoring.metrics
       ├─ data.market_feed
       │    ├─ data.mt5_connector ── data.mt5_discovery
       │    ├─ data.symbol_mapper
       │    ├─ data.data_validator
       │    ├─ data.candle_builder
       │    ├─ data.historical_data
       │    └─ data.synthetic_feed        (tests / explicit dev mode only)
       ├─ synchronization.clock · time_sync · candle_scheduler · latency_monitor
       ├─ strategies.strategy_manager
       │    ├─ strategies.base
       │    ├─ strategies.{structure,momentum,volatility,liquidity,statistical}_strategy
       │    └─ indicators.{volatility,momentum,structure,statistics,liquidity}
       ├─ signals.generator ── signals.models
       │    ├─ signals.validator
       │    ├─ signals.conflict_resolver
       │    ├─ signals.deduplicator
       │    └─ signals.publisher
       └─ gui.app
            ├─ gui.dashboard
            ├─ gui.pages.*
            ├─ gui.components.*
            ├─ gui.dialogs.*
            └─ gui.theme.*
```

## Cross-cutting rules
- `gui` → snapshots/commands only; never imports `data.mt5_connector` directly.
- `strategies` → `indicators` only; never imports `signals` or `gui`.
- `signals` → `strategies` results via typed DTOs; never mutates strategy state.
- `data` → no `strategies`, `signals`, or `gui`.
- `storage` → no `gui`; all writes are repository-based.
