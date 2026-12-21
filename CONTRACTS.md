# hajarkanan — Shared Contracts Between Python (`ml/`), Go (`backend/`), and SvelteKit (`web/`)

This document defines the exact file formats and HTTP API contracts so all three services stay decoupled and interoperable across Windows and Linux.

## 1. Data & Artifact Layout (`DATA_DIR`, default `./data`)

- `data/raw/eod/` — Raw EOD Parquet files per source.
- `data/raw/idx_summary_imports/` - User-supplied IDX Stock Summary CSV/JSON exports containing `frequency`, `foreign_buy`, `foreign_sell`, `value`, `volume`.
- `data/raw/eod/idx_imports/idx_summary_merged.parquet` - Official IDX Stock Summary JSON backfilled by `hajarkanan-ml fetch-idx` (`curl_cffi` + optional URnetwork proxy).
- `data/raw/ksei/composition/BalanceposEfek<YYYYMMDD>.zip` - Cached raw KSEI "Kepemilikan Efek" monthly composition archives.
- `data/duckdb/hajarkanan.duckdb` — DuckDB analytical database (Python only), with views for curated bars, features, universe, fundamentals, KSEI, and news datasets.
- `data/curated/bars_daily.parquet` — Merged EOD bars across all ingested IDX stocks; official IDX `foreign_buy`/`foreign_sell`/`frequency`/`value_idr` fields, zero-volume bars flagged `is_suspended`.
- `data/curated/bars_{1m,5m,15m,30m,1h,4h}.parquet` — Intraday bars (TradingView public chart websocket, requesting up to server plan/retention limits per symbol/timeframe with `data_completed=limit`/`end`, Yahoo Finance fallback; `4h` resampled from `1h`; non-positive-volume intraday bars filtered out).
- `data/curated/bars_{1w,1mo}.parquet` — Weekly/monthly bars resampled locally from `bars_daily.parquet`.
- `data/curated/universe_latest.parquet` — Latest point-in-time liquid universe snapshot.
- `data/curated/features_daily.parquet` — Point-in-time features per symbol/date consumed by exports.
- `data/curated/fundamentals_tv.parquet` — 225-symbol TradingView scanner fundamentals (`52` canonical columns).
- `data/curated/ksei_ownership_monthly.parquet` — KSEI >1% holder-level monthly ownership (10 months from `2026-02-27`).
- `data/curated/ksei_composition_monthly.parquet` — KSEI monthly local/foreign composition by investor type (`36` months from `2023-12-29`).
- `data/curated/market_news_rss.parquet` — Deduplicated market news (`source, pub_date, title, link, summary, mentioned_symbols`) from live Kontan/CNBC RSS and historical Google News RSS.
- `data/export/feature_snapshot.json` — **Single source of truth** exported by Python for Go ONNX inference.
- `data/export/stocks/{SYMBOL}.json` — Per-symbol OHLCV + foreign flow history for Go API stock detail pages.
- `data/export/model_leaderboard.json` — Multi-target experiment & realistic BEI backtest results.
- `data/export/pipeline_status.json` — Honest pipeline telemetry & data availability flags.
- `data/models/active_manifest.json` — Active ONNX models registry read by Go.
- `data/models/{model_id}.onnx` — Exported ONNX model artifacts.
- `data/models/{model_id}.golden.json` — Python reference input/output vectors for Go parity checks.
- `data/sqlite/app.db` — Go-managed SQLite DB (`modernc.org/sqlite`, pure Go).

## 2. Exported JSON Schemas (Python → Go)

### `data/export/feature_snapshot.json`
```json
{
  "schema_version": 1,
  "generated_at": "2026-12-20T10:30:00Z",
  "as_of_date": "2026-12-18",
  "feature_names": ["ret_1d", "ret_5d", "..."],
  "available_dates": ["2026-12-18"],
  "rows": [
    {
      "symbol": "BBCA",
      "date": "2026-12-18",
      "open": 9500.0,
      "high": 9650.0,
      "low": 9475.0,
      "close": 9600.0,
      "adj_close": 9600.0,
      "change_pct": 1.05,
      "volume": 65000000,
      "value_idr": 624000000000,
      "median_value_20d": 590000000000,
      "frequency": null,
      "foreign_buy": null,
      "foreign_sell": null,
      "foreign_net": null,
      "foreign_available": false,
      "frequency_available": false,
      "is_suspended": false,
      "in_liquid_universe": true,
      "features": { "ret_1d": 0.0105 },
      "feature_vector": [0.0105]
    }
  ]
}
```
Note: `feature_vector` order strictly matches top-level `feature_names`. Missing values in unavailable IDX fields are `null` in `features` and imputed identically to training (documented in manifest).

### `data/export/stocks/{SYMBOL}.json`
```json
{
  "symbol": "BBCA",
  "as_of_date": "2026-12-18",
  "bars": [
    {
      "date": "2026-12-18",
      "open": 9500.0,
      "high": 9650.0,
      "low": 9475.0,
      "close": 9600.0,
      "adj_close": 9600.0,
      "volume": 65000000,
      "value_idr": 624000000000,
      "frequency": null,
      "foreign_buy": null,
      "foreign_sell": null,
      "foreign_net": null,
      "foreign_available": false,
      "frequency_available": false,
      "is_suspended": false,
      "in_liquid_universe": true,
      "median_value_20d": 590000000000
    }
  ]
}
```

### `data/models/active_manifest.json`
```json
{
  "schema_version": 1,
  "updated_at": "2026-12-20T10:30:00Z",
  "feature_names": ["ret_1d", "ret_5d"],
  "models": [
    {
      "id": "lgbm_breakout_5d_v1",
      "name": "Breakout 5D Classifier",
      "target": "label_breakout_5d",
      "task_type": "classification",
      "algorithm": "lightgbm",
      "version": "1",
      "trained_at": "2026-12-20T10:30:00Z",
      "onnx_file": "lgbm_breakout_5d_v1.onnx",
      "golden_file": "lgbm_breakout_5d_v1.golden.json",
      "opset": 15,
      "feature_names": ["ret_1d", "ret_5d"],
      "input_name": "float_input",
      "output_name": "probabilities",
      "output_kind": "probability_pos",
      "output_index": 1,
      "score_direction": "higher_better",
      "impute_values": [0.0, 0.0],
      "metrics": {
        "auc": 0.58,
        "sharpe": 1.12,
        "max_drawdown": -0.14,
        "total_return": 0.32,
        "win_rate": 0.53,
        "trades": 140
      }
    }
  ]
}
```

### `data/models/{model_id}.golden.json`
```json
{
  "model_id": "lgbm_breakout_5d_v1",
  "feature_names": ["ret_1d", "ret_5d"],
  "samples": [
    {
      "input": [0.01, -0.02],
      "expected_output": 0.61234
    }
  ],
  "tolerance": 0.0001
}
```

### `data/export/model_leaderboard.json`
```json
{
  "updated_at": "2026-12-20T10:30:00Z",
  "backtest_assumptions": {
    "buy_fee": 0.0015,
    "sell_fee": 0.0025,
    "lot_size": 100,
    "tick_size_rules": "IDX standard 5-tier fraction",
    "ara_arb_filtered": true,
    "cv_method": "purged_walk_forward"
  },
  "experiments": [
    {
      "id": "lgbm_breakout_5d_v1",
      "name": "Breakout 5D Classifier",
      "target": "label_breakout_5d",
      "task_type": "classification",
      "algorithm": "lightgbm",
      "is_active": true,
      "trained_at": "2026-12-20T10:30:00Z",
      "train_range": "2020-12-01..2024-12-31",
      "test_range": "2025-01-02..2026-12-18",
      "metrics": {
        "auc": 0.58,
        "ic": null,
        "rmse": null,
        "total_return": 0.32,
        "cagr": 0.15,
        "sharpe": 1.12,
        "max_drawdown": -0.14,
        "win_rate": 0.53,
        "profit_factor": 1.35,
        "trades": 140
      },
      "folds": [
        { "fold": 1, "train_end": "2023-12-29", "test_start": "2024-01-08", "test_end": "2024-06-28", "score": 0.57, "metric_name": "auc", "return_pct": 0.08, "trades": 32 }
      ],
      "equity_curve": [
        { "date": "2025-01-02", "equity": 1.0, "benchmark": 1.0 }
      ]
    }
  ]
}
```

### `data/export/pipeline_status.json`
```json
{
  "generated_at": "2026-12-20T10:30:00Z",
  "last_step": "daily",
  "as_of_date": "2026-12-18",
  "date_min": "2020-12-21",
  "date_max": "2026-12-18",
  "total_symbols": 0,
  "liquid_symbols": 0,
  "total_rows": 0,
  "liquid_rows": 0,
  "min_median_value_idr": 1000000000,
  "liquidity_window_days": 20,
  "foreign_available_pct": 0.0,
  "frequency_available_pct": 0.0,
  "sources": [
    { "name": "yahoo_finance", "status": "ok", "last_checked": "2026-12-20T10:30:00Z", "detail": "200 OK" },
    { "name": "idx_public", "status": "blocked", "last_checked": "2026-12-20T10:30:00Z", "detail": "HTTP 403 Forbidden; use manual CSV import for frequency & foreign flow" }
  ],
  "warnings": []
}
```

## 3. Go REST API Contract (`/api/v1`)

All endpoints return JSON. Auth uses HTTP-only cookie `hk_session`. CORS allows credentials from `CORS_ALLOWED_ORIGINS`.

### Public
- `GET /api/v1/health` → `{ status, time_wib, db_ok, snapshot_loaded, onnx_status }`
- `GET /api/v1/public/overview` → `{ as_of_date, liquid_symbols_count, total_symbols_count, total_rows, foreign_available_pct, frequency_available_pct, active_models_count, sample_top_signals, onnx_status, data_warnings, backtest_summary }`
- `POST /api/v1/auth/register` `{ email, password, display_name }` → `201 { user }`
- `POST /api/v1/auth/login` `{ email, password }` → `200 { user }`
- `POST /api/v1/auth/logout` → `200 { ok: true }`
- `GET /api/v1/auth/me` → `200 { user }` | `401`

### Authenticated (`hk_session` required)
- `GET /api/v1/screener?q=&min_value=&sort=&dir=&limit=&offset=&only_liquid=&only_watched=&date=`
  → `{ as_of_date, total, items, available_dates, model_ids, active_models }`
- `GET /api/v1/stocks/{symbol}?days=180`
  → `{ symbol, as_of_date, latest, bars, watched }`
- `GET /api/v1/models/leaderboard`
  → `{ updated_at, backtest_assumptions, active_models, experiments }`
- `GET /api/v1/status`
  → `{ pipeline, onnx, scheduler, telegram }`
- `GET /api/v1/watchlist` → `{ items: [{ symbol, notes, created_at, latest }] }`
- `POST /api/v1/watchlist` `{ symbol, notes? }` → `201 { item }`
- `DELETE /api/v1/watchlist/{symbol}` → `200 { ok: true }`
- `GET /api/v1/telegram/link` → `{ linked, chat_id_masked, username, linked_at, alerts_enabled, bot_username }`
- `POST /api/v1/telegram/pairing-code` → `{ code, expires_at, bot_username }`
- `DELETE /api/v1/telegram/link` → `200 { ok: true }`
- `PATCH /api/v1/telegram/preferences` `{ alerts_enabled }` → `200 { alerts_enabled }`

### Admin (`user.role == "admin"`)
- `POST /api/v1/admin/pipeline/run` → `202 { started: true, job }`
- `POST /api/v1/admin/models/reload` → `200 { reloaded: true, onnx }`

### Error Format
`{ "error": "human-readable message", "code": "MACHINE_CODE" }`
