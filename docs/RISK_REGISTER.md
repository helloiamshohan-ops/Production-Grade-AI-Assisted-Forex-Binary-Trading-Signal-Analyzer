# Risk Register

| ID | Risk | Likelihood | Impact | Mitigation | Owner |
|---|---|---|---|---|---|
| R1 | MT5 unavailable in dev sandbox → live path unvalidated | High | High | Fixture + synthetic-feed tests; Windows CI smoke test; explicit "not validated live" disclosure | Data/QA |
| R2 | Look-ahead bias in indicator/strategy code | Medium | Critical | Point-in-time snapshot API; tests asserting no future rows; code review | Quant |
| R3 | Repainting signals | Medium | High | Candle-id keyed publication; immutable decisions; tests for duplicate/out-of-order events | Quant |
| R4 | GUI freeze during analysis | Medium | High | Worker threads + bounded queues; GUI polls snapshots; self-contained Qt widget test (no pytest-qt dependency) | GUI |
| R5 | Broker symbol naming variance | High | Medium | Fuzzy symbol mapping with user override; explicit missing-symbol reporting | Data |
| R6 | Tick/candle timestamp confusion (server vs local vs UTC) | Medium | High | Single UTC canonical type; conversion only at boundaries; tests | Data |
| R7 | Strategy overfitting / selection bias | High | High | Pre-registered acceptance criteria; OOS + walk-forward; bootstrap CIs; research-only gating | Quant |
| R8 | False performance claims | Medium | Critical | Metrics computed only from recorded outcomes; no static numbers; calibration required for probability | Quant/PM |
| R9 | SQLite corruption on crash | Low | High | WAL, busy timeout, transactions, integrity check, backup/restore | Storage |
| R10 | Dependency vulnerability / supply chain | Medium | Medium | Pinned lock file, SHA-pinned actions, pip-audit, secret scan, least privilege | Security/DevOps |
| R11 | PyInstaller hidden imports / missing DLLs | Medium | Medium | Spec with explicit hiddenimports, Windows CI build, smoke test | Packaging |
| R12 | Unbounded memory/queues | Medium | Medium | Bounded buffers, retention, periodic trim, monitoring | Core |
| R13 | Windows clock change breaks scheduling | Low | Medium | Clock-change detection + re-anchor; boundary from MT5 time | Sync |
| R14 | External platform price divergence invalidates outcomes | High | Medium | MT5 labelled as reference feed; no external price assumption; user-recorded outcomes kept separate | Quant |
| R15 | libGL missing in Linux sandbox blocks local GUI test | High | Low | GUI validated on Windows runner; GUI tests skip gracefully locally | QA |
| R16 | Unsigned executable triggers SmartScreen | Certain | Low | Disclose unsigned status; document code-signing path | Release |

## Decision log (key engineering decisions)
- **Raw `sqlite3` instead of SQLAlchemy.** Justification: zero ORM hidden
  behaviour, full control over transactions/WAL, smaller dependency surface,
  easier audit. Repository layer isolates the API.
- **Custom indicator implementations instead of `pandas-ta`.** Justification:
  deterministic, auditable, no look-ahead by construction, avoids a large
  transitive dependency.
- **Synthetic feed confined to `data.synthetic_feed` and tests.** Justification:
  enables deterministic CI without MT5 while making fake data impossible to
  mistake for live data (explicit `source="synthetic"` labelling).
- **Event bus + snapshot state instead of direct GUI callbacks from workers.**
