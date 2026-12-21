# Colab Training (`1H` + konteks `4H`/`1D`)

Script standalone [train_1h_colab.py](./train_1h_colab.py) melatih model multi-target untuk timeframe `1H` (~1,34 juta bar, 225 saham IDX) dengan konteks `4H` & `1D` bebas lookahead (di-shift 1 bar/hari selesai), lalu mengekspor model ONNX + golden parity vectors sesuai `CONTRACTS.md`.

Modul pendamping yang wajib ada di folder yang sama: [colab_1h_features.py](./colab_1h_features.py) (fitur/label), [colab_1h_sim.py](./colab_1h_sim.py) (split purged + simulator), [colab_1h_export.py](./colab_1h_export.py) (export ONNX + parity).

## Langkah di Google Colab

1. Upload bundle siap pakai `data/export/hajarkanan_1h_colab_bundle.zip` (`40,46 MB`) ke `/content/`, lalu extract:
   ```python
   !unzip -q /content/hajarkanan_1h_colab_bundle.zip -d /content/hk_1h
   ```
   Isi bundle: `train_1h_colab.py`, `colab_1h_features.py`, `colab_1h_sim.py`, `colab_1h_export.py`, `bars_1h.parquet` (`28,73 MB`), `bars_4h.parquet` (`9,69 MB`), `bars_daily.parquet` (`10,60 MB`), dan `CARA_PAKAI.txt`.
   Alternatif manual: upload 3 file Parquet dan 4 file Python ke `/content/hk_1h/` (atau Google Drive `/content/drive/MyDrive/hajarkanan/curated/`).
2. Jalankan di satu cell Colab:
   ```python
   !pip -q install numpy pandas pyarrow scikit-learn onnx onnxruntime skl2onnx
   !python /content/hk_1h/train_1h_colab.py --data-dir /content/hk_1h --out-dir /content/out_1h --horizon 8 --breakout-thr 0.03 --folds 4
   ```
3. Setelah selesai, Colab otomatis mengunduh `hajarkanan_1h_models_export.zip` berisi:
   - `*.onnx` (classifier pemenang, ranker pemenang, dan `iforest_1h_anomaly_v1`)
   - `*.golden.json` (25 vektor paritas numerik untuk cek `onnxruntime` di Go)
   - `active_manifest_1h.json`
   - `model_leaderboard_1h.json`

## Fitur & Simulator

- Fitur 1H: return multi-horizon, volatilitas (`vol_8b`, `vol_24b`, regime, ATR), geometri bar, RSI/MA, likuiditas, jam sesi, konteks `4H` dan `1D` (return, MA, volatilitas), konteks resmi harian `foreign_net/volume`, rasio `frequency`, rasio `value_idr`, serta rank cross-sectional dan breadth pasar. Semua konteks memakai bar/hari yang sudah selesai (tanpa lookahead).
- Label: eksekusi di open bar berikutnya, keluar `horizon` bar kemudian (`fwd_exec_ret`), sehingga target sama dengan asumsi simulator.
- Split CV: purged + embargo per timestamp, dengan purge `horizon + 1` bar.
- Simulator: modal tetap Rp 1 miliar, periode non-overlap, top-5, bobot per posisi dibatasi `10%` dari `value_idr` bar masuk, biaya round-trip `0,60%` (`0,15%` beli + `0,25%` jual + slippage `0,1%` per sisi), metrik return/Sharpe/max drawdown/win rate/exposure.

## Catatan

- `active_manifest_1h.json` dipisah sengaja agar tidak menimpa model `1D` (`active_manifest.json`) sebelum pipeline export fitur `1H` diaktifkan untuk Go backend.
- Ubah `--horizon` (jumlah bar `1H`, default `8` bar ~ 1-2 hari bursa) dan `--breakout-thr` (default `0.03` = `+3%`) sesuai strategi.
- Jangan anggap hasil backtest di Colab bebas bias: daftar 225 saham dipilih dari likuiditas saat ini (selection/survivorship bias). Simulator sudah memakai biaya dan cap partisipasi, tetapi asumsi fill penuh di open berikutnya tetap optimistis untuk saham tipis.
- Contoh full run (225 saham, horizon `8`, 4 fold): AUC RF `0,6957`; return bersih RF `+365%` tetapi Sharpe `0,99` dan MDD `-62%`. Baca return total bersama Sharpe/MDD, bukan sendiri-sendiri.
