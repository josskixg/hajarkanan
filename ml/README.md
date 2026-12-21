# hajarkanan-ml

Python ML & dataset pipeline for BEI/IDX equities following `CONTRACTS.md`.

## Setup

```bash
cd ml
uv sync --extra dev
```

Optional LightGBM extras (if wheels are available for your Python version):

```bash
uv sync --extra dev --extra lgbm
```

## CLI Usage

```bash
uv run hajarkanan-ml probe-sources
uv run hajarkanan-ml fetch --starter --years 6
uv run hajarkanan-ml import-idx-csv path/to/ringkasan_saham.csv
uv run hajarkanan-ml fetch-idx
uv run hajarkanan-ml fetch-tv
uv run hajarkanan-ml fetch-mtf --symbols-file ../data/symbols_liquid_1b.csv --timeframes 1h,30m,15m,5m,1m
uv run hajarkanan-ml build-universe
uv run hajarkanan-ml build-features
uv run hajarkanan-ml train
uv run hajarkanan-ml export-onnx
uv run hajarkanan-ml daily
```

## Data Source Notes

- **Yahoo Finance (`v8/finance/chart/{CODE}.JK`)**: supplies EOD OHLCV and `adj_close`, plus fallback intraday bars (free retention limits apply). Yahoo does not publish official IDX transaction value, frequency, or foreign flow; for EOD, `value_idr` is estimated as `close * volume` and tagged `value_source="yahoo_estimate_close_x_volume"` until official IDX data is merged.
- **TradingView public chart websocket**: primary source for `fetch-mtf` intraday bars (`1m/5m/15m/30m/1h`). Requests up to `100000` bars; the server enforces plan/retention limits (anonymous caps e.g. BBCA `1h` `6391` bars since `2023-01-02`, `1m` `6429` bars since `2026-11-23`) and ends with `data_completed=limit`, or `data_completed=end` for short listings. It repairs Yahoo session gaps and extends intraday history; incoming bars override overlap by `(symbol, ts_utc)`, then `4h` is resampled from `1h`.
- **IDX Public API (`idx.co.id`)**: accessed via `curl_cffi` (`impersonate=chrome136`) with optional URnetwork proxy (`URNETWORK_API_KEY` env) for official `fetch-idx` backfill; no CAPTCHA solver or fabricated values. Blocked dates are reported honestly in status.
- **TradingView scanner**: `fetch-tv` enriches `fundamentals_tv`, including `dividend_yield_recent` with fallback fields.
- **Manual IDX CSV/JSON Import**: run `hajarkanan-ml import-idx-csv` (or drop files into `ML_IDX_IMPORT_DIR`) to supply official IDX `Value`, `Frequency`, `ForeignBuy`, and `ForeignSell`.
