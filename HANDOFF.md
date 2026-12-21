# HANDOFF - hajarkanan

Terakhir diperbarui: `2026-12-21`
Workspace: `c:\Users\Lenovo\Downloads\hajarkanan`
Log masalah & blocker terstruktur: [PROBLEM.md](./PROBLEM.md) (`P-01` s/d `P-18`) | Kontrak: [CONTRACTS.md](./CONTRACTS.md)

---

## 1. Status Singkat & Keputusan Arsitektur

`hajarkanan` adalah platform riset, dataset, machine learning, API, bot Telegram, dan dashboard web untuk **225 saham Indonesia (BEI/IDX) likuid** (median nilai transaksi 20 hari bursa `>= Rp 1 miliar/hari`).

- **Tiga komponen terpisah**:
  - `ml/`: Python (`uv`, CPython `3.14.7`) + DuckDB + Parquet (data, universe, fitur, backtest BEI, training, export ONNX).
  - `backend/`: Go `1.25.6` REST API + ONNX Runtime in-process (`yalue/onnxruntime_go`) + SQLite pure Go (`modernc.org/sqlite`) + auth Argon2id + cookie `hk_session` + bot Telegram dua arah + scheduler WIB (`17:30`).
  - `web/`: SvelteKit 2 + Svelte 5 + TypeScript + Tailwind CSS v4 (`@sveltejs/adapter-node`), **terpisah total dari Go** (tidak di-embed ke binary Go).
- **Universe**: user meminta tidak menarik histori 6 tahun untuk seluruh ~900 emiten. Screening ringan (`range=2mo`) terhadap `951` emiten reguler -> **225 saham** lolos median 20 hari `>= Rp 1 miliar/hari` (termasuk `21` emiten papan `Pemantauan Khusus`/FCA). Pada `2026-12-18`, universe likuid aktif berisi `224` emiten karena `VOKS` disuspensi IDX.
- **Perluasan dataset sesi ini**: komposisi kepemilikan efek KSEI bulanan (`36` bulan, Des 2023 -> Nov 2026) dan berita historis Google News (`2018-01-02` -> `2026-12-21`) sudah masuk Parquet + view DuckDB.
- **Port custom**: `.env` diset `API_PORT=7372` (port `8080` di mesin ini dipakai layanan lain di luar project). `web/.env` mengarah ke `http://localhost:7372/api/v1`. Frontend default `5173` (bisa diubah via `WEB_PORT`/`PORT`).
- **Batas keras kode**: `AGENTS.md` menerapkan **max 400 baris per file source** (target `<= 300`).
- **Training**: user meminta **jangan** menyentuh/melatih ulang model dulu (akan diurus user nanti, termasuk di Google Colab).
- **Git**: belum ada perintah git yang dijalankan.

---

## 2. Inventaris Dataset Terkini (`data/`, gitignored)

Total database DuckDB: `data/duckdb/hajarkanan.duckdb`.
Semua **15 view** yang terdaftar: `bars_1m`, `bars_5m`, `bars_15m`, `bars_30m`, `bars_1h`, `bars_4h`, `bars_1w`, `bars_1mo`, `bars_daily`, `features_daily`, `universe_latest`, `fundamentals_tv`, `ksei_ownership_monthly`, `ksei_composition_monthly`, `market_news_rss`.

| File (`data/curated/`) | Baris | Emiten | Ukuran | Rentang / Keterangan (`VERIFIED`) |
|---|---:|---:|---:|---|
| `bars_daily.parquet` | `343.363` | `945` (`225` likuid + `720` ekstra 1d) | `10,90 MB` | `2019-07-29` -> `2026-12-18`; `225` likuid `342.643` baris, `bad_ohlc=0`, duplikat `0`, `0` sel symbol-date hilang di rentang aktif; `foreign_available=100%`, `frequency_available=100%`, `value_source=idx_official=100%`; `8.892` baris `volume=0` ditandai `is_suspended` (`8.782` likuid). |
| `bars_1w.parquet` | `74.175` | `945` | `2,02 MB` | `2019-08-02` -> `2026-12-18` (resample lokal dari `1d`). |
| `bars_1mo.parquet` | `17.986` | `945` | `0,54 MB` | `2019-07-31` -> `2026-12-18` (resample lokal dari `1d`). |
| `bars_4h.parquet` | `412.884` | `225/225` | `9,68 MB` | `2017-01-03 09:00` -> `2026-12-21 14:00` WIB (resample `1h` sesi S1 `<13:00` / S2 `>=13:00`; `0` duplikat/`bad_ohlc`/`zero_vol`). |
| `bars_1h.parquet` | `1.344.063` | `225/225` | `28,78 MB` | `2017-01-03 09:00` -> `2026-12-21 15:00` WIB (TradingView WS + legacy Yahoo; `0` duplikat/`bad_ohlc`/`zero_vol`; `VOKS` max `2026-12-10 16:00`). |
| `bars_30m.parquet` | `1.250.831` | `225/225` | `25,72 MB` | `2018-01-02 09:00` -> `2026-12-18 16:00` WIB (TradingView WS, batas plan/retensi server; `0` duplikat/`bad_ohlc`/`zero_vol`). |
| `bars_15m.parquet` | `1.161.176` | `225/225` | `22,23 MB` | `2022-03-01 10:15` -> `2026-12-18 16:00` WIB (`0` duplikat/`bad_ohlc`/`zero_vol`). |
| `bars_5m.parquet` | `1.153.285` | `225/225` | `18,76 MB` | `2023-11-13 09:00` -> `2026-12-18 16:10` WIB (`0` duplikat/`bad_ohlc`/`zero_vol`). |
| `bars_1m.parquet` | `1.284.698` | `225/225` | `17,44 MB` | `2025-06-30 09:00` -> `2026-12-18 16:14` WIB (`0` duplikat/`bad_ohlc`/`zero_vol`). |
| `fundamentals_tv.parquet` | `225` | `225/225` | `0,11 MB` | TradingView scanner (`52` kolom: `35` penuh `225/225`, `17` parsial, `0` kosong): `sector` `100%`, `beta_1_year` `100%`, `market_cap_basic` `222/225`, `float_shares_outstanding` `210/225`, `return_on_equity` `209/225`, `price_earnings_ttm` `181/225`, `dividend_yield_recent` `220/225`; seluruh kolom teknikal (`value_traded`, `volatility_*`, `rsi`, `rsi7`, `macd_*`, `adx`, `atr`, `perf_*`, `price_52_week_*`, `recommend_all`, rata-rata volume) `225/225`. `5` tanpa field dividen: `GULA`, `MPXL`, `PIPA`, `PPRI`, `TGUK`. |
| `ksei_ownership_monthly.parquet` | `16.493` | `225/225` | `0,35 MB` | KSEI >1% holder-level (`fzn0x/idx` mirror), **`10` bulan** (`2026-02-27` -> `2026-11-30`): `holder`, `investor_type`, `local_foreign`, `shares_total`, `pct`, `controller_or_affiliate`. |
| `ksei_composition_monthly.parquet` | `35.513` | `1.013` | `1,86 MB` | KSEI "Kepemilikan Efek" bulanan langsung dari arsip KSEI, **`36` bulan** (`2023-12-29` -> `2026-11-30`): saham, harga, jumlah efek tercatat, komposisi `Local`/`Foreign` per tipe investor (`IS`,`CP`,`PF`,`IB`,`ID`,`MF`,`SC`,`FD`,`OT`) + total; `0` duplikat `(symbol, as_of)`. |
| `market_news_rss.parquet` | `62.837` | `225` match | `17,79 MB` | `2018-01-02` -> `2026-12-21`; `google_news` `62.642`, `cnbc_indonesia` `140`, `kontan` `55`; `0` duplikat link; `163` baris live tanpa sebutan simbol likuid. Distribusi tahunan: `2018` `2.082`, `2019` `2.881`, `2020` `3.067`, `2021` `4.587`, `2022` `5.149`, `2023` `6.376`, `2024` `6.467`, `2025` `8.637`, `2026` `23.591`. |
| `features_daily.parquet` | `343.363` | `945` | `67,30 MB` | `28` fitur hasil `build-features`; `foreign_available=100%`, `frequency_available=100%`, `0` null pada `foreign_buy`/`foreign_sell`/`frequency`/`foreign_net`; `248.155` baris `in_liquid_universe=true`. |
| `universe_latest.parquet` | `945` | `224` likuid | `0,03 MB` | Snapshot universe per `2026-12-18`; `VOKS` berstatus `is_suspended=true` dan tidak masuk universe likuid. |

Cakupan tahunan `bars_daily.parquet` khusus **225 saham likuid** (`VERIFIED`):
- `2019`: `16.087` baris (`100,0%` resmi IDX foreign/freq/value)
- `2020`: `36.794` baris (`100,0%`)
- `2021`: `39.995` baris (`100,0%`)
- `2022`: `43.888` baris (`100,0%`)
- `2023`: `48.083` baris (`100,0%`)
- `2024`: `52.282` baris (`100,0%`)
- `2025`: `53.089` baris (`100,0%`)
- `2026`: `52.425` baris (`100,0%`)

Data mentah & ekstra tersimpan di:
- `data/symbols_liquid_1b.csv` (`225` saham likuid)
- `data/raw/liquidity_screen_latest.csv` (`951` saham hasil screening)
- `data/raw/idx_summary_imports/idx_summary_2026-12-18.json` (ekstrak dari HAR, `945` emiten diimpor)
- `data/raw/eod/idx_imports/idx_summary_merged.parquet` (`343.363` baris, `945` emiten, `1.790` tanggal, `2019-07-29` -> `2026-12-18`)
- `data/raw/idx_summary_imports/wildangunawan_2019_2025/` (`225` CSV resmi IDX `2019-07-29` -> `2025-02-21`)
- `data/raw/ksei/composition/BalanceposEfek*.zip` (`36` arsip KSEI, `20231229` -> `20261130`)
- `data/raw/idx_summary_imports/har_extras/`: `stock_summary_2026-12-18_full.json` (`946`), `corporate_calendar_2026-12-18.json` (`33`), `uma_announcements.json` (`7`), `suspend_announcements.json` (`7`, termasuk suspensi `VOKS` `2026-12-11`), `etd_designated_stocks.json` (`7`), `issued_history_bbri.json` (`1`).
- `data/export/`: `feature_snapshot.json` (`1.845` baris / `5` hari, `as_of_date=2026-12-18`), `fundamentals_tv.json` (`225`), `model_leaderboard.json`, `pipeline_status.json`, `mtf_status.json`, `stocks/*.json` (`945` file).
- `www.idx.co.id-analysis.md`: laporan analisis HAR (cookie/token tidak ditampilkan).

---

## 3. Kendala, Blocker & Sumber yang Sudah Diuji (Jujur & Terukur)

### A. Gap Data Harian Resmi IDX - `RESOLVED`
- **Status:** seluruh gap `foreign_buy`, `foreign_sell`, `frequency`, dan `value_idr` resmi BEI serta sel symbol-date yang hilang di rentang aktif sudah ditutup via `fetch-idx` (lihat `PROBLEM.md` `P-01`).
- **Backfill awal (`VERIFIED`):** `562` tanggal / `97.902` baris celah (`434` hari x `225` saham untuk `2025-02-24` -> `2026-12-17` + `128` hari celah lama `BULL`/`SIMP`/`CPIN` `2020-12-15` -> `2021-07-01`). Run utama `560` tanggal: `402` proxy hit + `158` direct hit, `0` gagal, `0` kosong.
- **Follow-up `2026-12-21` (`VERIFIED`):** `fetch-idx --workers 4 --delay 0.05` mendeteksi `61` tanggal yang masih punya sel symbol-date kosong, menarik `9.338` baris (`61` direct hit, `0` proxy, `0` gagal/kosong), lalu merge dedup menambah `62` baris bersih. Total raw + curated menjadi `343.363` baris. `find_missing_idx_dates` sekarang `0`; `BULL`, `SIMP`, dan `AALI` masing-masing `1.790` baris penuh; `AALI` `0` baris zero-volume.
- **Metode:** `www.idx.co.id/primary/TradingSummary/GetStockSummary` diakses dengan `curl_cffi` `impersonate=chrome136` + opsional proxy pool URnetwork (`GET https://api.bringyour.com/network/proxies`, key dari env `URNETWORK_API_KEY`, tidak ditulis di repo) - otorisasi eksplisit operator. `18/20` proxy kena `403 cf-mitigated=challenge` untuk IDX, `1-2` lolos intermiten, sehingga kode mencoba proxy lalu fallback direct. Tidak ada solver CAPTCHA; angka pasar tidak pernah dikarang.
- **Dampak data:** `bars_daily.parquet` `343.363` baris (`225` likuid `342.643` baris) `100%` `foreign_available`, `frequency_available`, `value_source=idx_official`; `bad_ohlc=0`; duplikat `(symbol,date)=0`; `features_daily.parquet` selaras `343.363` baris dan `0` null pada field resmi.

### B. Kualitas & Batasan Sumber Data Lain
1. **Batas histori intraday TradingView + fallback Yahoo (`P-03`, `RESOLVED`)**: `fetch-mtf` meminta hingga `100000` bar terakhir per simbol/timeframe dari TradingView chart websocket (`60/30/15/5/1` menit); server meng-clamp sesuai plan/retensi dan mengakhiri dengan `data_completed=limit` (atau `=end` untuk listing pendek). Run penuh `2026-12-18` (`225` saham x `5` TF) `0` gagal; refresh `1h` `2026-12-21` `0` gagal. Bar intraday Yahoo/TradingView bervolume `<= 0` kini difilter di parser, merge, dan pipeline (`drop_zero_volume_bars`) sehingga seluruh file intraday `1h/4h/30m/15m/5m/1m` memiliki `zero_vol=0`. Tidak ada celah gratis untuk seluruh histori: `request_more_data`/`modify_series` tetap kena limit, replay intraday ditolak `intraday_not_permitted` (paywall).
2. **Emiten `VOKS` (`P-10`, `RESOLVED` dengan bukti resmi)**: `VOKS` berhenti di `2026-12-10` pada intraday dan `daily` mencatat `volume=0`, `frequency=0`, `value_idr=0` sejak `2026-12-11` s/d `2026-12-18`. Bukti resmi: entri `suspend_announcements.json` berjudul `"Temporary Trading Suspension of the Shares / Penghentian Sementara Perdagangan Saham PT Voksel Electric Tbk. (VOKS)"`, `Kode=VOKS`, `Date=2026-12-11T00:00:00`, `Info_Type=Suspend`, PDF `20261211-WAS_Suspensi_VOKS.pdf` (akses PDF `200 OK`). Karena suspensi, `VOKS` otomatis dikeluarkan dari universe likuid (`224` emiten tersisa).
3. **Panjang histori `1d` berbeda sesuai tanggal IPO**: `3` emiten `< 500` bar (`CBDK` sejak `2025-01-13`, `RATU` sejak `2025-01-08`, `AADI` sejak `2024-12-05`).
4. **Baris `volume = 0` di `daily`**: `8.892` baris (`2,59%`) adalah bar no-trade/suspensi resmi IDX dengan OHLC datar; semua ditandai `is_suspended` dan dikecualikan dari universe point-in-time. Terbanyak `JGLE` (`723`), `CSMI` (`694`), `DSSA` (`609`), `BUVA` (`509`), `ELTY` (`487`), `WMPP` (`436`). Tidak ada bar zero-volume dengan `close != prev_close` bila bar sebelumnya tersedia; `120` bar zero-volume adalah bar pertama simbol (`prev_close` NaN, termasuk `110` emiten ekstra 1 hari).
5. **`bad_ohlc` (`BRMS` & `FUJI`, `2021-12-08`)**: sudah diperbaiki dengan clamp amplop OHLC di `ml/src/hajarkanan_ml/storage.py`; seluruh dataset kini `bad_ohlc=0`.
6. **945 simbol di `bars_daily.parquet` pasca-impor HAR**: `idx_summary_2026-12-18.json` berisi seluruh `945` saham IDX, sehingga `total_symbols` `945` (`720` saham tambahan hanya punya 1 hari `2026-12-18`, otomatis `in_liquid_universe=false`). Universe likuid tetap `224` per `2026-12-18`.
7. **TradingView fundamental (`P-09`, `RESOLVED`)**: `fetch-tv` mengisi `dividend_yield_recent` dari `dividends_yield_current` (fallback `dividends_yield`) `220/225` (`97,78%`); `5` emiten tanpa field dividen (`GULA`, `MPXL`, `PIPA`, `PPRI`, `TGUK`). Mapping scanner diperbaiki (`TV_FIELD_MAP`), sehingga seluruh kolom teknikal yang sebelumnya kosong kini terisi `225/225` dan `35/52` kolom penuh; `17` kolom fundamental parsial (`175-222/225`).
8. **Model ONNX `1D` belum dilatih ulang (`P-05`)**: `data/models/active_manifest.json` (`rf_breakout_5d_v1`, `hgb_rank_5d_v1`, `iforest_anomaly_v1`) masih hasil training saat `foreign_available_pct = 0.0%`. User meminta training diurus sendiri nanti.
9. **Selection/survivorship bias pada backtest `1D` lama (`P-04`)**: return besar (`58.5x` / `42.9x` / `33.7x`, MDD `-51%..-61%`) akibat 225 saham dipilih dari likuiditas *hari ini* lalu diuji balik 6 tahun + belum ada slippage dinamis / cap partisipasi volume.
10. **Smoke test `train_1h_colab.py` (8 simbol, `horizon=8` bar, `P-06`)**: fee round-trip BEI (`0,40%`) memakan return pada rebalancing terlalu sering (`ret=-63%`, walau `AUC=0.6987` dan `IC=0.0409`). Di Colab, uji variasi `--horizon 14` atau `21`.
11. **Histori KSEI >1% (`P-17`)**: publikasi resmi bulanan >1% baru mulai Februari 2026, sehingga hanya `10` rilis (`2026-02-27` -> `2026-11-30`) yang tersedia; tidak ada data holder-level lebih lama di sumber resmi/mirror. Sebagai perluasan, arsip `Kepemilikan Efek` KSEI (`BalanceposEfek*.zip`) berhasil ditarik langsung untuk `36` bulan (`2023-12-29` -> `2026-11-30`), `35.513` baris `EQUITY`, `1.013` simbol, `0` gagal; skemanya komposisi agregat per tipe investor, bukan holder-level.
12. **Berita historis (`P-18`)**: `fetch-news` menggabungkan RSS live Kontan/CNBC + Google News RSS per jendela 3 bulan. Run awal `2025-01-01` -> `2026-12-21` menarik `43.507` item Google News; `3` jendela `HTTP 429` lalu di-retry sukses (`+58` item). Perluasan `2018-01-01` -> `2024-12-31` menarik `43.821` item Google News; `2` jendela `KIJA` `HTTP 429` lalu di-retry sukses (`+9` item). Total akhir: `62.837` baris unik (`google_news` `62.642`, `cnbc_indonesia` `140`, `kontan` `55`), `225` simbol ter-match, `0` duplikat link, rentang `2018-01-02` -> `2026-12-21`; `163` baris live tanpa sebutan simbol likuid. Konten hanya title/summary/link (bukan full-text artikel); cakupan pra-2015 tipis sehingga tarikan dimulai `2018`.

### C. Sumber Alternatif yang Sudah Dicek & Hasilnya (`VERIFIED`)
- `scanner.tradingview.com/indonesia/scan`: **`200 OK`** - fundamental & teknikal terkini (`225/225`, `52` kolom; `35` penuh, `17` parsial; `dividend_yield_recent` `220/225`).
- chart websocket TradingView (`wss://data.tradingview.com/socket.io/websocket`, token publik tanpa login): **`225/225` simbol x `5` TF berhasil** pada `fetch-mtf` penuh (`0` gagal); request `100000` bar di-clamp server sesuai plan/retensi. Earlier full run menghasilkan `1h` `1.343.013` baris, `30m` `1.250.831`, `15m` `1.161.176`, `5m` `1.153.285`, `1m` `1.284.698`; refresh `1h` `2026-12-21` menambah menjadi `1.344.063` baris dan regenerate `4h` `412.884`, `1w` `74.175`, `1mo` `17.986`. Semua bar intraday `zero_vol=0`; OHLC overlap cocok dengan Yahoo.
- `www.idx.co.id/primary/TradingSummary/GetStockSummary`: **`200 OK` via `curl_cffi` `chrome136`** (direct; `requests` polos `403 cf-mitigated=challenge`) - backfill `562` tanggal awal + `61` tanggal follow-up `9.338` baris.
- `https://api.bringyour.com/network/proxies` (`Bearer` key env `URNETWORK_API_KEY`): **`200 OK`** - `20` proxy klien; untuk IDX `18/20` ditolak `403 cf-mitigated=challenge`, `1-2` lolos intermiten; untuk TradingView `20/20` lolos.
- `www.idx.co.id/id/perusahaan-tercatat/data-kepemilikan-saham/` + `github.com/fzn0x/idx/releases/download/ownership-data/index.json`: **`200 OK`** - KSEI >1% bulanan `2026-02-27` -> `2026-11-30` (`10` releases, `16.493` baris untuk `225` saham likuid).
- `www.ksei.co.id/id/publikasi/data-dan-statistik/kepemilikan-efek?page=1..5` + `www.ksei.co.id/storage/Download/BalanceposEfek<YYYYMMDD>.zip`: **`200 OK`** - `36` arsip bulanan `2023-12-29` -> `2026-11-30`; `35.513` baris `EQUITY` untuk `1.013` simbol.
- `investasi.kontan.co.id/rss`, `www.cnbcindonesia.com/market/rss`, dan `news.google.com/rss/search`: **`200 OK`** - live RSS + Google News per jendela 3 bulan (`hl=id&gl=ID&ceid=ID:id`), final `62.837` baris berita unik (`2018-01-02` -> `2026-12-21`).
- `wildangunawan/Dataset-Saham-IDX` (`Saham/Semua/*.csv`): **`200 OK` (sudah diambil)** - resmi IDX `2019-07-29` -> `2025-02-21` (`225/225`).
- `KAnggara75/Dataset-Saham-IDX-SQL`: mirror SQL dari `wildangunawan` (cutoff sama ~Feb 2025; `AADI.sql` `11,7 KB`).
- `TediSeptiana/idx-stock-summary-scraper`: hanya kode scraper + `debug_cloudflare_block.html`, tidak ada dataset 2025-2026.
- HuggingFace `IRedDragonICY/idx-stock`: hanya `4.828` zip `NewsAnnouncement`, bukan StockSummary harian.
- HuggingFace `horelulus/IDX_Financial_Statements`: `401` (terkunci/butuh auth).
- `stooq.com` / `stockanalysis.com`: diblokir JS anti-bot / Cloudflare `403`.
- `api.sectors.app/v1/`: `410 discontinued` (dihentikan `2026-05-11`).
- `api.goapi.io`: `401 invalid API key`.
- `api.indexalpha.id/v1/foreign-flow`: `404` (butuh path/API key sesuai docs; tier gratis terbatas).
- `query1.finance.yahoo.com/v10/finance/quoteSummary`: `401 Invalid Crumb`.
- `www.indopremier.com/module/saham/include/*` (`data-brokersummary.php`, `ma-topbroker.php`, `ma-marketstatistic.php`, `statistic.php`, `corporateaction.php`): `502 Bad Gateway` per `2026-12-20 21:55 WIB` (pantau lagi jam kerja).
- `nichsedge/idx-bei` README memakai `curl_cffi`/`tls-client`; setelah otorisasi operator, proyek ini memakai `curl_cffi` + proxy URnetwork sendiri untuk endpoint resmi IDX (bukan kode repo tersebut).

### D. Kendala Lingkungan / Build Lokal
- `C:\MinGW\bin\gcc.exe` default adalah 32-bit dan gagal untuk CGO 64-bit. **Wajib** pakai `CC=C:\msys64\mingw64\bin\gcc.exe` (GCC 14.2.0 64-bit) dengan `C:\msys64\mingw64\bin` di `PATH` saat build Go `CGO_ENABLED=1`.
- Port `8080` dipakai layanan lain di mesin ini -> `.env` sudah memakai `API_PORT=7372`.
- `svelte-check` memunculkan 27 warning `const_tag_deprecated` (`{@const}`) di Svelte 5.62 (0 error, build sukses).

---

## 4. File yang Diubah / Ditambah

### 4A. Sesi awal backfill, TradingView, intraday, Colab, branding
- `ml/src/hajarkanan_ml/sources/idx_backfill.py` (`294` baris): pemilih tanggal gap + deteksi sel symbol-date hilang, worker paralel, probe/fallback proxy, merge dedup.
- `ml/src/hajarkanan_ml/sources/idx.py` (`169` baris): `new_idx_session`/`fetch_idx_summary_rows` (`curl_cffi` `chrome136`); `probe_idx`/`fetch_idx_equity_symbols`.
- `ml/src/hajarkanan_ml/sources/urnetwork.py` (`39` baris): daftar proxy dari env `URNETWORK_API_KEY` (tanpa hardcode key).
- `ml/src/hajarkanan_ml/sources/tradingview.py` (`269` baris): `enrich_fundamentals` via proxy pool + fallback direct; `TV_FIELD_MAP` dan dedup `QUERY_COLUMNS`; update Parquet + `fundamentals_tv.json`.
- `ml/src/hajarkanan_ml/sources/csv_import.py` (`284` baris): ekstrak `parse_idx_summary_df` reusable. CLI dipecah agar `<= 400` baris: `cli.py` (`179`), `cli_commands.py` (`226`), `cli_pipeline.py` (`150`), `cli_sources.py` (`195`).
- `ml/pyproject.toml` + `ml/uv.lock`: tambah `curl-cffi>=0.14,<1`, `websocket-client>=1.8,<2`. `.env.example`: dokumentasi `URNETWORK_API_KEY` (kosong).
- `ml/tests/test_idx_fetch.py` (`381` baris), `test_tradingview.py` (`136` baris): parser/fetch/backfill/status/probe & mapping TV/fallback proxy.
- `ml/src/hajarkanan_ml/storage.py` (`372` baris): clamp amplop OHLC + filter baris hari Minggu di `normalize_bars_df` (Sabtu resmi dipertahankan).
- `ml/src/hajarkanan_ml/sources/tradingview_intraday.py` (`255` baris): websocket client TradingView public chart (`1m/5m/15m/30m/1h`, heartbeat, retry, parser, `TV_MAX_BARS=100000`).
- `ml/src/hajarkanan_ml/sources/yahoo_intraday.py` (`140` baris): parser + fallback Yahoo intraday, skip bar `volume <= 0`.
- `ml/src/hajarkanan_ml/mtf.py` (`284` baris): TradingView primary + fallback Yahoo, merge dedup `(symbol, ts_utc)`, `drop_zero_volume_bars`, resample `4h`/`1w`/`1mo`.
- `ml/tests/test_tradingview_intraday.py` (`119` baris), `ml/tests/test_mtf.py` (`168` baris).
- `ml/colab/train_1h_colab.py` (`400` baris total termasuk baris kosong) + `ml/colab/README.md`: trainer standalone `1H` + konteks `4H`/`1D` untuk Google Colab.
- `www.idx.co.id-analysis.md`: output wajib analisis HAR.
- `.env` (`API_PORT=7372`), `web/.env`, `web/vite.config.ts`; `backend/bin/hajarkanan-server.exe`.
- Branding & repo readiness: `assets/logo-icon.png`, `assets/logo-icon-256.png`, `web/static/favicon.png`, `assets/logo-banner.png`, `assets/social-preview.png`; `README.md`, `LICENSE`, `CONTRIBUTING.md`, `.github/workflows/ci.yml`; `.gitignore` diperketat.

### 4B. Audit data & perluasan dataset (`2026-12-21`)
- `ml/src/hajarkanan_ml/sources/ksei.py` (`292` baris) + CLI: discovery `BalanceposEfek*.zip`, unduh/cache, validasi header/zip path, parse `EQUITY`, merge dedup `(symbol, as_of)`, tulis `ksei_composition_monthly.parquet` + view `ksei_composition_monthly`. Test: `ml/tests/test_ksei.py` (`114` baris).
- `ml/src/hajarkanan_ml/sources/news.py` (`246` baris) + `ml/src/hajarkanan_ml/sources/news_parse.py` (`204` baris): RSS live Kontan/CNBC, Google News per jendela 3 bulan, retry `429/5xx`, pembersihan HTML/zero-width, tagging simbol, merge dedup link + union `mentioned_symbols`, tulis `market_news_rss.parquet` + view. Test: `ml/tests/test_news.py` (`156` baris).
- `ml/src/hajarkanan_ml/cli_sources.py` (`195` baris) + `cli.py` (`179` baris): subcommand `fetch-ksei` dan `fetch-news` (terdaftar di dispatch).
- `ml/src/hajarkanan_ml/sources/idx_backfill.py`: `find_missing_idx_dates` mendeteksi sel symbol-date absen di dalam rentang aktif masing-masing simbol; `storage.py`: drop baris hari Minggu; `mtf.py`: `drop_zero_volume_bars`; `yahoo_intraday.py`: skip `volume<=0`; `tradingview.py`: `TV_FIELD_MAP`.
- Data hasil run: `data/curated/*.parquet`, `data/raw/ksei/composition/*.zip`, `data/export/feature_snapshot.json`, `data/export/stocks/*.json`, `data/export/pipeline_status.json`, `data/export/fundamentals_tv.json` (semua gitignored).

---

## 5. Build & Test Status (Exit Code Aktual)

- `uv run --directory ml pytest` -> exit `0` (`64 passed, 1 warning`; termasuk test baru `test_ksei.py`, `test_news.py`, `test_idx_fetch.py`, `test_mtf.py`, `test_tradingview.py`).
- Line count audit (skrip CI): `118` file source tulisan tangan, `0` pelanggaran `> 400` baris (maks `400` = `train_1h_colab.py`).
- `uv run --directory ml hajarkanan-ml fetch-idx --workers 4 --delay 0.05` -> exit `0` (`61` tanggal, `9.338` baris fetched, `61` direct hit, `0` proxy, `0` gagal/kosong; raw dan curated `343.363` baris, `945` emiten, `1.790` tanggal; `find_missing_idx_dates` -> `0`).
- `uv run --directory ml hajarkanan-ml fetch-tv` -> exit `0` (`225/225` baris update, `dividend_yield_recent` `220/225`, seluruh kolom teknikal `225/225`).
- `uv run --directory ml hajarkanan-ml fetch-mtf --symbols-file ..\data\symbols_liquid_1b.csv --timeframes 1h --workers 8` -> exit `0` (`225` saham, `0` gagal): `1h` `1.344.063` baris (`2017-01-03 09:00` -> `2026-12-21 15:00` WIB), regenerate `4h` `412.884`, `1w` `74.175`, `1mo` `17.986`; semua `1h/4h/30m/15m/5m/1m` `zero_vol=0`, `bad_ohlc=0`, duplikat `0`.
- `uv run --directory ml hajarkanan-ml fetch-ksei --all-equities --pages 5` -> exit `0` (`36` arsip diunduh, `35.513` baris, `1.013` simbol, rentang `2023-12-29` -> `2026-11-30`, `0` gagal).
- `uv run --directory ml hajarkanan-ml fetch-news --since 2025-01-01 --workers 8` -> exit `1` karena `3` jendela `HTTP 429` (`MSJA`, `SSIA`, `TAPG`); retry tertarget ketiga jendela berhasil (`+58` item, `0` error). `uv run --directory ml hajarkanan-ml fetch-news --since 2018-01-01 --until 2024-12-31 --workers 6` -> exit `1` karena `2` jendela `HTTP 429` (`KIJA`); retry tertarget berhasil (`+9` item, `0` error). Hasil akhir: `62.837` baris unik (`62.642` google_news, `140` cnbc_indonesia, `55` kontan), `225` simbol, `0` duplikat link, rentang `2018-01-02` -> `2026-12-21`, `0` tanggal gagal parse.
- `uv run --directory ml hajarkanan-ml build-features --snapshot-days 5 --stock-bars 500` -> exit `0` (`343.363` baris fitur, `snapshot` `1.845` baris / `5` hari, `945` stock JSON, `status` `liquid_symbols=224`, `liquid_rows=248.155`).
- Verifikasi DuckDB: seluruh `15` view ada dan jumlah baris selaras dengan Parquet (`bars_1m` `1.284.698`, `bars_5m` `1.153.285`, `bars_15m` `1.161.176`, `bars_30m` `1.250.831`, `bars_1h` `1.344.063`, `bars_4h` `412.884`, `bars_1w` `74.175`, `bars_1mo` `17.986`, `bars_daily` `343.363`, `features_daily` `343.363`, `universe_latest` `945`, `fundamentals_tv` `225`, `ksei_ownership_monthly` `16.493`, `ksei_composition_monthly` `35.513`, `market_news_rss` `62.837`).
- `backend/` (`GOTOOLCHAIN=local CGO_ENABLED=1 CC=C:\msys64\mingw64\bin\gcc.exe`): `go build` -> `0`, `go vet` -> `0`, `go test -count=1 ./...` -> `0` (7 paket), `GOOS=linux GOARCH=amd64 CGO_ENABLED=0 go build ./...` -> `0`.
- `pnpm --dir web check && pnpm --dir web build` -> exit `0` (`0` errors, `27` warnings).

---

## 6. Langkah Berikutnya Saat Lanjut

1. **Update harian EOD resmi IDX + fundamental** (opsional, isi `URNETWORK_API_KEY` bila mau pakai proxy pool):
   ```powershell
   $env:URNETWORK_API_KEY='<key-anda>'
   uv run --directory ml hajarkanan-ml fetch-idx
   uv run --directory ml hajarkanan-ml fetch-tv
   ```
   `fetch-idx` otomatis mencari tanggal/cell `bars_daily` yang belum punya `foreign_buy`/`frequency` (opsi `--start`, `--end`, `--force`, `--no-proxy`). Tidak perlu IPOT/CSV manual untuk `P-01` yang sudah selesai.
2. **Update bulanan KSEI + berita historis**:
   ```powershell
   uv run --directory ml hajarkanan-ml fetch-ksei --all-equities --pages 5
   uv run --directory ml hajarkanan-ml fetch-news --since 2018-01-01 --workers 6
   ```
   Jika `fetch-news` kena `HTTP 429`, ulangi dengan `--workers` lebih kecil atau ulangi simbol yang gagal; merge dedup berbasis `link` aman diulang.
3. **Jalankan server & web lokal untuk inspeksi UI**:
   - Terminal 1: `.\backend\bin\hajarkanan-server.exe` (`http://localhost:7372`)
   - Terminal 2: `pnpm --dir web dev` (`http://localhost:5173`)
4. **Update harian data intraday & EOD** (TradingView WS request maksimum; server clamp batas plan/retensi + fallback Yahoo; jalankan rutin agar bar terbaru masuk):
   ```powershell
   uv run --directory ml hajarkanan-ml fetch-mtf --symbols-file ../data/symbols_liquid_1b.csv --timeframes 1h,30m,15m,5m,1m --workers 8
   ```
5. **Saat siap training (dikerjakan user)**:
   - Model `1D` kini sudah punya `foreign_available=100%` & `frequency_available=100%` (tinggal jalankan `train` saat mau update model; belum dilatih ulang sesuai permintaan).
   - Model `1H`: upload `bars_1h.parquet`, `bars_4h.parquet`, `bars_daily.parquet`, dan `ml/colab/train_1h_colab.py` ke Google Colab (coba `--horizon 8`, `14`, `21`).
6. **Opsional nanti**: tambah endpoint API & chart multi-timeframe + tampilkan `fundamentals_tv`, `ksei_ownership_monthly`, `ksei_composition_monthly`, dan `market_news_rss` di dashboard SvelteKit, aktifkan Telegram bot & scheduler `17:30 WIB`, rapikan warning `{@const}` Svelte 5, dan perbaiki `backtest.py` (slippage/partisipasi volume).

---

## 7. Sesi Lanjutan: Investigasi & Implementasi Perbaikan 1H/Harian (`2026-12-21`, DITERAPKAN)

Implementasi selesai pada sesi ini (belum di-commit); temuan di bawah menjadi dasar perbaikan. Temuan `VERIFIED` dari analisis read-only + fetch TradingView daily ke file temp `C:\Users\Lenovo\AppData\Local\Temp\opencode\tv_daily_225.parquet`:

- **Komposisi `bars_1h`**: `tradingview_1h` `1.342.732` baris + `yahoo_1h` `1.331` baris di `102` simbol; **tidak ada** simbol yang hanya punya `yahoo_1h` (`225` simbol semua punya TradingView). `yahoo_1h` raw aman dibuang; glitch TV yang teridentifikasi antara lain `COCO 2026-07-08` (agregat 1h `91,512` vs TradingView daily `159,5`; return harian TV `-44,2%` vs Yahoo adj `-2,8%`).
- **`bars_daily.data_source`**: `yahoo+idx_import` `291.135` baris, `idx_import` `52.228` baris (`2019`: `16.087`, `2020`: `35.263`, `2021`: `158`, `2026`: `720`). `index-only` `2021-05-22` (`158` baris) adalah **hari Sabtu** (IDX tutup) dan merusak skala `adj_close` (`BBCA` 2021-05-22 `adj=33000` -> 2021-05-24 Yahoo adj `5349,99`, return adj `-83,8%` padahal raw `-4,2%`). `normalize_bars_df` saat ini hanya membuang hari Minggu; Sabtu harus ikut dibuang.
- **`adj_close` rusak di batas sumber & dari API Yahoo**:
  - Batas mulai histori Yahoo `2020-12-15` membuat `adj_close=close` (IDX-only) meloncat ke skala Yahoo (`BBCA -83,4%`, `DSSA -99,6%`, `ARTO 2020-03-30 raw -81,2%` vs TV adj `+24,9%`).
  - API Yahoo (fresh fetch 8 tahun memberi nilai sama, bukan file basi) salah menyesuaikan aksi korporasi pada beberapa jendela: `FORU 2026-09-14` (TV/raw `+25,0%`, Yahoo adj `-93,6%`), `PACK 2026-01-12` (TV `+9,4%`, Yahoo adj `-91,7%`), `COCO 2025-09-30..10-08` dan `2026-06-29..07-08`, `BNBR 2023-02-16` (TV `0%`, Yahoo adj `-98,1%`), `ADRO 2024-11-28` (TV/raw `-24,8%`, Yahoo adj `+19,4%`). Total perbandingan return harian TV vs daily `adj_close`: `83` hari beda `>10pp`, `26` hari `>20pp`.
- **Referensi bersih TradingView daily**: `fetch` TV resolusi `1D` untuk `225` simbol berhasil (`0` gagal, `650.791` baris total, rentang `1999-11-22` -> `2026-12-21`). Sejak `2019-07-29`: cocok `333.808` dari `342.643` baris daily 225 simbol (selisih `8.835` sebagian besar hari no-trade/suspensi/IPO belakangan; TV ekstra `227` tanggal). TV daily `COCO 2026-07-08` = `159,5` (bersih) sedangkan agregat TV 1h = `91,512`; hanya `14` hari return TV daily `>35%` absolut. Catatan: TV `adjustment: splits` tidak menyesuaikan dividen.

**Hasil implementasi (belum di-commit)**:
1. Referensi TV daily disimpan reproducible di `data/raw/eod/tradingview_daily/tv_daily_225.parquet` (`414.297` baris sejak `2017-01-01`, `8,25 MB`); `TV_RESOLUTIONS` mengenal `1d` untuk refresh ad-hoc.
2. `storage.py` membuang Sabtu+Minggu dan memakai `adj_close` split-adjusted dari TV daily (factor dibersihkan dari glitch 1 hari) via `price_adjust.py`; simbol tanpa referensi tetap memakai `adj_close` lama.
3. `mtf.py` membersihkan `bars_1h` sebelum disimpan: drop `yahoo_1h` yang overlap, drop weekend/zero-volume, repair skala OHLC yang konsisten (volume dibagi skala sama agar `value_idr` tetap).
4. Rebuild aktual: `bars_daily` `343.205` baris (`158` baris Sabtu `2021-05-22` hilang), `bars_1h` `1.342.732` (`1.331` baris `yahoo_1h` hilang), `bars_4h` `412.504`, `bars_1w` `74.174`, `bars_1mo` `17.986`; view DuckDB disinkronkan; `features_daily`/`universe_latest`/`feature_snapshot.json`/`stocks/*.json`/`pipeline_status.json` dibangun ulang (`343.205` fitur, snapshot `1.845` baris/5 hari `as_of 2026-12-18`, `224` likuid).
5. Contoh repair terverifikasi: `COCO 2026-07-08` close agregat 1h `91,512 -> 159,5` dan volume `931M -> 534M` (TV daily `159,5`/`541M`); `CNMA 2026-04-13/14`; factor TV daily glitch (`MINA 2025-07-03`, `BUVA 2025-10-29`) diabaikan sehingga skala 1h konsisten. Sisa return `adj_close` harian `>35%` hanya `14` baris limit-up/down resmi (+/-`35%` tepat).
6. Trainer Colab dipecah agar tiap file `<=400` baris: `train_1h_colab.py` `364`, `colab_1h_features.py` `228`, `colab_1h_sim.py` `101`, `colab_1h_export.py` `92`. Fitur 1H `42` (regime vol, ATR, gap, konteks resmi harian foreign/frequency/value, vol harian, rank vol, median pasar, breadth). Label eksekusi next-open dan simulator fixed-capital non-overlap dengan cap partisipasi `10%`, fee `0,15%/0,25%` + slippage `0,1%` per sisi.
7. Bundle `data/export/hajarkanan_1h_colab_bundle.zip` diregenerasi: `40,46 MB`, isi 4 script + `bars_1h`/`bars_4h`/`bars_daily` + `CARA_PAKAI.txt`, `testzip` bersih; `ml/colab/README.md` diperbarui.

**Verifikasi**: `uv run --directory ml pytest -q` -> `67 passed, 1 warning`. Smoke test Colab `8` simbol/`2` fold/horizon `8`: AUC RF `0,697`, IC HGB rank `0,009`, return bersih negatif karena biaya (mis. RF `-86%`), parity ONNX `<= 1,1e-07`. Full run user di Colab (`2026-12-21`, 225 saham, horizon `8`, 4 fold): AUC RF `0,6957`; return bersih RF `+365,3%` (Sharpe `0,99`, MDD `-62,35%`), HGB rank `+135,2%`, HGB breakout `+164,6%`; `P-06` tetap `OPEN`.
