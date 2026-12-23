"""Append-only forward shadow-trading ledger with profit-locked risk controls."""

from __future__ import annotations

import json
import math
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

ROUND_TRIP_COST = 0.006  # 0.15% buy + 0.25% sell + 0.10% slippage x2
Z_95 = 1.959963984540054
CANONICAL_TFS = ("1d", "4h", "1h", "30m", "15m")


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _finite_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        out = float(val)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _read_payload(ledger_path: Path) -> dict[str, Any]:
    if not ledger_path.exists():
        return {}
    raw = ledger_path.read_text(encoding="utf-8").strip()
    if not raw:
        return {}
    data = json.loads(raw)
    return data if isinstance(data, dict) else {}


def load_ledger(ledger_path: Path) -> list[dict[str, Any]]:
    entries = _read_payload(ledger_path).get("entries", [])
    return list(entries) if isinstance(entries, list) else []


def save_ledger(
    ledger_path: Path,
    entries: list[dict[str, Any]],
    *,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "updated_at": _utc_now(),
        "round_trip_cost": ROUND_TRIP_COST,
        "summary": summarize_ledger(entries),
        "entries": entries,
    }
    if metadata is not None:
        payload["metadata"] = metadata
    elif isinstance((prev := _read_payload(ledger_path).get("metadata")), dict):
        payload["metadata"] = prev
    tmp = ledger_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    tmp.replace(ledger_path)
    return payload


def _signal_rank_key(sig: dict[str, Any]) -> tuple[float, float, float, str]:
    p_brk = _finite_float(sig.get("p_brk")) or 0.0
    p_crash = _finite_float(sig.get("p_crash")) or 0.0
    edge = _finite_float(sig.get("edge_score"))
    if edge is None:
        edge = p_brk - 0.7 * p_crash
    val = _finite_float(sig.get("value_idr")) or 0.0
    return (-edge, -p_brk, -val, str(sig.get("symbol", "")))


def _validate_pct(name: str, val: float | None) -> float | None:
    if val is None:
        return None
    fval = _finite_float(val)
    if fval is None or fval <= 0.0:
        raise ValueError(f"{name} must be a positive finite float, got {val!r}")
    if name == "stop_loss_pct" and fval >= 1.0:
        raise ValueError(f"{name} must be < 1.0, got {val!r}")
    return fval


def filter_actionable_signals(
    signals: list[dict[str, Any]],
    *,
    max_per_day: int = 3,
    min_price: float = 100.0,
    min_value_idr: float = 5e8,
    block_ara: bool = True,
    require_ihsg_up: bool = False,
    existing_entries: list[dict[str, Any]] | None = None,
    timeframe: str | None = None,
) -> list[dict[str, Any]]:
    """Apply price, liquidity, ARA, IHSG regime, and daily-cap filters to signals."""
    if max_per_day <= 0:
        return []
    day_counts: dict[str, int] = defaultdict(int)
    seen_keys: set[tuple[str, str]] = set()
    for e in existing_entries or ():
        if timeframe is not None and e.get("timeframe") != timeframe:
            continue
        ts = str(e.get("signal_ts", ""))
        seen_keys.add((str(e.get("symbol", "")), ts))
        day_counts[ts[:10]] += 1

    candidates: list[dict[str, Any]] = []
    for sig in signals:
        px = _finite_float(sig.get("close"))
        val = _finite_float(sig.get("value_idr"))
        if px is None or px < min_price:
            continue
        if min_value_idr > 0 and (val is None or val < min_value_idr):
            continue
        if block_ara and bool(sig.get("ara_lock", False)):
            continue
        if require_ihsg_up and ((_finite_float(sig.get("ihsg_trend_up")) or 0.0) < 1.0):
            continue
        candidates.append(sig)

    candidates.sort(key=_signal_rank_key)
    selected: list[dict[str, Any]] = []
    for sig in candidates:
        sym = str(sig.get("symbol", ""))
        ts = str(sig.get("dt_wib") or sig.get("date") or "")
        key = (sym, ts)
        if key in seen_keys or day_counts[ts[:10]] >= max_per_day:
            continue
        selected.append(sig)
        seen_keys.add(key)
        day_counts[ts[:10]] += 1
    return selected


def record_signals(
    ledger_path: Path,
    signals: list[dict[str, Any]],
    *,
    timeframe: str,
    horizon_bars: int,
    max_per_day: int | None = None,
    stop_loss_pct: float | None = None,
    take_profit_pct: float | None = None,
) -> int:
    """Append newly generated actionable buy signals without modifying prior records."""
    sl_pct = _validate_pct("stop_loss_pct", stop_loss_pct)
    tp_pct = _validate_pct("take_profit_pct", take_profit_pct)
    if max_per_day is not None and max_per_day < 0:
        raise ValueError(f"max_per_day must be >= 0, got {max_per_day!r}")

    entries = load_ledger(ledger_path)
    seen = {(e["timeframe"], e["symbol"], e["signal_ts"]) for e in entries}
    day_counts: dict[str, int] = defaultdict(int)
    for e in entries:
        if e.get("timeframe") == timeframe:
            day_counts[str(e.get("signal_ts", ""))[:10]] += 1

    added = 0
    for sig in signals:
        sym, ts = str(sig["symbol"]), str(sig["dt_wib"])
        key = (timeframe, sym, ts)
        day = ts[:10]
        if key in seen or (max_per_day is not None and day_counts[day] >= max_per_day):
            continue
        entries.append(
            {
                "id": f"{timeframe}_{sym}_{ts.replace(' ', 'T').replace(':', '')}",
                "timeframe": timeframe, "symbol": sym, "signal_ts": ts,
                "signal_price": float(sig["close"]), "horizon_bars": int(horizon_bars),
                "p_brk": float(sig.get("p_brk", 0.0)), "p_crash": float(sig.get("p_crash", 0.0)),
                "edge_score": _finite_float(sig.get("edge_score")),
                "value_idr": _finite_float(sig.get("value_idr")),
                "ara_lock": bool(sig.get("ara_lock", False)),
                "ihsg_trend_up": sig.get("ihsg_trend_up"),
                "signal_label": str(sig.get("signal", "buy")),
                "stop_loss_pct": sl_pct, "take_profit_pct": tp_pct,
                "status": "open", "recorded_at": _utc_now(),
                "entry_ts": None, "entry_price": None,
                "exit_ts": None, "exit_price": None, "exit_reason": None,
                "gross_ret": None, "net_ret": None,
            }
        )
        seen.add(key)
        day_counts[day] += 1
        added += 1
    save_ledger(ledger_path, entries)
    return added


def _resolve_exit(
    after: pd.DataFrame, *, ts_col: str, ep: float, horizon_bars: int, sl_pct: float | None, tp_pct: float | None
) -> tuple[str, float, str] | None:
    if sl_pct is not None or tp_pct is not None:
        sl_px = ep * (1.0 - sl_pct) if sl_pct is not None else None
        tp_px = ep * (1.0 + tp_pct) if tp_pct is not None else None
        has_high, has_low = "high" in after.columns, "low" in after.columns
        for i in range(min(horizon_bars, len(after))):
            row = after.iloc[i]
            b_open = _finite_float(row["open"])
            if b_open is None or b_open <= 0:
                continue
            hi = _finite_float(row["high"]) if has_high else None
            lo = _finite_float(row["low"]) if has_low else None
            b_high = b_open if hi is None else hi
            b_low = b_open if lo is None else lo
            # Conservative: SL wins same-bar ties and gaps down at min(open, sl_px).
            if sl_px is not None and (b_open <= sl_px or b_low <= sl_px):
                return str(row[ts_col]), min(b_open, sl_px), "SL"
            # TP fills strictly at exact tp_px with no positive gap bonus.
            if tp_px is not None and (b_open >= tp_px or b_high >= tp_px):
                return str(row[ts_col]), tp_px, "TP"
    if len(after) > horizon_bars:
        x_row = after.iloc[horizon_bars]
        xp = _finite_float(x_row["open"])
        if xp is not None and xp > 0:
            return str(x_row[ts_col]), xp, "TIME"
    return None


def settle_open_trades(ledger_path: Path, bars_df: pd.DataFrame, *, timeframe: str) -> int:
    """Mark open paper trades using causal next-bar open and optional SL/TP checks."""
    entries = load_ledger(ledger_path)
    if not entries or bars_df.empty:
        return 0
    ts_col = "dt_wib" if "dt_wib" in bars_df.columns else "date"
    by_sym = {
        str(sym): grp.sort_values(ts_col).reset_index(drop=True)
        for sym, grp in bars_df.groupby("symbol", sort=False)
    }
    settled = 0
    for entry in entries:
        if entry["status"] != "open" or entry["timeframe"] != timeframe:
            continue
        sym_df = by_sym.get(entry["symbol"])
        if sym_df is None or sym_df.empty:
            continue
        after = sym_df[sym_df[ts_col].astype(str) > entry["signal_ts"]].reset_index(drop=True)
        if after.empty:
            continue
        ep = _finite_float(after.iloc[0]["open"])
        if ep is None or ep <= 0:
            continue
        entry["entry_ts"] = str(after.iloc[0][ts_col])
        entry["entry_price"] = round(ep, 4)
        resolved = _resolve_exit(
            after, ts_col=ts_col, ep=ep,
            horizon_bars=max(1, int(entry["horizon_bars"])),
            sl_pct=_finite_float(entry.get("stop_loss_pct")),
            tp_pct=_finite_float(entry.get("take_profit_pct")),
        )
        if resolved is None:
            continue
        exit_ts, xp, reason = resolved
        gross = xp / ep - 1.0
        entry.update({
            "exit_ts": exit_ts, "exit_price": round(xp, 4), "exit_reason": reason,
            "gross_ret": round(gross, 6), "net_ret": round(gross - ROUND_TRIP_COST, 6),
            "status": "closed",
        })
        settled += 1
    save_ledger(ledger_path, entries)
    return settled


def _wilson_lower(wins: int, n: int, z: float = Z_95) -> float | None:
    if n <= 0:
        return None
    p, z2 = wins / n, z * z
    denom = 1.0 + z2 / n
    margin = z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n)
    return round(max(0.0, min(1.0, (p + z2 / (2.0 * n) - margin) / denom)), 4)


def _eval_readiness(
    closed_n: int, unique_days: int, pf: float | None, pf_inf: bool,
    avg_net: float | None, ci_lo: float | None, *,
    min_closed: int, min_days: int, min_pf: float, min_ev: float, min_ci_lo: float,
) -> tuple[bool, list[str]]:
    checks = (
        (closed_n >= min_closed, f"closed_trades {closed_n} < {min_closed}"),
        (unique_days >= min_days, f"unique_days {unique_days} < {min_days}"),
        (pf_inf or (pf is not None and pf >= min_pf), f"profit_factor {pf} < {min_pf}"),
        (avg_net is not None and avg_net >= min_ev, f"avg_net_ret {avg_net} < {min_ev}"),
        (ci_lo is not None and ci_lo >= min_ci_lo, f"wilson_ci_95_low {ci_lo} < {min_ci_lo}"),
    )
    reasons = [msg for ok, msg in checks if not ok]
    return not reasons, reasons


def summarize_ledger(
    entries: list[dict[str, Any]], *,
    min_closed: int = 30, min_days: int = 10, min_pf: float = 2.0,
    min_ev: float = 0.02, min_ci_lo: float = 0.55, include_per_timeframe: bool = True,
) -> dict[str, Any]:
    closed = [e for e in entries if e.get("status") == "closed" and _finite_float(e.get("net_ret")) is not None]
    closed.sort(key=lambda e: (str(e.get("exit_ts") or ""), str(e.get("signal_ts") or ""), str(e.get("id") or "")))
    open_n = sum(1 for e in entries if e.get("status") == "open")

    wr = day_wr = ci_lo = avg_net = pf = worst_day = None
    cum, pf_inf, unique_days, exit_reasons = 0.0, False, 0, {}
    if closed:
        rets = [float(e["net_ret"]) for e in closed]
        wins = sum(1 for r in rets if r > 0.0)
        by_day: dict[str, list[float]] = defaultdict(list)
        reason_cnt: dict[str, int] = defaultdict(int)
        for e, r in zip(closed, rets, strict=True):
            by_day[str(e.get("signal_ts") or e.get("entry_ts") or e.get("exit_ts") or "")[:10]].append(r)
            reason_cnt[str(e.get("exit_reason") or "TIME")] += 1
        gross_win = sum(r for r in rets if r > 0.0)
        gross_loss = abs(sum(r for r in rets if r < 0.0))
        pf_inf = gross_loss == 0.0 and gross_win > 0.0
        pf = None if pf_inf else (0.0 if gross_loss == 0.0 else round(gross_win / gross_loss, 4))
        comp = 1.0
        for r in rets:
            comp *= max(0.0, 1.0 + r)
        unique_days = len(by_day)
        wr = round(wins / len(rets), 4)
        day_wr = round(sum(sum(1 for r in dr if r > 0.0) / len(dr) for dr in by_day.values()) / unique_days, 4)
        ci_lo = _wilson_lower(wins, len(rets))
        avg_net = round(sum(rets) / len(rets), 6)
        cum = round(comp - 1.0, 6)
        worst_day = round(min(sum(dr) for dr in by_day.values()), 6)
        exit_reasons = dict(sorted(reason_cnt.items()))

    gates = {"min_closed": min_closed, "min_days": min_days, "min_pf": min_pf, "min_ev": min_ev, "min_ci_lo": min_ci_lo}
    ready, reasons = _eval_readiness(len(closed), unique_days, pf, pf_inf, avg_net, ci_lo, **gates)
    out: dict[str, Any] = {
        "total_signals": len(entries), "open_trades": open_n,
        "closed_trades": len(closed), "unique_days": unique_days,
        "win_rate_net": wr, "day_equal_win_rate": day_wr,
        "wilson_ci_95_low": ci_lo, "avg_net_ret": avg_net,
        "cumulative_net_ret": cum, "profit_factor": pf,
        "profit_factor_infinite": pf_inf, "worst_day_ret": worst_day,
        "exit_reasons": exit_reasons, "ready_for_live": ready,
        "readiness_reasons": reasons,
    }
    if include_per_timeframe:
        by_tf: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for e in entries:
            by_tf[str(e.get("timeframe", "unknown"))].append(e)
        ordered = [tf for tf in CANONICAL_TFS if tf in by_tf] + sorted(tf for tf in by_tf if tf not in CANONICAL_TFS)
        out["per_timeframe"] = {
            tf: summarize_ledger(by_tf[tf], **gates, include_per_timeframe=False)
            for tf in ordered
        }
    return out
