# Colab Training (`1H` + konteks `4H`/`1D`)

Script standalone [train_1h_colab.py](./train_1h_colab.py) melatih model multi-target untuk timeframe `1H` (~1,34 juta bar, 225 saham IDX) dengan konteks `4H` & `1D` bebas lookahead (di-shift 1 bar/hari selesai), lalu mengekspor model ONNX + golden parity vectors sesuai `CONTRACTS.md`.

Modul pendamping yang wajib ada di folder yang sama:
- [colab_1h_features.py](./colab_1h_features.py) (`54` fitur kausal + label `fixed`, `direction_net`, `atr_breakout`, `triple_barrier`)
- [colab_1h_sim.py](./colab_1h_sim.py) (purged CV, audit akurasi/precision vs baseline, filter ARA & regime breadth, simulator fixed-capital)
- [colab_1h_calibrate.py](./colab_1h_calibrate.py) (recency weighting, inner-fold Platt calibration, threshold selector, opsi LightGBM/XGBoost)
- [colab_1h_candidates.py](./colab_1h_candidates.py) (registri kandidat classifier/ranker)
- [colab_1h_export.py](./colab_1h_export.py) (export ONNX + verifikasi paritas)

## Langkah di Google Colab

1. Upload bundle `data/export/hajarkanan_1h_colab_bundle.zip` (pastikan berisi 6 script Python terbaru di folder ini + `bars_1h.parquet`, `bars_4h.parquet`, `bars_daily.parquet`) ke `/content/`, lalu extract:
   ```python
   !unzip -q /content/hajarkanan_1h_colab_bundle.zip -d /content/hk_1h
   ```
   (Atau upload ulang 6 file `.py` terbaru ke `/content/hk_1h/` untuk menimpa versi lama di bundle.)
2. Install dependency (tambahkan `lightgbm xgboost` untuk kandidat boosting ekstra):
   ```python
   !pip -q install numpy pandas pyarrow scikit-learn onnx onnxruntime skl2onnx lightgbm xgboost
   ```
3. Jalankan mode **triple-barrier + Platt calibration + ensemble + audit precision 80%**:
   ```python
   !python /content/hk_1h/train_1h_colab.py \
     --data-dir /content/hk_1h \
     --out-dir /content/out_1h \
     --label-mode triple_barrier \
     --horizon 14 --pt-mult 1.5 --sl-mult 1.0 \
     --folds 4 --embargo 4 \
     --half-life-days 365 \
     --calibrate --use-extra-libs \
     --target-precision 0.80 \
     --min-prob 0.65 --breadth-min 0.45
   ```
4. Setelah selesai, Colab mengunduh `hajarkanan_1h_models_export.zip` berisi `*.onnx`, `*.golden.json`, `active_manifest_1h.json` (memuat parameter `calibration` Platt dan `recommended_min_prob`), dan `model_leaderboard_1h.json`.

## Eksperimen Menuju Precision / Win-Rate Tinggi (Tanpa Leakage)

Akurasi mentah `>= 80%` di *setiap* bar saham likuid IDX hampir tidak realistis tanpa bias/leakage (atau jebakan kelas timpang, misalnya `MajBase=85%` ketika breakout hanya `15%`). Target yang jujur adalah **precision/win-rate tinggi pada sinyal terpilih** (`P >= thr`) dengan `AUC`, `PR-AUC`, dan `Sharpe` yang sehat:

1. **Bandingkan `label-mode`**:
   - `triple_barrier` (default baru): TP/SL berbasis ATR dari `open` bar `t+1`, menghindari model yang hanya mendeteksi saham volatil.
   - `atr_breakout`: threshold adaptif per volatilitas emiten.
   - `direction_net`: profit bersih `> 0.60%` setelah biaya round-trip.
2. **Uji horizon lebih panjang** (`--horizon 14`, `21`, `28`) agar rasio return terhadap biaya `0.60%` membaik.
3. **Gunakan `--calibrate` + `--min-prob`** (mis. `0.65`, `0.70`, `0.75`): ambil sinyal hanya saat probabilitas terkalibrasi tinggi, tahan kas sisanya.
4. **Filter regime `--breadth-min`** (mis. `0.45` atau `0.50`): hindari entry long saat pasar BEI sedang selloff luas.
5. **Cek kolom audit output**:
   - Selalu bandingkan `Acc50` terhadap `MajBase` (akurasi tebakan kelas mayoritas).
   - Cek `P>=0.70:<prec>(<n>)` dan `P>=0.80:<prec>(<n>)` serta `thr80=<nilai>|unreachable`.

## Catatan

- `active_manifest_1h.json` dipisah sengaja agar tidak menimpa model `1D` (`active_manifest.json`).
- Hasil backtest pada 225 saham likuid hari ini tetap mengandung selection/survivorship bias; perlakukan sebagai alat riset.
- Jika `--use-extra-libs` dipakai, model `lightgbm`/`xgboost` masuk leaderboard dan evaluasi ensemble `ens_1h_top3_v1`, sementara auto-export ONNX tetap memilih pemenang pipeline `sklearn` agar selalu kompatibel dengan `skl2onnx`.
