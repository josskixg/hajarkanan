"""Tests for official IDX Stock Summary JSON backfill."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from hajarkanan_ml.cli_sources import _idx_source_status
from hajarkanan_ml.config import load_settings
from hajarkanan_ml.sources import idx as idx_module
from hajarkanan_ml.sources import idx_backfill
from hajarkanan_ml.sources.csv_import import parse_idx_summary_df
from hajarkanan_ml.sources.idx import IdxBlockedError, fetch_idx_summary_rows
from hajarkanan_ml.storage import normalize_bars_df


class _FakeResponse:
    def __init__(
        self, status_code: int, payload: Any, headers: dict[str, str] | None = None
    ):
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {"content-type": "application/json; charset=utf-8"}

    def json(self) -> Any:
        return self._payload


class _FakeSession:
    def __init__(self, response: _FakeResponse | Exception):
        self._response = response
        self.closed = False

    def get(self, *args: Any, **kwargs: Any) -> _FakeResponse:
        if isinstance(self._response, Exception):
            raise self._response
        return self._response

    def close(self) -> None:
        self.closed = True


def _raw_rows(day: str, close: float = 9000.0) -> list[dict[str, Any]]:
    return [
        {
            "Date": f"{day}T00:00:00",
            "StockCode": "BBCA",
            "StockName": "Bank Central Asia Tbk.",
            "Previous": close - 50,
            "OpenPrice": close - 25,
            "High": close + 50,
            "Low": close - 50,
            "Close": close,
            "Volume": 1000000,
            "Value": 9000000000,
            "Frequency": 1234,
            "ForeignBuy": 500000,
            "ForeignSell": 300000,
        },
        {
            "Date": f"{day}T00:00:00",
            "StockCode": "BBCA-W",
            "StockName": "Waran BBCA",
            "Close": 100,
            "Volume": 10,
            "Value": 1000,
            "Frequency": 1,
            "ForeignBuy": 0,
            "ForeignSell": 0,
        },
    ]


def test_parse_idx_summary_df_maps_official_fields() -> None:
    df = parse_idx_summary_df(pd.DataFrame(_raw_rows("2025-02-24")))
    assert len(df) == 1
    row = df.iloc[0]
    assert row["symbol"] == "BBCA"
    assert row["date"] == "2025-02-24"
    assert row["value_idr"] == 9000000000
    assert row["value_source"] == "idx_official"
    assert row["frequency"] == 1234
    assert row["foreign_buy"] == 500000
    assert row["foreign_sell"] == 300000
    assert row["foreign_net"] == 200000
    assert bool(row["foreign_available"]) is True


def test_fetch_idx_summary_rows_parses_and_blocks() -> None:
    day = "2025-02-24"
    ok_session = _FakeSession(_FakeResponse(200, {"data": _raw_rows(day)}))
    rows = fetch_idx_summary_rows(day, ok_session)
    assert len(rows) == 2
    assert rows[0]["StockCode"] == "BBCA"

    holiday = fetch_idx_summary_rows(
        day, _FakeSession(_FakeResponse(200, {"data": []}))
    )
    assert holiday == []

    challenge = _FakeResponse(
        403, {}, {"content-type": "text/html", "cf-mitigated": "challenge"}
    )
    with pytest.raises(IdxBlockedError):
        fetch_idx_summary_rows(day, _FakeSession(challenge))


def test_find_missing_idx_dates_filters_range_and_force() -> None:
    bars = normalize_bars_df(
        pd.DataFrame(
            [
                {
                    "symbol": "BBCA",
                    "date": "2025-02-24",
                    "open": 1,
                    "high": 2,
                    "low": 1,
                    "close": 2,
                    "volume": 10,
                },
                {
                    "symbol": "BBCA",
                    "date": "2025-02-25",
                    "open": 1,
                    "high": 2,
                    "low": 1,
                    "close": 2,
                    "volume": 10,
                    "frequency": 5,
                    "foreign_buy": 1,
                    "foreign_sell": 1,
                },
                {
                    "symbol": "BBRI",
                    "date": "2025-02-26",
                    "open": 1,
                    "high": 2,
                    "low": 1,
                    "close": 2,
                    "volume": 10,
                },
            ]
        )
    )
    assert idx_backfill.find_missing_idx_dates(bars, ["BBCA", "BBRI"]) == [
        "2025-02-24",
        "2025-02-26",
    ]
    assert (
        idx_backfill.find_missing_idx_dates(
            bars, ["BBCA"], start="2025-02-25", end="2025-02-26"
        )
        == []
    )
    assert idx_backfill.find_missing_idx_dates(
        bars, ["BBCA"], start="2025-02-24", end="2025-02-24", force=True
    ) == ["2025-02-24"]


def test_find_missing_idx_dates_detects_absent_symbol_rows() -> None:
    bars = normalize_bars_df(
        pd.DataFrame(
            [
                {
                    "symbol": "BBCA",
                    "date": "2025-02-24",
                    "close": 100,
                    "volume": 10,
                    "frequency": 1,
                    "foreign_buy": 1,
                    "foreign_sell": 1,
                },
                {
                    "symbol": "BBCA",
                    "date": "2025-02-25",
                    "close": 101,
                    "volume": 10,
                    "frequency": 1,
                    "foreign_buy": 1,
                    "foreign_sell": 1,
                },
                {
                    "symbol": "BBRI",
                    "date": "2025-02-24",
                    "close": 50,
                    "volume": 10,
                    "frequency": 1,
                    "foreign_buy": 1,
                    "foreign_sell": 1,
                },
                {
                    "symbol": "BBRI",
                    "date": "2025-02-26",
                    "close": 51,
                    "volume": 10,
                    "frequency": 1,
                    "foreign_buy": 1,
                    "foreign_sell": 1,
                },
            ]
        )
    )
    assert idx_backfill.find_missing_idx_dates(bars, ["BBCA", "BBRI"]) == ["2025-02-25"]


def test_normalize_bars_drops_weekend_rows() -> None:
    df = normalize_bars_df(
        pd.DataFrame(
            [
                {"symbol": "AALI", "date": "2024-01-07", "close": 5400, "volume": 100},
                {"symbol": "BBCA", "date": "2021-05-22", "close": 33000, "volume": 100},
                {"symbol": "BBCA", "date": "2021-05-24", "close": 31625, "volume": 100},
            ]
        )
    )
    assert list(df["symbol"]) == ["BBCA"]
    assert list(df["date"]) == ["2021-05-24"]


def test_backfill_idx_summary_writes_merged_raw_parquet(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_dir = tmp_path / "data"
    curated = data_dir / "curated"
    curated.mkdir(parents=True)
    bars = normalize_bars_df(
        pd.DataFrame(
            [
                {
                    "symbol": "BBCA",
                    "date": "2025-02-24",
                    "open": 8900,
                    "high": 9000,
                    "low": 8800,
                    "close": 8950,
                    "volume": 1000,
                },
                {
                    "symbol": "BBCA",
                    "date": "2025-02-25",
                    "open": 8950,
                    "high": 9050,
                    "low": 8900,
                    "close": 9000,
                    "volume": 1100,
                },
            ]
        )
    )
    bars.to_parquet(curated / "bars_daily.parquet", index=False)
    settings = load_settings(data_dir)
    requested: list[str] = []

    class _DummySession:
        def close(self) -> None:
            pass

    def fake_fetch(
        day: str, session: Any, *, timeout: float = 30.0
    ) -> list[dict[str, Any]]:
        requested.append(day)
        return _raw_rows(day)

    monkeypatch.setattr(
        idx_backfill, "new_idx_session", lambda **kwargs: _DummySession()
    )
    monkeypatch.setattr(idx_backfill, "fetch_idx_summary_rows", fake_fetch)
    summary = idx_backfill.backfill_idx_summary(
        settings,
        ["BBCA", "BBRI"],
        use_proxy=False,
        workers=1,
        delay=0,
    )
    assert requested == ["2025-02-24", "2025-02-25"]
    assert summary["dates_fetched"] == 2
    assert summary["dates_failed"] == 0
    assert summary["rows_fetched"] == 2
    raw = pd.read_parquet(
        data_dir / "raw" / "eod" / "idx_imports" / "idx_summary_merged.parquet"
    )
    assert sorted(raw["symbol"].unique().tolist()) == ["BBCA"]
    assert raw["foreign_buy"].notna().all()
    assert raw["frequency"].notna().all()


def test_backfill_reports_failed_dates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_dir = tmp_path / "data"
    curated = data_dir / "curated"
    curated.mkdir(parents=True)
    normalize_bars_df(
        pd.DataFrame(
            [
                {
                    "symbol": "BBCA",
                    "date": "2025-02-24",
                    "open": 1,
                    "high": 2,
                    "low": 1,
                    "close": 2,
                    "volume": 10,
                }
            ]
        )
    ).to_parquet(curated / "bars_daily.parquet", index=False)
    settings = load_settings(data_dir)

    class _DummySession:
        def close(self) -> None:
            pass

    def fail_fetch(
        day: str, session: Any, *, timeout: float = 30.0
    ) -> list[dict[str, Any]]:
        raise IdxBlockedError("blocked")

    monkeypatch.setattr(
        idx_backfill, "new_idx_session", lambda **kwargs: _DummySession()
    )
    monkeypatch.setattr(idx_backfill, "fetch_idx_summary_rows", fail_fetch)
    monkeypatch.setattr(idx_backfill.time, "sleep", lambda _s: None)
    summary = idx_backfill.backfill_idx_summary(
        settings, ["BBCA"], use_proxy=False, workers=1, delay=0
    )
    assert summary["dates_failed"] == 1
    assert summary["dates_fetched"] == 0
    assert summary["failed_sample"][0]["date"] == "2025-02-24"


def test_probe_idx_uses_curl_cffi_session_and_reports_ok(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    closed: list[bool] = []

    class _Resp:
        status_code = 200

        def json(self) -> dict[str, Any]:
            return {"data": [{"Code": "BBCA"}]}

    class _Session:
        def get(self, *args: Any, **kwargs: Any) -> _Resp:
            return _Resp()

        def close(self) -> None:
            closed.append(True)

    monkeypatch.setattr(idx_module, "new_idx_session", lambda **kw: _Session())
    result = idx_module.probe_idx()
    assert result["status"] == "ok"
    assert "curl_cffi" in result["detail"]
    assert closed == [True]


def test_idx_source_status_maps_backfill_summary() -> None:
    ok = _idx_source_status(
        {
            "dates_requested": 5,
            "dates_fetched": 5,
            "dates_failed": 0,
            "proxy_hits": 3,
            "direct_hits": 2,
        }
    )
    assert ok["name"] == "idx_stock_summary"
    assert ok["status"] == "ok"
    assert "5/5 dates" in ok["detail"]
    assert "proxy_hits=3" in ok["detail"]
    noop = _idx_source_status(
        {"dates_requested": 0, "dates_fetched": 0, "dates_failed": 0}
    )
    assert noop["status"] == "ok"
    assert "no missing" in noop["detail"]
    bad = _idx_source_status(
        {"dates_requested": 2, "dates_fetched": 1, "dates_failed": 1}
    )
    assert bad["status"] == "error"
