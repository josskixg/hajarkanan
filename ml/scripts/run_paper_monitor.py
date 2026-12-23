"""Forward 30-day profit-locked shadow monitor using live TradingView WS + ONNX models.

Usage (from repo root):
    uv run --directory ml python scripts/run_paper_monitor.py --timeframes 1d,4h,1h,30m,15m
"""

from __future__ import annotations

import argparse
import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime as ort
import pandas as pd

from hajarkanan_ml.mtf import resample_4h_idx
from hajarkanan_ml.mtf_features import build_mtf_panel
from hajarkanan_ml.paper_track import (
    filter_actionable_signals,
    load_ledger,
    record_signals,
    save_ledger,
    settle_open_trades,
)
from hajarkanan_ml.sources.ihsg import fetch_and_save_indices
from hajarkanan_ml.sources.tradingview_intraday import fetch_tv_intraday_bars


def _score_onnx(model_path: Path, meta: dict[str, Any], df: pd.DataFrame) -> np.ndarray:
    cols: list[str] = meta["feature_names"]
    imp = np.asarray(meta["impute_values"], dtype=np.float32)
    raw = df[cols].to_numpy(dtype=np.float32)
    clean = np.where(np.isfinite(raw), raw, imp[None, :]).astype(np.float32)
    sess = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
    out = sess.run([meta["output_name"]], {meta["input_name"]: clean})[0]
    return np.asarray(out[:, meta.get("output_index", 1)], dtype=np.float64)


def _compute_ara_lock(df: pd.DataFrame) -> pd.Series:
    ret = df["ret_1b"].fillna(0.0) if "ret_1b" in df.columns else pd.Series(0.0, index=df.index)
    high = df["high"] if "high" in df.columns else pd.Series(np.nan, index=df.index)
    low = df["low"] if "low" in df.columns else pd.Series(np.nan, index=df.index)
    flat_hl = high.notna() & low.notna() & (high == low)
    return ((ret >= 0.24) | (flat_hl & (ret >= 0.19))).astype(bool)


def _clean_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cleaned: list[dict[str, Any]] = []
    for rec in records:
        row: dict[str, Any] = {}
        for k, v in rec.items():
            if isinstance(v, float) and not math.isfinite(v):
                row[k] = None
            else:
                row[k] = v
        cleaned.append(row)
    return cleaned


def _refresh_live_bars(symbols: list[str], cur_dir: Path, timeframes: list[str], workers: int) -> None:
    idx_tfs = tuple(sorted({"1d", "1h", *(tf for tf in timeframes if tf in ("30m", "15m"))}))
    fetch_and_save_indices(cur_dir, timeframes=idx_tfs, aliases=("IHSG", "LQ45", "IDX30"))
    for tf in timeframes:
        fetch_tf = "1h" if tf in ("4h", "1d") else tf
        inc, _ = fetch_tv_intraday_bars(symbols, fetch_tf, n_bars=400, workers=workers)
        if inc.empty:
            continue
        inc = inc[inc["volume"] > 0].copy()
        path = cur_dir / f"bars_{fetch_tf}.parquet"
        if path.exists():
            old = pd.read_parquet(path)
            merged = pd.concat([old, inc], ignore_index=True)
            merged = merged.drop_duplicates(subset=["symbol", "ts_utc"], keep="last")
        else:
            merged = inc
        merged = merged.sort_values(["symbol", "ts_utc"]).reset_index(drop=True)
        merged.to_parquet(path, index=False)
    p1h = cur_dir / "bars_1h.parquet"
    if p1h.exists():
        b1h = pd.read_parquet(p1h)
        resample_4h_idx(b1h).to_parquet(cur_dir / "bars_4h.parquet", index=False)
        daily = (
            b1h.sort_values(["symbol", "ts_utc"])
            .groupby(["symbol", "date"], sort=True, as_index=False)
            .agg(
                open=("open", "first"),
                high=("high", "max"),
                low=("low", "min"),
                close=("close", "last"),
                volume=("volume", "sum"),
                value_idr=("value_idr", "sum"),
            )
        )
        daily["adj_close"] = daily["close"]
        daily.to_parquet(cur_dir / "bars_daily_from_1h.parquet", index=False)


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="Update live bars + IHSG, settle open shadow trades, and score MTF ONNX models."
    )
    ap.add_argument("--data-dir", default="../data")
    ap.add_argument("--timeframes", default="1d,4h,1h,30m,15m")
    ap.add_argument("--min-brk", type=float, default=0.70)
    ap.add_argument("--max-crash", type=float, default=0.25)
    ap.add_argument("--max-per-day", type=int, default=3)
    ap.add_argument("--min-price", type=float, default=100.0)
    ap.add_argument("--min-value-idr", type=float, default=5e8)
    ap.add_argument("--stop-loss", type=float, default=None)
    ap.add_argument("--take-profit", type=float, default=None)
    ap.add_argument("--horizon-days", type=int, default=30)
    ap.add_argument("--ledger-path", default=None, help="Optional override for shadow ledger JSON")
    ap.add_argument("--signals-path", default=None, help="Optional override for latest signals JSON")
    ap.add_argument("--require-ihsg-up", action="store_true")
    ap.add_argument("--no-fetch", action="store_true", help="Skip live TradingView WS refresh")
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()
    if args.max_per_day < 0:
        ap.error("--max-per-day must be >= 0")
    if args.min_price < 0 or args.min_value_idr < 0:
        ap.error("--min-price and --min-value-idr must be >= 0")
    if args.stop_loss is not None and not (0.0 < args.stop_loss < 1.0):
        ap.error("--stop-loss must be strictly between 0 and 1")
    if args.take_profit is not None and args.take_profit <= 0.0:
        ap.error("--take-profit must be > 0")
    if args.horizon_days < 1:
        ap.error("--horizon-days must be >= 1")
    return args


def _print_summary(summary: dict[str, Any], horizon_days: int) -> None:
    pf_txt = "inf" if summary.get("profit_factor_infinite") else str(summary.get("profit_factor"))
    print(
        f"[SHADOW {horizon_days}D] ready_for_live={summary['ready_for_live']} "
        f"closed={summary['closed_trades']} open={summary['open_trades']} "
        f"days={summary['unique_days']} pf={pf_txt} ev={summary['avg_net_ret']} "
        f"wr={summary['win_rate_net']} day_wr={summary['day_equal_win_rate']} "
        f"ci95_lo={summary['wilson_ci_95_low']} worst_day={summary['worst_day_ret']}"
    )
    if summary.get("readiness_reasons"):
        print("[GATE] blocked:", "; ".join(summary["readiness_reasons"]))


def main() -> int:
    args = _parse_args()
    data_dir = Path(args.data_dir)
    cur_dir = data_dir / "curated"
    models_dir = data_dir / "models"
    export_dir = data_dir / "export"
    ledger_path = Path(args.ledger_path) if args.ledger_path else export_dir / "paper_ledger.json"
    signals_path = Path(args.signals_path) if args.signals_path else export_dir / "mtf_signals_latest.json"
    tfs = [t.strip().lower() for t in args.timeframes.split(",") if t.strip()]

    manifest = json.loads((models_dir / "mtf_manifest.json").read_text(encoding="utf-8"))
    by_tf_role = {(m["timeframe"], m["role"]): m for m in manifest["models"]}
    sym_csv = data_dir / "symbols_liquid_1b.csv"
    if sym_csv.exists():
        symbols = pd.read_csv(sym_csv)["symbol"].astype(str).tolist()
    elif (cur_dir / "bars_1h.parquet").exists():
        symbols = sorted(
            pd.read_parquet(cur_dir / "bars_1h.parquet", columns=["symbol"])["symbol"].astype(str).unique().tolist()
        )
    else:
        symbols = []
    if not args.no_fetch and symbols:
        _refresh_live_bars(symbols, cur_dir, tfs, args.workers)

    sectors_p = cur_dir / "fundamentals_tv.parquet"
    sectors_df = pd.read_parquet(sectors_p) if sectors_p.exists() else pd.DataFrame()
    all_signals: dict[str, list[dict[str, Any]]] = {}
    lookback_days_by_tf = {"1d": 140, "4h": 70, "1h": 35, "30m": 25, "15m": 18}
    out_cols = (
        "symbol", "dt_wib", "close", "value_idr", "ret_1b", "ara_lock",
        "mkt_breadth", "ihsg_trend_up", "ihsg_ma_dist_20",
        "p_brk", "p_crash", "edge_score", "signal",
    )

    for tf in tfs:
        m_brk = by_tf_role.get((tf, "brk"))
        m_crsh = by_tf_role.get((tf, "crash"))
        if not m_brk or not m_crsh:
            continue
        b_name = "bars_daily_from_1h.parquet" if tf == "1d" else f"bars_{tf}.parquet"
        i_name = f"indices_{tf}.parquet"
        if not (cur_dir / b_name).exists() or not (cur_dir / i_name).exists():
            continue
        bars_df = pd.read_parquet(cur_dir / b_name)
        idx_df = pd.read_parquet(cur_dir / i_name)
        kcol = "date" if tf == "1d" else "ts_utc"
        # Use recent window sufficient for MA80/rolling-40 beta warmup without excessive RAM.
        uniq_dates = sorted(bars_df["date"].unique())
        cutoff = str(uniq_dates[max(0, len(uniq_dates) - lookback_days_by_tf.get(tf, 60))])
        recent = bars_df[bars_df["date"] >= cutoff].copy()
        panel, _ = build_mtf_panel(recent, idx_df, key_col=kcol, sectors_df=sectors_df, use_ihsg=True)

        settled_n = settle_open_trades(ledger_path, recent, timeframe=tf)
        latest_idx = panel.groupby("symbol", sort=False)[kcol].idxmax()
        lat = panel.loc[latest_idx].copy().reset_index(drop=True)
        lat["ara_lock"] = _compute_ara_lock(lat)
        p_brk = _score_onnx(models_dir / m_brk["onnx_file"], m_brk, lat)
        p_crsh = _score_onnx(models_dir / m_crsh["onnx_file"], m_crsh, lat)
        lat["p_brk"] = np.round(p_brk, 4)
        lat["p_crash"] = np.round(p_crsh, 4)
        lat["edge_score"] = np.round(lat["p_brk"] - 0.7 * lat["p_crash"], 4)
        ihsg_ok = (
            (lat["ihsg_trend_up"].fillna(0.0) >= 1.0)
            if (args.require_ihsg_up and "ihsg_trend_up" in lat.columns)
            else True
        )
        is_hc = ihsg_ok & (lat["p_brk"] >= args.min_brk) & (lat["p_crash"] < args.max_crash)
        lat["signal"] = np.where(
            is_hc,
            "high_conviction_buy",
            np.where(
                (lat["p_brk"] >= 0.50) & (lat["p_crash"] < args.max_crash),
                "buy_watch",
                np.where(lat["p_crash"] >= 0.60, "crash_risk", "neutral"),
            ),
        )
        cols = [c for c in out_cols if c in lat.columns]
        recs = _clean_records(lat[cols].sort_values("edge_score", ascending=False).to_dict(orient="records"))
        all_signals[tf] = recs
        hc_raw = [r for r in recs if r["signal"] == "high_conviction_buy"]
        hc = filter_actionable_signals(
            hc_raw,
            max_per_day=args.max_per_day,
            min_price=args.min_price,
            min_value_idr=args.min_value_idr,
            block_ara=True,
            require_ihsg_up=args.require_ihsg_up,
            existing_entries=load_ledger(ledger_path),
            timeframe=tf,
        )
        added = record_signals(
            ledger_path,
            hc,
            timeframe=tf,
            horizon_bars=int(m_brk["horizon_bars"]),
            max_per_day=args.max_per_day,
            stop_loss_pct=args.stop_loss,
            take_profit_pct=args.take_profit,
        )
        print(
            f"[{tf.upper()}] rows={len(recs)} hc_raw={len(hc_raw)} "
            f"hc_act={len(hc)} recorded_new={added} settled={settled_n}"
        )

    risk_meta = {
        "horizon_days": args.horizon_days,
        "min_brk": args.min_brk,
        "max_crash": args.max_crash,
        "max_per_day": args.max_per_day,
        "min_price": args.min_price,
        "min_value_idr": args.min_value_idr,
        "stop_loss_pct": args.stop_loss,
        "take_profit_pct": args.take_profit,
        "block_ara": True,
        "require_ihsg_up": bool(args.require_ihsg_up),
    }
    payload = save_ledger(ledger_path, load_ledger(ledger_path), metadata=risk_meta)
    signals_path.parent.mkdir(parents=True, exist_ok=True)
    signals_path.write_text(
        json.dumps(
            {
                "updated_at": datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "metadata": risk_meta,
                "signals": all_signals,
            },
            indent=2,
            allow_nan=False,
        )
        + "\n",
        encoding="utf-8",
    )
    _print_summary(payload["summary"], args.horizon_days)
    print("UPDATED:", ledger_path)
    print("SIGNALS:", signals_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
