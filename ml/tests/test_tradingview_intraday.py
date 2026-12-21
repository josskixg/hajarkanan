"""Offline unit tests for TradingView intraday parsing and websocket frame handling."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from hajarkanan_ml.sources import tradingview_intraday as tv


WIB = timezone(timedelta(hours=7))


def _ts(y: int, m: int, d: int, hh: int, mm: int = 0) -> int:
    return int(datetime(y, m, d, hh, mm, tzinfo=WIB).timestamp())


def _frame(method: str, params: list) -> str:
    payload = json.dumps({"m": method, "p": params}, separators=(",", ":"))
    return f"~m~{len(payload)}~m~{payload}"


class _FakeWS:
    def __init__(self, frames: list[str]) -> None:
        self.frames = list(frames)
        self.sent: list[str] = []
        self.closed = False

    def send(self, data: str) -> None:
        self.sent.append(data)

    def recv(self) -> str:
        if not self.frames:
            raise TimeoutError("no more frames")
        return self.frames.pop(0)

    def close(self) -> None:
        self.closed = True


def test_parse_tv_intraday_normalizes_and_validates() -> None:
    ts1 = _ts(2026, 12, 18, 9)
    ts2 = _ts(2026, 12, 18, 10)
    bars = {
        ts2: [ts2, 102, 106, 101, 105, 2000],
        ts1: [ts1, 100, 103, 99, 102, 1000],
        ts1 + 7200: [ts1 + 7200, None, 1, 1, 1, 10],
        ts1 + 10800: [ts1 + 10800, 10, 10, 10, 0, -5],
    }
    df = tv.parse_tv_intraday("bbca.jk", bars, "1h")
    assert len(df) == 2
    assert list(df["symbol"]) == ["BBCA", "BBCA"]
    assert list(df["dt_wib"]) == [
        "2026-12-18 09:00:00",
        "2026-12-18 10:00:00",
    ]
    assert list(df["source"]) == ["tradingview_1h", "tradingview_1h"]
    assert df.iloc[0]["value_idr"] == 102 * 1000


def test_fetch_tv_intraday_symbol_handles_heartbeat_and_bars(monkeypatch) -> None:
    ts = _ts(2026, 12, 18, 9)
    heartbeat = "~m~4~m~~h~1"
    update = _frame(
        "timescale_update",
        ["cs_x", {"s1": {"s": [{"i": 0, "v": [ts, 100, 105, 99, 104, 500]}]}}],
    )
    completed = _frame("series_completed", ["cs_x", "s1"])
    fake = _FakeWS([heartbeat + update + completed])
    monkeypatch.setattr(tv.websocket, "create_connection", lambda *a, **k: fake)

    code, df, err = tv.fetch_tv_intraday_symbol("BBCA", "1h", timeout=5)

    assert code == "BBCA" and err is None
    assert len(df) == 1
    assert df.iloc[0]["close"] == 104
    assert df.iloc[0]["volume"] == 500
    assert any("~h~1" in msg for msg in fake.sent)
    assert any("IDX:BBCA" in msg for msg in fake.sent)
    create = next(
        json.loads(p)
        for msg in fake.sent
        for p in tv._iter_payloads(msg)
        if not p.startswith("~h~") and '"create_series"' in p
    )
    assert create["p"][5] == tv.TV_MAX_BARS and tv.TV_MAX_BARS > 5000
    assert fake.closed


def test_fetch_tv_intraday_symbol_returns_error(monkeypatch) -> None:
    error = _frame("symbol_error", ["cs_x", "sds_sym_1", "unknown"])
    fake = _FakeWS([error])
    monkeypatch.setattr(tv.websocket, "create_connection", lambda *a, **k: fake)

    code, df, err = tv.fetch_tv_intraday_symbol("NOPE", "5m", timeout=5)

    assert code == "NOPE"
    assert df.empty
    assert err is not None and "symbol_error" in err
    assert fake.closed


def test_fetch_tv_intraday_bars_aggregates_and_records_failures(monkeypatch) -> None:
    ts = _ts(2026, 12, 18, 9)

    def fake_fetch(code: str, tf_label: str, **kwargs):
        if code == "BAD":
            return code, tv.parse_tv_intraday(code, {}, tf_label), "timeout"
        bars = {ts: [ts, 100, 110, 90, 105, 1000]}
        return code, tv.parse_tv_intraday(code, bars, tf_label), None

    monkeypatch.setattr(tv, "fetch_tv_intraday_symbol", fake_fetch)
    monkeypatch.setattr(tv.time, "sleep", lambda _s: None)

    df, failed = tv.fetch_tv_intraday_bars(["BBCA", "BAD", "bbca.jk"], "1h", workers=2)

    assert list(df["symbol"]) == ["BBCA"]
    assert failed == {"BAD": "timeout"}
    assert list(df.columns) == tv.TV_INTRADAY_COLS
