# Changelog

All notable changes to `hajarkanan` are documented in this file.

## [0.1.0] - 2026-12-23

### Added
- **Daily BSJP/BPJS ONNX Pipelines (FCA-Filtered, Official BEI Targets)**:
  - Causal `+-10%` FCA/PPK detector (`compute_causal_fca_flag`) with backward `merge_asof` carry-forward when `bars_daily.parquet` lags behind `bars_1h.parquet`.
  - Feature engineering and training (`bsjp_bpjs_features.py`, `bsjp_bpjs_train.py`, `run_bsjp_bpjs.py`, `run_bsjp_bpjs_daily.py`) for `bsjp_idx_09` (`16:00->09:00`), `bsjp_idx_c2c` (`16:00->16:00`), and `bpjs_clean_16` (`10:00->16:00`) using HGB/LightGBM/XGBoost ensembles exported to ONNX.
  - Multi-timeframe v3 (`ihsg.py`, `ihsg_features.py`, `mtf_features.py`, `mtf_train.py`) using external IHSG regime gating (avoiding date-memorization leakage inside trees) and v4 1H 69-feature ensemble (`v4_features.py`, `v4_onnx.py`, `train_v4_and_backtest.py`).
- **30-Day Shadow Monitor & Rp 3M Multi-Stock Allocator**:
  - Profit-locked shadow ledger engine (`paper_track.py`, `run_paper_monitor.py`, `.github/workflows/paper_monitor.yml`) with Wilson 95% CI, day-equal win rate, profit factor, and conservative SL-wins-ties accounting.
  - Whole-lot (100 shares) BEI simulators (`sim_3m_portfolio.py`, `sim_3m_multi.py`) covering `K=1..30` and `all_e05` / `all_e10` / `all_pos` across all 225 liquid symbols strict OOS.
- **BEI Tick-Aligned Trade Plan (Entry At / BEP / Stop Loss / TP1 / TP2)**:
  - Added `ml/src/hajarkanan_ml/trade_plan.py` and `web/src/lib/tradePlan.ts` reusing BEI 5-tier tick rounding, ARA/ARB bounds, and round-trip fee (`0.15%` buy + `0.25%` sell) break-even math.
  - Default SL/TP levels are explicit ATR-14 risk templates (`ASSUMED`, derived from `VERIFIED` OHLCV bars), interactively editable by the operator.
- **TradingView-Style Chart & GitHub Pages Static Dashboard (`pages/`)**:
  - Modular static site (`pages/index.html`, `pages/style.css`, `pages/chart.js`, `pages/app.js`, `pages/data.json`, `pages/candles.json`) powered by `ml/scripts/build_pages_site.py` and `.github/workflows/bsjp_bpjs_pages.yml`.
  - Dual-engine chart renderer: TradingView Lightweight Charts v4 (online CDN) with automatic high-DPI Canvas TradingView-style fallback (offline), plus TradingView Live Embed toggle (`IDX:{SYMBOL}`) and direct external link.
  - Integrated multi-stock Rp 3M simulation tab, clickable live picks (`225` emiten), and OOF/shadow ledger tab.
- **SvelteKit Stock Detail Overlay (`web/`)**:
  - Added `TradePlanOverlay.svelte` inside `CandlestickChart.svelte` and `TradePlanCard.svelte` on `/app/stocks/[symbol]`.

### Cleaned & Fixed
- Enforced `<= 400` lines per handwritten source file across `ml/`, `backend/`, `web/`, and `pages/`.
- Ignored root `.ruff_cache/` and runtime `data/models/*.json` manifests in `.gitignore`.
- Resolved `ruff` lints, TypeScript `vite.config.ts` warnings, Svelte 5 `{@const}` warnings, and `CandlestickChart.svelte` tick-aligned level scaling.
- Fixed causal FCA lag carry-forward so FCA-flagged symbols (such as `IDEA`) stay blocked when `bars_daily.parquet` lags behind `bars_1h.parquet`.

### Verified Baseline
- `pytest` (`ml/`): includes unit tests for BEI rules, BSJP/BPJS FCA carry-forward, v4 features, IHSG/paper monitor, Rp 3M lot simulator, and trade plan math.
- `backend/`: portable `CGO_ENABLED=0 go build / vet / test` clean.
- `web/`: `svelte-check` and `vite build` clean (`0` errors, `0` warnings).
