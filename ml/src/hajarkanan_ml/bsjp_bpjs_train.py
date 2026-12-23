"""Ensemble trainer, daily Top-K evaluator, and ONNX exporter for BSJP and BPJS."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score, roc_auc_score

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "colab"))
from colab_1h_sim import purged_splits

from hajarkanan_ml.v4_onnx import export_v4_model_onnx, score_v4_onnx

FEE_ONLY = 0.004  # 0.15% buy + 0.25% sell online broker IDX
FEE_SLIP = 0.006  # 0.40% broker + 0.20% slippage


def _fit_pred_3(X_tr: np.ndarray, y_tr: np.ndarray, X_te: np.ndarray) -> np.ndarray:
    from lightgbm import LGBMClassifier
    from xgboost import XGBClassifier

    hgb = HistGradientBoostingClassifier(
        max_iter=160,
        max_depth=5,
        learning_rate=0.04,
        min_samples_leaf=60,
        l2_regularization=3.0,
        random_state=42,
    ).fit(X_tr, y_tr)
    ph = hgb.predict_proba(X_te)[:, 1]

    med = np.nanmedian(X_tr, axis=0)
    med = np.where(np.isfinite(med), med, 0.0).astype(np.float32)
    Xtr_i = np.where(np.isfinite(X_tr), X_tr, med[None, :]).astype(np.float32)
    Xte_i = np.where(np.isfinite(X_te), X_te, med[None, :]).astype(np.float32)

    lgb = LGBMClassifier(
        n_estimators=180,
        num_leaves=31,
        min_child_samples=80,
        learning_rate=0.04,
        subsample=0.8,
        subsample_freq=1,
        colsample_bytree=0.8,
        reg_lambda=3.0,
        n_jobs=1,
        verbose=-1,
        random_state=42,
    ).fit(Xtr_i, y_tr)
    pl = lgb.predict_proba(Xte_i)[:, 1]

    xgb = XGBClassifier(
        n_estimators=180,
        max_depth=5,
        learning_rate=0.04,
        subsample=0.8,
        colsample_bytree=0.8,
        min_child_weight=60,
        reg_lambda=3.0,
        tree_method="hist",
        eval_metric="logloss",
        n_jobs=1,
        random_state=42,
    ).fit(Xtr_i, y_tr)
    px = xgb.predict_proba(Xte_i)[:, 1]
    return ((ph + pl + px) / 3.0).astype(np.float32)


def _eval_daily_slice(df: pd.DataFrame, ret_col: str, top_k: int, *, min_edge: float | None = None, ihsg_up_only: bool = False) -> dict[str, Any]:
    sub = df[df["exec_ok"] & np.isfinite(df[ret_col]) & np.isfinite(df["edge"])].copy()
    if ihsg_up_only and "ihsg_up_prev" in sub.columns:
        sub = sub[sub["ihsg_up_prev"] >= 1.0]
    if min_edge is not None:
        sub = sub[sub["edge"] >= min_edge]
    if sub.empty:
        return {"days": 0, "trades": 0, "wr_04": None, "ev_04": None, "pf_04": None, "wr_06": None, "ev_06": None, "pf_06": None, "cum_04": 0.0, "cum_06": 0.0, "avg_trades_mo": 0.0}

    picks = sub.sort_values(["date", "edge"], ascending=[True, False]).groupby("date", sort=True).head(top_k)
    r = picks[ret_col].to_numpy(dtype=np.float64)
    n04 = r - FEE_ONLY
    n06 = r - FEE_SLIP
    days = int(picks["date"].nunique())
    total_days = max(1, int(df["date"].nunique()))
    # Equal-weight daily basket return when holding top_k positions per day.
    d04 = picks.assign(n=n04).groupby("date")["n"].mean().to_numpy()
    d06 = picks.assign(n=n06).groupby("date")["n"].mean().to_numpy()
    pf04 = float(n04[n04 > 0].sum() / max(1e-9, -n04[n04 <= 0].sum())) if (n04 <= 0).any() else None
    pf06 = float(n06[n06 > 0].sum() / max(1e-9, -n06[n06 <= 0].sum())) if (n06 <= 0).any() else None
    return {
        "days": days,
        "trades": len(picks),
        "avg_trades_mo": round(len(picks) / (total_days / 21.0), 1),
        "wr_gross": round(float(np.mean(r > 0)), 4),
        "ev_gross": round(float(np.mean(r)), 5),
        "wr_04": round(float(np.mean(n04 > 0)), 4),
        "ev_04": round(float(np.mean(n04)), 5),
        "pf_04": round(pf04, 3) if pf04 is not None else None,
        "cum_04": round(float(np.prod(1.0 + np.clip(d04, -0.95, 5.0)) - 1.0), 4),
        "wr_06": round(float(np.mean(n06 > 0)), 4),
        "ev_06": round(float(np.mean(n06)), 5),
        "pf_06": round(pf06, 3) if pf06 is not None else None,
        "cum_06": round(float(np.prod(1.0 + np.clip(d06, -0.95, 5.0)) - 1.0), 4),
    }


def _sim_daily_tpsl(df: pd.DataFrame, bars_1h: pd.DataFrame, mode: str, top_k: int, *, min_edge: float | None, tp: float, sl: float) -> dict[str, Any]:
    """Conservative bar-by-bar TP/SL audit (SL wins ties, TP fills exact limit)."""
    sub = df[df["exec_ok"] & np.isfinite(df["edge"])].copy()
    if min_edge is not None:
        sub = sub[sub["edge"] >= min_edge]
    if sub.empty:
        return {"trades": 0, "wr_04": None, "ev_04": None}
    picks = sub.sort_values(["date", "edge"], ascending=[True, False]).groupby("date", sort=True).head(top_k)
    need_syms = set(picks["symbol"].unique())
    b = bars_1h[bars_1h["symbol"].isin(need_syms)].copy()
    b["hm"] = b["dt_wib"].astype(str).str.slice(11, 16)
    by_sd = {k: g.sort_values("hm") for k, g in b.groupby(["symbol", "date"], sort=False)}
    n04_l, n06_l, tags = [], [], []
    for _, row in picks.iterrows():
        ep = float(row["bsjp_entry_px"] if mode.startswith("bsjp") else row["bpjs_entry_px"])
        if not np.isfinite(ep) or ep <= 0:
            continue
        if mode.startswith("bsjp"):
            nd = str(row["nxt_date"])
            win = by_sd.get((str(row["symbol"]), nd))
            if win is None or win.empty:
                continue
            win = win[win["hm"].isin(["09:00", "10:00"])]
            fallback = float(row["nxt_10o"] if np.isfinite(row["nxt_10o"]) else row["nxt_09o"])
        else:
            win = by_sd.get((str(row["symbol"]), str(row["date"])))
            if win is None or win.empty:
                continue
            win = win[(win["hm"] >= "10:00") & (win["hm"] <= "15:00")]
            fallback = float(row["bpjs_exit_px"])
        if win.empty or not np.isfinite(fallback) or fallback <= 0:
            continue
        tp_px = ep * (1.0 + tp)
        sl_px = ep * (1.0 - sl)
        xp = fallback
        tag = "TIME"
        for _, br in win.iterrows():
            lo_v, hi_v, op_v = float(br["low"]), float(br["high"]), float(br["open"])
            if lo_v <= sl_px:
                xp = min(op_v, sl_px)
                tag = "SL"
                break
            if hi_v >= tp_px:
                xp = tp_px
                tag = "TP"
                break
        g_ret = xp / ep - 1.0
        n04_l.append(g_ret - FEE_ONLY)
        n06_l.append(g_ret - FEE_SLIP)
        tags.append(tag)
    if not n04_l:
        return {"trades": 0, "wr_04": None, "ev_04": None}
    a4, a6 = np.asarray(n04_l), np.asarray(n06_l)
    return {
        "trades": len(a4),
        "wr_04": round(float(np.mean(a4 > 0)), 4),
        "ev_04": round(float(np.mean(a4)), 5),
        "wr_06": round(float(np.mean(a6 > 0)), 4),
        "ev_06": round(float(np.mean(a6)), 5),
        "tp_n": tags.count("TP"),
        "sl_n": tags.count("SL"),
        "tm_n": tags.count("TIME"),
    }


def run_strategy_suite(
    name: str,
    panel: pd.DataFrame,
    feat_cols: list[str],
    bars_1h: pd.DataFrame,
    *,
    ret_col: str,
    up_thr: float,
    dn_thr: float,
    models_dir: Path,
    exclude_fca_train: bool = True,
    export: bool = True,
) -> tuple[dict[str, Any], list[dict[str, Any]], pd.DataFrame, list[dict[str, Any]]]:
    """Run 3-fold purged CV, monthly Oct-Dec breakdown, ONNX export, and live picks."""
    df = panel.sort_values(["date", "symbol"]).reset_index(drop=True)
    ret = df[ret_col].to_numpy(dtype=np.float32)
    dates = df["date"].to_numpy()
    fca_ok = (~df["is_fca_causal"].to_numpy(dtype=bool)) if (exclude_fca_train and "is_fca_causal" in df.columns) else np.ones(len(df), dtype=bool)
    uniq_d = np.sort(np.unique(dates[np.isfinite(ret)]))
    splits = purged_splits(uniq_d, 3, purge=2, embargo=1)

    X_all = df[feat_cols].to_numpy(dtype=np.float32)
    y_up = np.where(np.isfinite(ret), (ret >= up_thr).astype(np.float32), np.nan)
    y_dn = np.where(np.isfinite(ret), (ret <= dn_thr).astype(np.float32), np.nan)

    p_up = np.full(len(df), np.nan, dtype=np.float32)
    p_dn = np.full(len(df), np.nan, dtype=np.float32)
    fold_arr = np.zeros(len(df), dtype=np.int8)
    for k, (tr_d, te_d) in enumerate(splits, 1):
        tr_m = (dates >= tr_d[0]) & (dates <= tr_d[-1]) & np.isfinite(ret) & fca_ok
        te_m = (dates >= te_d[0]) & (dates <= te_d[-1])
        tr_i, te_i = np.flatnonzero(tr_m), np.flatnonzero(te_m)
        p_up[te_i] = _fit_pred_3(X_all[tr_i], y_up[tr_i].astype(np.int8), X_all[te_i])
        p_dn[te_i] = _fit_pred_3(X_all[tr_i], y_dn[tr_i].astype(np.int8), X_all[te_i])
        fold_arr[te_i] = k

    df["p_up"] = p_up
    df["p_dn"] = p_dn
    df["edge"] = p_up - 0.8 * p_dn
    df["fold"] = fold_arr

    ev_m = (fold_arr > 0) & np.isfinite(ret) & np.isfinite(p_up) & fca_ok
    oof = df[ev_m].copy()
    cls = {
        "up_auc": round(float(roc_auc_score(y_up[ev_m], p_up[ev_m])), 4),
        "up_pr": round(float(average_precision_score(y_up[ev_m], p_up[ev_m])), 4),
        "up_base": round(float(np.mean(y_up[ev_m])), 4),
        "dn_auc": round(float(roc_auc_score(y_dn[ev_m], p_dn[ev_m])), 4),
        "dn_pr": round(float(average_precision_score(y_dn[ev_m], p_dn[ev_m])), 4),
        "dn_base": round(float(np.mean(y_dn[ev_m])), 4),
    }

    r_ok = oof.loc[oof["exec_ok"], ret_col].to_numpy(dtype=np.float64)
    rand_base = {
        "n": len(r_ok),
        "ev_gross": round(float(np.mean(r_ok)), 5),
        "wr_04": round(float(np.mean(r_ok - FEE_ONLY > 0)), 4),
        "ev_04": round(float(np.mean(r_ok - FEE_ONLY)), 5),
        "wr_06": round(float(np.mean(r_ok - FEE_SLIP > 0)), 4),
        "ev_06": round(float(np.mean(r_ok - FEE_SLIP)), 5),
    }

    daily_tbl = {
        "top1_all_days": _eval_daily_slice(oof, ret_col, 1),
        "top2_all_days": _eval_daily_slice(oof, ret_col, 2),
        "top3_all_days": _eval_daily_slice(oof, ret_col, 3),
        "top3_edge_010": _eval_daily_slice(oof, ret_col, 3, min_edge=0.10),
        "top3_edge_020": _eval_daily_slice(oof, ret_col, 3, min_edge=0.20),
        "top3_edge_025": _eval_daily_slice(oof, ret_col, 3, min_edge=0.25),
        "top3_ihsg_up": _eval_daily_slice(oof, ret_col, 3, ihsg_up_only=True),
        "top3_tpsl_2_4": _sim_daily_tpsl(oof, bars_1h, name, 3, min_edge=0.10, tp=0.02, sl=0.04) if "c2c" not in name else {},
    }

    monthly: dict[str, Any] = {}
    for mo in ("2026-10", "2026-11", "2026-12"):
        sub_m = oof[oof["date"].str.startswith(mo)]
        if not sub_m.empty:
            monthly[mo] = {
                "top2_all": _eval_daily_slice(sub_m, ret_col, 2),
                "top3_all": _eval_daily_slice(sub_m, ret_col, 3),
                "top3_edge_010": _eval_daily_slice(sub_m, ret_col, 3, min_edge=0.10),
                "top3_edge_020": _eval_daily_slice(sub_m, ret_col, 3, min_edge=0.20),
            }

    manifest_entries: list[dict[str, Any]] = []
    lat_day = str(df["date"].max())
    lat = df[df["date"] == lat_day].copy().reset_index(drop=True)
    if export and not lat.empty:
        fit_i = np.flatnonzero(np.isfinite(ret) & fca_ok)
        X_lat = lat[feat_cols].to_numpy(dtype=np.float32)
        X_s = X_lat[:25]
        lp: dict[str, list[np.ndarray]] = {"up": [], "dn": []}
        for role, y_arr in [
            ("up", np.where(np.isfinite(y_up), y_up, 0).astype(np.int8)),
            ("dn", np.where(np.isfinite(y_dn), y_dn, 0).astype(np.int8)),
        ]:
            for kind in ("hgb", "lgb", "xgb"):
                mid = f"{name}_{role}_{kind}"
                meta = export_v4_model_onnx(
                    model_id=mid,
                    kind=kind,
                    X_train=X_all[fit_i],
                    y_train=y_arr[fit_i],
                    X_sample_raw=X_s,
                    feat_cols=feat_cols,
                    models_dir=models_dir,
                )
                manifest_entries.append({"strategy": name, "role": role, "ret_col": ret_col, "up_thr": up_thr, "dn_thr": dn_thr, **meta})
                lp[role].append(score_v4_onnx(meta, models_dir, X_lat))
        lat["p_up_live"] = np.round(np.mean(lp["up"], axis=0), 4)
        lat["p_dn_live"] = np.round(np.mean(lp["dn"], axis=0), 4)
        lat["edge_live"] = np.round(lat["p_up_live"] - 0.8 * lat["p_dn_live"], 4)
        lat_pick = lat[lat["exec_ok"]].sort_values("edge_live", ascending=False).head(10)
        pcol = "close_15" if name.startswith("bsjp") else "c09"
        vcol = "val_15" if name.startswith("bsjp") else "val09"
        live_picks = [
            {
                "symbol": str(r["symbol"]),
                "date": str(r["date"]),
                "ref_price": round(float(r[pcol]), 2),
                "ref_value_idr": round(float(r[vcol]), 0),
                "p_up": float(r["p_up_live"]),
                "p_dn": float(r["p_dn_live"]),
                "edge": float(r["edge_live"]),
                "ihsg_up_prev": None if pd.isna(r.get("ihsg_up_prev")) else float(r["ihsg_up_prev"]),
            }
            for _, r in lat_pick.iterrows()
        ]
    else:
        live_picks = []

    report = {
        "strategy": name,
        "ret_col": ret_col,
        "up_thr": up_thr,
        "dn_thr": dn_thr,
        "oof_rows": len(oof),
        "oof_date_min": str(oof["date"].min()),
        "oof_date_max": str(oof["date"].max()),
        "features": len(feat_cols),
        "classification": cls,
        "random_baseline": rand_base,
        "daily_eval": daily_tbl,
        "monthly_2026": monthly,
        "live_date": lat_day,
    }
    return report, manifest_entries, oof, live_picks
