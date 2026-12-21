# PROBLEM LOG - hajarkanan

Terakhir diperbarui: `2026-12-21`
Dokumen pasangan: [HANDOFF.md](./HANDOFF.md) | Kontrak arsitektur: [CONTRACTS.md](./CONTRACTS.md)

Log ini mencatat seluruh kendala nyata, blocker data, bias pemodelan, bug yang sudah diperbaiki, dan utang teknis yang terukur selama sesi pengembangan. Gunakan ID (`P-xx`) saat merujuk masalah di commit, issue, atau sesi berikutnya.

---

## Ringkasan Status

| ID | Area | Severity | Status | Ringkasan |
|---|---|---|---|---|
| `P-01` | Data IDX | `HIGH` | `RESOLVED` | Backfill resmi IDX `562` tanggal awal + `61` tanggal follow-up (`9.338` baris); total `343.363` baris, `0` gap/duplikat, `foreign`/`frequency`/`value` `100%` |
| `P-02` | Data IPOT | `MEDIUM` | `OPEN` | Endpoint publik `indopremier.com/module/saham/include/*` mengembalikan `HTTP 502 Bad Gateway` |
| `P-03` | Data Intraday | `MEDIUM` | `RESOLVED` | Gap `1h` & batas retensi intraday ditambal via TradingView WS (request maksimum; server batasi plan/retensi) + fallback Yahoo; seluruh bar `zero_vol=0` |
| `P-04` | ML / Backtest | `HIGH` | `OPEN` | Selection/survivorship bias & belum ada slippage dinamis / cap likuiditas di `backtest.py` |
| `P-05` | ML / 1D Model | `MEDIUM` | `DEFERRED` | Model ONNX `1D` aktif belum dilatih ulang pasca-masuknya `100%` data `foreign`/`freq` |
| `P-06` | ML / 1H Colab | `MEDIUM` | `OPEN` | Full run 225 saham: Sharpe `<1`, MDD `>50%`, survivorship bias & filter ARA/ARB belum ada |
| `P-07` | API & Web | `MEDIUM` | `OPEN` | Endpoint & UI chart multi-timeframe + data `fundamentals_tv`, KSEI (`ownership`/`composition`), dan `market_news_rss` belum tersambung |
| `P-08` | Dataset Daily | `LOW` | `MITIGATED` | `bars_daily.parquet` memuat `720` emiten ekstra 1 hari dari impor HAR `2026-12-18` |
| `P-09` | Data TradingView | `LOW` | `RESOLVED` | `52` kolom scanner: `35` penuh, `17` parsial, `0` kosong; `dividend_yield_recent` `220/225`; seluruh kolom teknikal `225/225` |
| `P-10` | Data Emiten | `LOW` | `RESOLVED` | Suspensi resmi `VOKS` IDX `2026-12-11` terverifikasi; `daily` zero-volume resmi ditandai `is_suspended`, intraday berhenti `2026-12-10` |
| `P-11` | Build / Env | `LOW` | `MITIGATED` | `C:\MinGW\bin\gcc.exe` 32-bit gagal compile CGO 64-bit; port `8080` dipakai layanan lain |
| `P-12` | Frontend Lint | `LOW` | `OPEN` | `27` warning Svelte 5.62 `const_tag_deprecated` (`{@const}`) |
| `P-13` | Runtime Live | `MEDIUM` | `OPEN` | Verifikasi live UI browser SvelteKit, bot Telegram, scheduler `17:30 WIB`, & Colab penuh belum dijalankan |
| `P-14` | Data Quality | `LOW` | `RESOLVED` | `2` baris `bad_ohlc` (`BRMS` & `FUJI`, `2021-12-08`) |
| `P-15` | Go Inference | `HIGH` | `RESOLVED` | Duplikat 5 tanggal di screener/overview & bug threshold `IsolationForest` |
| `P-16` | Repo Hygiene | `LOW` | `RESOLVED` | Potensi ter-pushnya file sensitif (`.har`, `.env`) & aset logo lama |
| `P-17` | Data KSEI | `LOW` | `RESOLVED` | Holder-level `>1%` resmi terbatas `10` bulan (`2026-02` -> `2026-11`); arsip komposisi langsung KSEI memperluas histori jadi `36` bulan (`2023-12` -> `2026-11`) |
| `P-18` | Data Berita | `LOW` | `RESOLVED` | Berita live RSS diperluas dengan Google News historis `2018-01-02` -> `2026-12-21`; `62.837` baris unik, `225` simbol, `0` duplikat link |
| `P-19` | Data Quality | `HIGH` | `RESOLVED` | Baris Sabtu, `adj_close` campur Yahoo/IDX, glitch skala `1H`, dan overlap `yahoo_1h` dibersihkan; `bars_daily` `343.205`, `bars_1h` `1.342.732`, `bars_4h` `412.504` |

---

## Detail Masalah Aktif (`OPEN` / `DEFERRED` / `MITIGATED`)

### `P-02` - Endpoint Publik Indo Premier (`IPOT`) Mengembalikan `HTTP 502`
- **Terkait:** [HANDOFF.md#6](./HANDOFF.md#6-langkah-berikutnya-saat-lanjut)
- **Severity / Status:** `MEDIUM` / `OPEN`
- **Bukti terukur (`VERIFIED`):** Minggu malam `2026-12-20 21:55 WIB`, `www.indopremier.com/` mengembalikan `200 OK`, tetapi `data-brokersummary.php`, `ma-topbroker.php`, `ma-marketstatistic.php`, `statistic.php`, dan `corporateaction.php` semuanya `HTTP 502 Bad Gateway` (baik tanpa maupun dengan `Referer`).
- **Kenapa penting:** Endpoint IPOT adalah sumber publik gratis bebas login & bebas Cloudflare untuk `foreign buy/sell` dalam Rupiah & lot + `broker summary` per tanggal historis (`fd=all|F|D`, `board=all|RG|TN|NG`).
- **Langkah verifikasi ulang (jam kerja / Senin):**
  ```powershell
  curl.exe -i "https://www.indopremier.com/module/saham/include/data-brokersummary.php?code=BBCA&start=02/24/2025&end=02/24/2025&fd=F&board=RG"
  ```
  Jika `HTTP 200`, bangun `ml/src/hajarkanan_ml/sources/ipot.py` untuk backfill `2025-02-24` s/d `2026-12-17` pada 225 saham.

### `P-04` - Selection/Survivorship Bias & Slippage di Backtest `1D`
- **Terkait:** [HANDOFF.md#3b](./HANDOFF.md#b-kualitas--batasan-sumber-data-lain)
- **Severity / Status:** `HIGH` / `OPEN`
- **Bukti terukur (`VERIFIED`):** Hasil backtest `1D` lama terlalu optimistis (`hgb_breakout_5d_v1`: `58.5x`, `rf_breakout_5d_v1`: `42.9x`, `hgb_rank_5d_v1`: `33.7x`, MDD `-51%..-61%`).
- **Akar masalah:** 225 saham dipilih dari yang likuid *hari ini* (`2026-12-18`) lalu diuji balik 6 tahun ke belakang, plus `backtest.py` belum memiliki slippage dinamis maupun cap partisipasi terhadap volume harian (terutama di saham small-cap).
- **Langkah perbaikan:** Tambahkan model slippage berbasis volatilitas/rasio nilai order terhadap `value_idr`, batasi max partisipasi (mis. `<= 2%` volume harian), dan pertimbangkan opsi universe point-in-time penuh (termasuk emiten yang dulu likuid lalu turun/delisting) saat melakukan evaluasi final.

### `P-05` - Model ONNX `1D` Belum Memanfaatkan Fitur Foreign Flow & Frequency
- **Terkait:** [HANDOFF.md#3b](./HANDOFF.md#b-kualitas--batasan-sumber-data-lain)
- **Severity / Status:** `MEDIUM` / `DEFERRED` (menunggu user)
- **Fakta:** `data/models/active_manifest.json` (`rf_breakout_5d_v1`, `hgb_rank_5d_v1`, `iforest_anomaly_v1`) dilatih saat `foreign_available_pct = 0.0%`. Sekarang `features_daily.parquet` (`343.363` baris) sudah punya `100%` data resmi IDX (`foreign`/`frequency`/`value`).
- **Tindakan nanti (oleh user):** Jalankan `uv run --directory ml hajarkanan-ml train --folds 4 --horizon 5 --embargo 2` dan reload di Go backend. Setelah cleaning `P-19`, `features_daily.parquet` berisi `343.205` baris.

### `P-06` - Biaya Transaksi Round-Trip Menekan Strategy `1H`
- **Terkait:** [HANDOFF.md#3b](./HANDOFF.md#b-kualitas--batasan-sumber-data-lain)
- **Severity / Status:** `MEDIUM` / `OPEN`
- **Bukti terukur (`VERIFIED`):** Smoke test `ml/colab/train_1h_colab.py` (8 simbol, 2 fold, `horizon=8` bar) menghasilkan `AUC=0.6987` (RF) dan `IC=0.0409` (Ridge), tetapi `total_return=-63%` karena rebalancing tiap 8 jam tergerus fee beli `0,15%` + jual `0,25%`.
- **Langkah selanjutnya:** Di Google Colab pada 225 saham penuh, bandingkan `--horizon 8`, `14`, `21`, dan tambahkan threshold probabilitas/top-K lebih selektif sebelum menilai profitabilitas.
- **Update `2026-12-21`:** simulator Colab kini memakai eksekusi open bar berikutnya, periode non-overlap, cap partisipasi `10%` `value_idr`, dan biaya round-trip `0,60%` (`0,15%` beli + `0,25%` jual + slippage `0,1%` per sisi). Smoke test `8` simbol/`2` fold/horizon `8`: AUC RF `0,6966`, IC HGB rank `0,0087`, `total_return` `-77%..-87%`, `avg_exposure` `0,46-0,69`. Hasil negatif ini konsisten dengan biaya tinggi; status tetap `OPEN` sampai evaluasi penuh di Colab dengan horizon/threshold lebih selektif.
- **Full run Colab `2026-12-21` (oleh user, 225 saham, `1.342.732` bar, `horizon=8`, `4` fold):** AUC RF `0,6957`, HGB `0,6867`, logreg `0,6789`; IC HGB rank `0,0219`, ridge `0,0089`. Return bersih setelah biaya (total OOF, bukan annualized): RF `+365,3%` (Sharpe `0,99`, MDD `-62,35%`, exposure `0,37`), HGB breakout `+164,6%` (Sharpe `0,73`, MDD `-56,14%`), HGB rank `+135,2%` (Sharpe `0,66`, MDD `-61,91%`), logreg `-13,8%`, ridge `-26,3%`. Status tetap `OPEN`: Sharpe `<1`, drawdown `>50%`, survivorship bias, dan filter ARA/ARB belum ada.

### `P-07` - Integrasi Dataset Baru & Model `1H` ke Go API + SvelteKit
- **Terkait:** [HANDOFF.md#6](./HANDOFF.md#6-langkah-berikutnya-saat-lanjut)
- **Severity / Status:** `MEDIUM` / `OPEN`
- **Cakupan belum terhubung:**
  - `active_manifest_1h.json` (output Colab) belum dimuat Go backend (saat ini hanya `active_manifest.json` untuk `1D`).
  - View DuckDB `bars_1m..bars_1mo`, `fundamentals_tv`, `ksei_ownership_monthly`, `ksei_composition_monthly`, dan `market_news_rss` belum diekspos via endpoint REST `/api/v1/*` maupun komponen UI di `web/`.

### `P-08` - 720 Emiten Ekstra 1 Hari di `bars_daily.parquet`
- **Severity / Status:** `LOW` / `MITIGATED`
- **Fakta:** Impor `idx_summary_2026-12-18.json` (945 emiten dari HAR) menambah `720` emiten non-universe dengan `1` hari data ke `bars_daily.parquet` dan `data/export/stocks/*.json`.
- **Mitigasi:** Semuanya otomatis `in_liquid_universe=false`; universe likuid aktif `224` per `2026-12-18` (225 daftar likuid minus `VOKS` yang disuspensi). Jika ingin repo export lebih ramping, filter ekspor `stocks/*.json` hanya untuk simbol di `data/symbols_liquid_1b.csv` atau `in_liquid_universe=true`.

### `P-11` - Lingkungan Build Windows CGO & Konflik Port `8080`
- **Terkait:** [HANDOFF.md#3d](./HANDOFF.md#d-kendala-lingkungan--build-lokal)
- **Severity / Status:** `LOW` / `MITIGATED`
- **Mitigasi:**
  - Gunakan `CC=C:\msys64\mingw64\bin\gcc.exe` (GCC 14.2.0 64-bit) dengan `C:\msys64\mingw64\bin` di `PATH`; jangan pakai `C:\MinGW\bin\gcc.exe` (32-bit).
  - `.env` memakai `API_PORT=7372` dan `web/.env` memakai `PUBLIC_API_BASE_URL=http://localhost:7372/api/v1` karena port `8080` sudah digunakan layanan lain di mesin lokal.

### `P-12` - Warning Svelte 5.62 `const_tag_deprecated`
- **Severity / Status:** `LOW` / `OPEN`
- **Fakta:** `pnpm --dir web check` menghasilkan `0` errors dan `27` warnings terkait `{@const}` di 5 file (`AppShell.svelte`, `CandlestickChart.svelte`, `EquityCurveChart.svelte`, `ForeignFlowChart.svelte`, `models/+page.svelte`). Tidak memblokir build, tapi perlu dirapikan sebelum naik versi Svelte.

### `P-13` - Verifikasi Live yang Belum Dijalankan
- **Severity / Status:** `MEDIUM` / `OPEN`
- **Checklist belum diverifikasi live:**
  1. Tampilan UI `web/` di browser terhadap server Go di `http://localhost:7372`.
  2. Polling `TELEGRAM_BOT_TOKEN` nyata & pairing `/pair <KODE>` end-to-end.
  3. Scheduler harian otomatis `17:30 WIB` (`SCHEDULER_ENABLED=true`).
  4. `DONE (2026-12-21)`: eksekusi penuh `ml/colab/train_1h_colab.py` pada 225 saham (`1.342.732` bar) di Google Colab; hasil ringkas di `P-06`.
  5. Workflow `.github/workflows/ci.yml` di GitHub Actions (repo belum di-push).

---

## Masalah yang Sudah Diselesaikan (`RESOLVED`)

### `P-01` - Gap Data Resmi IDX `2025-02-24` s/d `2026-12-17`, Celah `2020-2021`, & Sel Symbol-Date Hilang
- **Status:** `HIGH` / `RESOLVED` (`2026-12-20`, follow-up `2026-12-21`).
- **Perbaikan (`VERIFIED`):** CLI `fetch-idx` menarik JSON resmi `GetStockSummary` memakai `curl_cffi` (`impersonate=chrome136`, otorisasi operator) + opsional proxy pool URnetwork (key hanya dari env `URNETWORK_API_KEY`, tidak di-commit). Hasil digabung ke `data/raw/eod/idx_imports/idx_summary_merged.parquet` lalu `rebuild_curated_bars`.
- **Backfill awal:** `562` tanggal / `97.902` baris celah terisi (`434` hari `2025-02-24` -> `2026-12-17` untuk `225` saham + `128` hari celah lama `BULL`/`SIMP`/`CPIN` `2020-12-15` -> `2021-07-01`). Run utama `560` tanggal: `402` proxy hit + `158` direct hit, `0` gagal, `0` kosong.
- **Follow-up `2026-12-21`:** `find_missing_idx_dates` kini mendeteksi sel symbol-date absen di dalam rentang aktif; `61` tanggal tertarget, `9.338` baris berhasil ditarik (`61` direct hit, `0` proxy, `0` gagal/kosong), merge dedup menambah `62` baris bersih. Total raw + curated `343.363` baris (`945` emiten, `1.790` tanggal, `2019-07-29` -> `2026-12-18`); `find_missing_idx_dates` -> `0`.
- **Verifikasi:** pada `225` saham likuid (`342.643` baris) dan seluruh `343.363` baris: `foreign_available=100%`, `frequency_available=100%`, `value_source=idx_official=100%`, `bad_ohlc=0`, duplikat `(symbol,date)=0`; `features_daily.parquet` selaras `343.363` baris dan `0` null pada `foreign_buy`/`foreign_sell`/`frequency`/`foreign_net`; `BULL`/`SIMP`/`AALI` masing-masing `1.790` baris penuh. `8.892` baris `volume=0` (`8.782` likuid) adalah bar no-trade/suspensi resmi, ditandai `is_suspended` dan dikecualikan dari universe.
- **Catatan proxy:** `20` proxy URnetwork terdaftar; untuk IDX `18/20` kena `403 cf-mitigated=challenge` dan `1-2` lolos intermiten sehingga kode memakai probe + fallback direct. Tidak ada solver CAPTCHA maupun angka pasar karangan.

### `P-03` - Batas Retensi & Gap Intraday Yahoo Finance
- **Terkait:** [HANDOFF.md#2](./HANDOFF.md#2-inventaris-dataset-terkini-data-gitignored)
- **Status:** `MEDIUM` / `RESOLVED`
- **Bukti terukur (`VERIFIED`):** batas gratis Yahoo `1m=7d`, `5m/15m/30m=60d`, `1h=730d` (request `6y` -> `HTTP 422`). Yahoo juga mengembalikan sesi parsial/volume `0` pada gap `1h`, dan bar intraday lama bervolume `0`.
- **Solusi:** `ml/src/hajarkanan_ml/sources/tradingview_intraday.py` meminta hingga `100000` bar/simbol/TF dari TradingView public chart websocket (`60/30/15/5/1` menit) tanpa login; server membatasi sesuai plan/retensi dan mengakhiri dengan `data_completed=limit` (atau `=end` untuk histori lebih pendek). `fetch-mtf` menjadikannya primary dengan fallback Yahoo (`yahoo_intraday.py`). Merge dedup `(symbol, ts_utc)` dengan incoming mengalahkan overlap; bar `volume <= 0` difilter di parser, merge, dan pipeline (`drop_zero_volume_bars`); `4h` di-resample ulang dari `1h`.
- **Tidak ada celah gratis untuk seluruh histori (`VERIFIED`):** `request_more_data` hanya menambah hingga batas yang sama, `modify_series` time-range/period-back tetap kena limit, replay intraday ditolak `intraday_not_permitted` (paywall), dan halaman support TradingView menyatakan batas plan (`5000` basic + ekstra; berbayar lebih tinggi) tidak dapat diperpanjang.
- **Verifikasi penuh (`VERIFIED`, `2026-12-21`):** `fetch-mtf` 225 saham x 5 TF -> `0` gagal; refresh `1h` `2026-12-21` -> `0` gagal. `1h`: `1.344.063` baris (`2017-01-03 09:00` -> `2026-12-21 15:00` WIB; `VOKS` max `2026-12-10 16:00`), `4h`: `412.884` (`-> 2026-12-21 14:00`), `30m`: `1.250.831` (`2018-01-02` -> `2026-12-18`), `15m`: `1.161.176` (`2022-03-01` -> `2026-12-18`), `5m`: `1.153.285` (`2023-11-13` -> `2026-12-18`), `1m`: `1.284.698` (`2025-06-30` -> `2026-12-18`); `1w`: `74.175`, `1mo`: `17.986`. Seluruh `1h/4h/30m/15m/5m/1m`: `0` duplikat, `0` `bad_ohlc`, `0` `zero_vol`. Semua view DuckDB selaras dengan Parquet. Setelah cleaning `P-19` (`2026-12-21`): `1h` `1.342.732` baris dan `4h` `412.504` baris.

### `P-09` - `dividend_yield_recent` Kosong di TradingView Scanner
- **Status:** `LOW` / `RESOLVED` (`2026-12-20`).
- **Perbaikan (`VERIFIED`):** CLI `fetch-tv` (curl_cffi + proxy URnetwork; `20/20` proxy lolos untuk TradingView) memetakan `dividends_yield_current` (fallback `dividends_yield`) ke `dividend_yield_recent` tanpa mengubah skema `52` kolom. Mapping scanner diperbaiki (`TV_FIELD_MAP`) dan `QUERY_COLUMNS` didedup.
- **Hasil:** `225/225` baris; `35` kolom penuh (`225/225`), `17` kolom parsial (`175-222/225`), `0` kolom kosong. `dividend_yield_recent` `220/225` (`97,78%`); `5` emiten tanpa field dividen (`GULA`, `MPXL`, `PIPA`, `PPRI`, `TGUK`). Seluruh kolom teknikal (`value_traded`, `volatility_*`, `rsi`, `rsi7`, `macd_*`, `adx`, `atr`, `perf_*`, `price_52_week_*`, `recommend_all`, rata-rata volume) `225/225`. `data/export/fundamentals_tv.json` dan Parquet/DuckDB sinkron.

### `P-10` - Baris `volume=0` & Emiten `VOKS` Berhenti di `2026-12-10`
- **Status:** `LOW` / `RESOLVED` (`2026-12-21`).
- **Fakta (`VERIFIED`):** `VOKS` memiliki `volume=0`, `frequency=0`, `value_idr=0` dan OHLC datar sejak `2026-12-11` s/d `2026-12-18` di `daily`, sehingga data intraday berhenti di `2026-12-10` (max bar `1h` `2026-12-10 16:00` WIB). Bukti resmi: `data/raw/idx_summary_imports/har_extras/suspend_announcements.json` memuat `Judul="Temporary Trading Suspension of the Shares / Penghentian Sementara Perdagangan Saham PT Voksel Electric Tbk. (VOKS)"`, `Date=2026-12-11T00:00:00`, `Info_Type=Suspend`, PDF `/Portals/0/StaticData/NewsAndAnnouncement/ANNOUNCEMENTSTOCK/Exchange/2026/DES/20261211-WAS_Suspensi_VOKS.pdf` (`200 OK`).
- **Penanganan:** seluruh `8.892` baris `daily` `volume=0` (`8.782` likuid) ditandai `is_suspended` dan dikecualikan dari universe point-in-time; `VOKS` tidak masuk universe likuid `2026-12-18` (`224` emiten). Bar intraday bervolume `0` (legacy Yahoo/error) difilter total -> `zero_vol=0` di semua timeframe intraday.
- **Catatan:** `10` baris zero-volume likuid dengan `close != prev_close` adalah bar pertama simbol tanpa `prev_close`; tidak ada zero-volume dengan perubahan harga setelah bar sebelumnya tersedia. Emiten IPO baru (`CBDK`, `RATU`, `AADI`) wajar memiliki `< 500` bar.

### `P-14` - 2 Baris `bad_ohlc` pada `2021-12-08` (`BRMS` & `FUJI`)
- **Penyebab:** Ketidakkonsistenan pembulatan/penyesuaian upstream Yahoo (`BRMS`: `open=104.88 < low=106.74`, `FUJI`: `open=496 > high=488`).
- **Perbaikan:** Ditambahkan clamp amplop OHLC (`high >= max(open, close)`, `low <= min(open, close)`) di [storage.py](./ml/src/hajarkanan_ml/storage.py). `bars_daily.parquet` dibangun ulang -> `bad_ohlc=0`.

### `P-15` - Duplikat Multi-Tanggal & Bug Threshold `IsolationForest` di Go
- **Penyebab:** `feature_snapshot.json` menyimpan `5` hari terakhir, sehingga Go awalnya memproses semua `5` tanggal sebagai 1 hari (muncul duplikat `5x ASII`), dan heuristik rentang `[-0.01, 1.01]` menganggap skor `decision_function` `IsolationForest` (`0.072..0.147`) sebagai probabilitas sehingga semua saham ter-flag `anomaly`.
- **Perbaikan:** Filter ketat `row.Date == as_of_date` di `scoring.go`, `handlers_public.go`, dan `handlers_screener.go`; ambang resmi sklearn `score < 0.0` untuk `isolation_forest`. Terverifikasi live pada `225` saham (`strong_buy=1`, `buy=1`, `neutral=90`, `watch_risk=114`, `anomaly=19`).

### `P-16` - Risiko Commit File Sensitif & Draft Aset Lama
- **Perbaikan:** `.gitignore` diperketat untuk mengecualikan `.env`, `web/.env`, `*.har`, `*-analysis.md`, `assets/renders/`, dan `data/`. Draft SVG lama dan `logo-icon-alt.png` sudah dibersihkan; identitas final Konsep B + `Plus Jakarta Sans` & `JetBrains Mono` (`logo-banner.png`, `social-preview.png`) terpasang.

### `P-17` - Sejarah KSEI `>1%` Terbatas & Komposisi Kepemilikan Efek
- **Status:** `LOW` / `RESOLVED` (`2026-12-21`).
- **Holder-level:** rilis resmi `>1%` baru mulai dipublikasikan Februari 2026; `10` bulan tersedia (`2026-02-27` -> `2026-11-30`, `16.493` baris untuk `225` saham likuid). Tidak ada sumber resmi/mirror lebih lama, dan tidak dilakukan bypass.
- **Perluasan:** `fetch-ksei --all-equities --pages 5` menarik langsung `36` arsip `BalanceposEfek*.zip` dari halaman KSEI (`2023-12-29` -> `2026-11-30`) ke `data/curated/ksei_composition_monthly.parquet`: `35.513` baris `EQUITY`, `1.013` simbol, `0` gagal, `0` duplikat `(symbol, as_of)`. View `ksei_composition_monthly` dibuat di DuckDB. Dataset ini agregat lokal/asing per tipe investor, bukan holder-level.

### `P-18` - Perluasan Berita Historis di Luar Live RSS
- **Status:** `LOW` / `RESOLVED` (`2026-12-21`).
- **Perbaikan:** `fetch-news` menggabungkan RSS live Kontan/CNBC dengan Google News RSS per jendela 3 bulan (`after`/`before`), membersihkan HTML/zero-width, menandai simbol likuid, dan merge dedup berbasis `link` sambil menggabungkan `mentioned_symbols`.
- **Hasil (`VERIFIED`):** run `2025-01-01` -> `2026-12-21` menarik `43.507` item Google News; `3` jendela (`MSJA`, `SSIA`, `TAPG`) sempat `HTTP 429` lalu berhasil di-retry (`+58` item). Perluasan `2018-01-01` -> `2024-12-31` menarik `43.821` item Google News; `2` jendela `KIJA` sempat `HTTP 429` lalu berhasil di-retry (`+9` item). Total `market_news_rss.parquet`: `62.837` baris unik (`google_news` `62.642`, `cnbc_indonesia` `140`, `kontan` `55`), `225` simbol ter-match, `0` duplikat link, `0` tanggal gagal parse, rentang `2018-01-02` -> `2026-12-21`; `163` baris live tidak menyebut simbol likuid. Distribusi tahunan: `2018` `2.082`, `2019` `2.881`, `2020` `3.067`, `2021` `4.587`, `2022` `5.149`, `2023` `6.376`, `2024` `6.467`, `2025` `8.637`, `2026` `23.591`. View `market_news_rss` sinkron di DuckDB (`62.837`). Cakupan Google News pra-2015 sangat tipis sehingga tarikan dimulai `2018`.

### `P-19` - Baris Weekend, `adj_close` Tidak Konsisten, & Glitch Skala `1H`
- **Status:** `HIGH` / `RESOLVED` (`2026-12-21`).
- **Bukti terukur (`VERIFIED`):**
  - `158` baris `idx_import` bertanggal Sabtu `2021-05-22` (IDX tutup) lolos dari `normalize_bars_df` yang hanya membuang Minggu, sehingga `adj_close` meloncat (`BBCA` `2021-05-22` `adj=33000` -> `2021-05-24` `5349,99`, return `-83,8%` padahal raw `-4,2%`).
  - Batas awal histori Yahoo `2020-12-15` membuat baris IDX-only (`adj_close=close`) bertemu baris Yahoo adjusted (`BBCA -83,4%`, `DSSA -99,6%`).
  - API Yahoo salah menyesuaikan aksi korporasi pada beberapa jendela (`FORU 2026-09-14`, `PACK 2026-01-12`, `COCO 2025-09-30..10-08` & `2026-06-29..07-08`, `BNBR 2023-02-16`, `ADRO 2024-11-28`).
  - `bars_1h` mencampur `tradingview_1h` `1.342.732` + `yahoo_1h` `1.331` baris di `102` simbol (tidak ada simbol yahoo-only); glitch skala TV 1H `COCO 2026-07-08` (agregat close `91,512` vs TV daily `159,5`; volume `931M` vs `541M`).
- **Perbaikan:** referensi TV daily (`adjustment: splits`, tanpa dividen) disimpan di `data/raw/eod/tradingview_daily/`; `price_adjust.py` menghitung factor `TV/raw IDX`, membuang glitch factor 1 hari yang terisolasi, lalu `adj_close = close * factor` (fallback `adj_close` lama untuk simbol tanpa referensi). `normalize_bars_df` membuang Sabtu+Minggu. `clean_intraday_bars` membuang `yahoo_1h` yang overlap, weekend, dan bar zero-volume, serta me-rescale OHLC 1H bila seluruh bar hari itu adalah kelipatan seragam dari OHLC daily bersih (volume dibagi skala yang sama).
- **Verifikasi:** `bars_daily` `343.205` baris/`945` simbol/`0` baris weekend; `bars_1h` `1.342.732` (`tradingview_1h` saja); `bars_4h` `412.504`; `bars_1w` `74.174`; `bars_1mo` `17.986`; `features_daily`/snapshot/stocks/DuckDB views dibangun ulang; `14` return `adj_close` harian `>35%` semuanya limit-up/down resmi `+/-35%`; `uv run --directory ml pytest -q` -> `67 passed, 1 warning`. Test regresi: `ml/tests/test_price_adjust.py` + `test_normalize_bars_drops_weekend_rows`.
