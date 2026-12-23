<p align="center">
  <img src="./assets/logo-banner.png" alt="hajarkanan banner" width="960" />
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.13%2B%20%7C%20uv-3776ab?style=flat-square&logo=python&logoColor=white" />
  <img alt="Go" src="https://img.shields.io/badge/Go-1.25%20%7C%20ONNX-00add8?style=flat-square&logo=go&logoColor=white" />
  <img alt="SvelteKit" src="https://img.shields.io/badge/SvelteKit-2%20%7C%20Svelte%205-ff3e00?style=flat-square&logo=svelte&logoColor=white" />
  <img alt="DuckDB" src="https://img.shields.io/badge/DuckDB-Parquet-fff000?style=flat-square&logo=duckdb&logoColor=black" />
  <img alt="License" src="https://img.shields.io/badge/License-MIT-10b981?style=flat-square" />
</p>

Platform riset kuantitatif, dataset multi-timeframe, machine learning, REST API, bot Telegram, dan dashboard web untuk **saham Indonesia (BEI/IDX) likuid** (median nilai transaksi 20 hari bursa `>= Rp 1 miliar/hari`).

> **Catatan Kejujuran Data:** Proyek ini tidak pernah mengarang angka pasar. Backfill resmi IDX memakai `curl_cffi` (TLS impersonation `chrome136`) dan opsional proxy pool URnetwork (key dari env `URNETWORK_API_KEY`, tidak di-commit) sesuai otorisasi operator; tidak ada solver CAPTCHA. Bar intraday diambil dari TradingView public chart websocket dengan request maksimum (server membatasi via plan/retensi per timeframe, ditandai `data_completed=limit`/`end`) dan fallback Yahoo Finance. KSEI >1% holder-level baru dipublikasikan bulanan sejak Februari 2026 (`10` bulan tersedia); arsip komposisi bulanan KSEI ditarik langsung sejak Desember 2023 (`36` bulan). Berita historis diambil dari Google News RSS per jendela 3 bulan + RSS live Kontan/CNBC, tanpa bypass rate limit/paywall. Kolom yang benar-benar tidak tersedia tetap ditandai `null`/`unavailable`.

---

## Arsitektur

```mermaid
flowchart LR
    subgraph Sources["Sumber Data"]
        YF["Yahoo Finance v8<br/>(1d OHLCV + fallback intraday)"]
        IDX["IDX Stock Summary API<br/>(curl_cffi + CSV/JSON)"]
        TV["TradingView<br/>(scanner fundamental + intraday WS)"]
        KSEI["KSEI >1% Mirror<br/>+ Komposisi Kepemilikan Efek"]
        NEWS["Kontan/CNBC RSS<br/>+ Google News Historis"]
    end

    subgraph ML["ml/ - Python + uv + DuckDB"]
        PIPE["Ingest, Universe, Features<br/>& Multi-Timeframe"]
        TRAIN["Purged Walk-Forward CV<br/>& Backtest BEI"]
        EXP["Export ONNX + Golden Vectors<br/>+ feature_snapshot.json"]
    end

    subgraph BE["backend/ - Go 1.25"]
        ORT["ONNX Runtime In-Process"]
        SQL["SQLite (Argon2id Auth,<br/>Watchlist, Scores)"]
        API["REST API (/api/v1)"]
        TG["Telegram Bot 2-Arah<br/>+ Scheduler 17:30 WIB"]
    end

    subgraph WEB["web/ - SvelteKit Standalone"]
        UI["Landing Page + Dashboard<br/>(terpisah total dari Go)"]
    end

    Sources --> PIPE
    PIPE --> TRAIN --> EXP
    EXP --> ORT
    ORT --> SQL --> API
    SQL --> TG
    API <--> UI
```

Tiga komponen disimpan terpisah mengikuti kontrak di [CONTRACTS.md](./CONTRACTS.md):
- **`ml/`** - Python (`uv`) + DuckDB + Parquet (single source of truth untuk fitur, backtest realistis BEI, training multi-target, export ONNX).
- **`backend/`** - Go 1.25 REST API + ONNX Runtime in-process (`yalue/onnxruntime_go`) + SQLite pure Go (`modernc.org/sqlite`) + auth Argon2id + cookie `hk_session` + bot Telegram + scheduler WIB.
- **`web/`** - SvelteKit 2 + Svelte 5 + TypeScript + Tailwind CSS v4 (`@sveltejs/adapter-node`), **tidak** di-embed ke binary Go.

---

## Cakupan Dataset (`data/`, gitignored)

Universe disaring dari `951` emiten reguler IDX menjadi **225 saham** dengan median nilai transaksi 20 hari `>= Rp 1 miliar/hari` (`data/symbols_liquid_1b.csv`):

| Layer | Timeframe / Tabel | Cakupan | Catatan |
|---|---|---|---|
| EOD | `bars_daily` (`1d`) | `2019-07-29` -> `2026-12-18` | `343.363` baris / `945` emiten (`225` likuid `342.643` baris; `720` emiten ekstra 1 hari). `100%` field resmi IDX untuk 225 likuid (`foreign_buy`/`foreign_sell`/`frequency`/`value_idr`), `bad_ohlc=0`, duplikat `0`, `0` sel symbol-date hilang di rentang aktif. `8.892` baris `volume=0` resmi ditandai `is_suspended` (`8.782` likuid) dan dikecualikan dari universe; `BULL`/`SIMP` masing-masing `1.790` baris penuh. |
| Turunan `1d` | `bars_1w`, `bars_1mo` | `2019-08-02` / `2019-07-31` -> `2026-12-18` | `74.175` / `17.986` baris (`945` emiten), resample lokal dari `bars_daily` tanpa request tambahan. |
| Intraday | `bars_1h`, `bars_4h` | `2017-01-03 09:00` -> `2026-12-21 15:00` (`1h`) / `14:00` (`4h`) WIB | `1.344.063` / `412.884` baris (`225/225`), TradingView WS + fallback/legacy Yahoo; `0` duplikat/`bad_ohlc`/`zero_vol`; `4h` di-resample sesuai sesi BEI (`S1 <13:00`, `S2 >=13:00` WIB). `VOKS` berhenti `2026-12-10` karena suspensi resmi IDX `2026-12-11`. |
| Intraday Pendek | `bars_30m`, `bars_15m`, `bars_5m`, `bars_1m` | `30m` `2018-01-02`, `15m` `2022-03-01`, `5m` `2023-11-13`, `1m` `2025-06-30` -> `2026-12-18` | `1.250.831` / `1.161.176` / `1.153.285` / `1.284.698` baris (`225/225/225/225`), `0` duplikat/`bad_ohlc`/`zero_vol`; batas plan/retensi server TradingView, merge `(symbol, ts_utc)`. |
| Fundamental | `fundamentals_tv` | `225/225` (`52` kolom: `35` penuh, `17` parsial, `0` kosong) | Sector, market cap, PE, PBV, ROE, DER, free float, beta, dividend yield (`220/225`), dll; seluruh kolom teknikal (`value_traded`, `volatility_*`, `rsi`, `rsi7`, `macd_*`, `adx`, `atr`, `perf_*`, `price_52_week_*`, `recommend_all`) kini `225/225`. `5` emiten tanpa field dividen: `GULA`, `MPXL`, `PIPA`, `PPRI`, `TGUK`. |
| Kepemilikan | `ksei_ownership_monthly`, `ksei_composition_monthly` | >1%: `10` bulan (`2026-02-27` -> `2026-11-30`); komposisi: `36` bulan (`2023-12-29` -> `2026-11-30`) | >1% holder-level `16.493` baris / `225` emiten (mirror `fzn0x/idx`, publikasi resmi mulai Feb 2026). Komposisi lokal/asing per tipe investor (`IS`,`CP`,`PF`,`IB`,`ID`,`MF`,`SC`,`FD`,`OT`) `35.513` baris / `1.013` emiten dari arsip langsung KSEI. |
| Berita | `market_news_rss` | `2018-01-02` -> `2026-12-21` | `62.837` baris unik (`google_news` `62.642`, `cnbc_indonesia` `140`, `kontan` `55`), `225` simbol ter-match, `0` duplikat link; live RSS Kontan/CNBC + Google News RSS per jendela 3 bulan (`2018-2026`). |

---

## Prasyarat

- **Python 3.13+** dan `uv`
- **Go 1.25** (`CGO_ENABLED=1` untuk inferensi ONNX in-process)
  - Windows: gunakan compiler 64-bit seperti `C:\msys64\mingw64\bin\gcc.exe` (MinGW 32-bit tidak bisa compile CGO 64-bit).
  - Linux: `gcc`/`build-essential` dan `libonnxruntime.so`.
- **Node.js 20+** dan `pnpm`

---

## Quickstart

### 1. Konfigurasi Environment
```bash
cp .env.example .env
cp web/.env.example web/.env
```
Port dapat dikustomisasi bebas lewat `API_PORT` di `.env` (contoh: `API_PORT=7372`), lalu samakan `PUBLIC_API_BASE_URL` di `web/.env`. Untuk port frontend, gunakan `WEB_PORT=3000 pnpm --dir web dev` (atau `PORT=3000 node web/build`).

### 2. Pipeline Data & ML (`ml/`)
```bash
uv sync --directory ml --extra dev

# Cek akses sumber data (Yahoo Finance & IDX publik)
uv run --directory ml hajarkanan-ml probe-sources

# Backfill EOD harian 6 tahun untuk daftar saham likuid
uv run --directory ml hajarkanan-ml fetch --symbols-file ../data/symbols_liquid_1b.csv --years 6

# Backfill resmi IDX (foreign_buy, foreign_sell, frequency, value) via curl_cffi
# Opsional: set env URNETWORK_API_KEY untuk memakai proxy pool URnetwork (lihat .env.example)
uv run --directory ml hajarkanan-ml fetch-idx

# Refresh fundamental TradingView (termasuk dividend_yield_recent) via opsional proxy URnetwork
uv run --directory ml hajarkanan-ml fetch-tv

# Perluas histori KSEI: komposisi bulanan lokal/asing 36 bulan (Des 2023 -> Nov 2026)
uv run --directory ml hajarkanan-ml fetch-ksei --all-equities --pages 5

# Perluas berita historis: RSS live Kontan/CNBC + Google News per jendela 3 bulan
uv run --directory ml hajarkanan-ml fetch-news --since 2018-01-01 --workers 6

# Fallback manual: impor CSV/JSON resmi IDX Stock Summary
uv run --directory ml hajarkanan-ml import-idx-csv data/raw/idx_summary_imports/

# Ambil multi-timeframe intraday (TradingView WS request maksimum, server clamp batas plan/retensi + fallback Yahoo) + resample 4h/1w/1mo
uv run --directory ml hajarkanan-ml fetch-mtf --symbols-file ../data/symbols_liquid_1b.csv --timeframes 1h,30m,15m,5m,1m --workers 8

# Bangun universe point-in-time, fitur, dan snapshot JSON untuk Go
uv run --directory ml hajarkanan-ml build-features --snapshot-days 5 --stock-bars 500

# Training multi-target (purged walk-forward CV + backtest BEI) & export ONNX
uv run --directory ml hajarkanan-ml train --folds 4 --horizon 5 --embargo 2

# Jalankan test Python
uv run --directory ml pytest -v
```

Jika Google News sesekali mengembalikan `HTTP 429`, ulangi dengan `--workers` lebih kecil atau ulangi simbol yang gagal; merge berbasis `link` aman dijalankan ulang dan menggabungkan `mentioned_symbols`.

Untuk training model `1H` (dengan konteks `4H` & `1D`) di Google Colab, lihat [ml/colab/README.md](./ml/colab/README.md) dan script standalone [ml/colab/train_1h_colab.py](./ml/colab/train_1h_colab.py).

### 3. Backend Go (`backend/`)
- **Windows (PowerShell)**:
  ```powershell
  $env:GOTOOLCHAIN='local'
  $env:CGO_ENABLED='1'
  $env:CC='C:\msys64\mingw64\bin\gcc.exe'
  $env:PATH='C:\msys64\mingw64\bin;' + $env:PATH
  cd backend
  go build -o bin\hajarkanan-server.exe ./cmd/server
  cd ..
  .\backend\bin\hajarkanan-server.exe
  ```
- **Linux**:
  ```bash
  export CGO_ENABLED=1
  (cd backend && go build -o bin/hajarkanan-server ./cmd/server)
  ./backend/bin/hajarkanan-server
  ```
- **Build portabel tanpa ONNX Runtime (`CGO_ENABLED=0`)**:
  ```bash
  (cd backend && CGO_ENABLED=0 go build -o bin/hajarkanan-server-nocgo ./cmd/server)
  ```
- **Test**:
  ```bash
  (cd backend && go test -count=1 ./...)
  ```

Jika `ONNX_RUNTIME_LIB` dikosongkan, backend otomatis mencoba mendeteksi `onnxruntime.dll`/`libonnxruntime.so` (termasuk dari `ml/.venv/`).

### 4. Website SvelteKit (`web/`)
```bash
pnpm --dir web install
pnpm --dir web check
pnpm --dir web build
pnpm --dir web dev
```

---

## Perintah Bot Telegram

Aktifkan dengan mengisi `TELEGRAM_BOT_TOKEN` (dan `TELEGRAM_ADMIN_CHAT_IDS` untuk perintah admin) di `.env`:
- **Publik (per `chat_id`)**: `/start`, `/help`, `/pair <KODE>`, `/top [N]`, `/stock <KODE>`, `/watch <KODE>`, `/unwatch <KODE>`, `/watchlist`, `/status`, `/model`, `/alerts on|off`.
- **Admin**: `/run_daily`, `/reload_models`, `/broadcast <pesan>`.

---

## Identitas & Aset Brand

- Banner README: [`assets/logo-banner.png`](./assets/logo-banner.png) (`1280 x 340`)
- GitHub Social Preview (OpenGraph): [`assets/social-preview.png`](./assets/social-preview.png) (`1280 x 640`, upload di **Settings -> Social preview**)
- Icon / Avatar: [`assets/logo-icon.png`](./assets/logo-icon.png) (`512 x 512`), [`assets/logo-icon-256.png`](./assets/logo-icon-256.png), dan [`web/static/favicon.png`](./web/static/favicon.png) (`64 x 64`)
- Palet warna: Soft Pearl `#F8FAFC` | Royal Navy `#0F2B5C` | Coral `#EF4444` -> Amber `#F59E0B` | Emerald `#059669`

---

## BSJP / BPJS, Trade Plan & GitHub Pages (`v0.1.0`)

Rilis `v0.1.0` menambahkan monitor harian bebas bias FCA `+-10%`, rencana transaksi fraksi tick BEI (`Entry At`, `BEP`, `Stop Loss`, `TP1`, `TP2`, `R:R`), simulator multi-emiten modal `Rp 3.000.000/hari` (`1 lot = 100 lembar`), serta dashboard statis GitHub Pages di [`pages/`](./pages/).

```bash
# Skor model BSJP/BPJS bersih (memerlukan data curated + model ONNX lokal)
OMP_NUM_THREADS=1 PYTHONUNBUFFERED=1 uv run --directory ml python scripts/run_bsjp_bpjs_daily.py

# Bangun pages/data.json (trade plan + multi-emiten) dan pages/candles.json (1D/1H OHLCV)
uv run --directory ml python scripts/build_pages_site.py
```

- **Chart TradingView-style**: memakai TradingView Lightweight Charts v4 (online CDN) dengan fallback Canvas TradingView-style (offline), toggle `TradingView Live` embed (`IDX:{EMITEN}`), dan tautan eksternal langsung ke TradingView.
- **Catatan Level Harga**: `Stop Loss`, `TP1`, dan `TP2` default adalah template risiko berbasis `ATR-14` (`ASSUMED`, dihitung dari OHLCV `VERIFIED`), bukan prediksi target harga eksak dari model klasifikasi.
- **Deploy GitHub Pages**: aktifkan **Settings -> Pages -> Source: GitHub Actions**; workflow [`.github/workflows/bsjp_bpjs_pages.yml`](./.github/workflows/bsjp_bpjs_pages.yml) akan mempublikasikan `pages/`.
- Riwayat rilis lengkap ada di [CHANGELOG.md](./CHANGELOG.md).

---

## CI & Kualitas Kode

Workflow [`.github/workflows/ci.yml`](./.github/workflows/ci.yml) menjalankan otomatis pada setiap `push`/`pull_request`:
1. Pengecekan batas keras **`<= 400` baris per file source** tulisan tangan.
2. Python `pytest`.
3. Go `build`, `vet`, dan `test` (`CGO_ENABLED=0`).
4. SvelteKit `pnpm check` dan `pnpm build`.

Panduan kontribusi ada di [CONTRIBUTING.md](./CONTRIBUTING.md), kontrak skema di [CONTRACTS.md](./CONTRACTS.md).

---

## Lisensi & Disclaimer

Dirilis di bawah lisensi [MIT](./LICENSE). Dataset, skor model, dan hasil uji balik dalam repositori ini semata-mata untuk riset dan alat analisis teknis, bukan rekomendasi atau ajakan membeli/menjual efek.
