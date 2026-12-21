"""Tests for KSEI composition listing/zip parsing and cached fetch merge."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from hajarkanan_ml.config import Settings
from hajarkanan_ml.sources import ksei


def _row(code: str, *, kind: str = "EQUITY", total: int = 45) -> str:
    local = [str(i * 10) for i in range(1, 10)]
    foreign = [str(i) for i in range(1, 10)]
    return "|".join(
        [
            "30-NOV-2026",
            code,
            kind,
            "1000",
            "9000",
            *local,
            "450",
            *foreign,
            str(total),
        ]
    )


def _zip_bytes(rows: list[str], header: list[str] | None = None) -> bytes:
    header = header or ksei.COMPOSITION_HEADER
    text = "\r\n".join(["|".join(header), *rows]) + "\r\n"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Balancepos20261130.txt", text)
    return buf.getvalue()


def test_parse_composition_listing_dedupes_and_sorts() -> None:
    html = (
        '<a href="https://www.ksei.co.id/storage/Download/BalanceposEfek20260430.zip">'
        "Apr</a> BalanceposEfek20261130.zip BalanceposEfek20261130.zip"
    )
    assert ksei.parse_composition_listing(html) == ["20260430", "20261130"]


def test_parse_composition_zip_equities_and_bad_rows() -> None:
    blob = _zip_bytes(
        [
            _row("BBCA"),
            _row("TLKM"),
            _row("BOND1", kind="BOND"),
            "not-a-date|BBCA|EQUITY|1|2|" + "|".join(["0"] * 20),
        ]
    )
    df = ksei.parse_composition_zip(blob)
    assert list(df["symbol"]) == ["BBCA", "TLKM"]
    assert list(df.columns) == ksei.COMPOSITION_COLUMNS
    first = df.iloc[0]
    assert first["as_of"] == "2026-11-30"
    assert first["price"] == 9000 and first["shares_listed"] == 1000
    assert first["local_is"] == 10 and first["local_total"] == 450
    assert first["foreign_is"] == 1 and first["foreign_total"] == 45


def test_parse_composition_zip_rejects_wrong_header() -> None:
    with pytest.raises(ValueError, match="header"):
        ksei.parse_composition_zip(_zip_bytes([], header=["wrong", "header"]))


def test_parse_composition_zip_rejects_unsafe_path() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../evil.txt", "x")
    with pytest.raises(ValueError, match="unsafe"):
        ksei.parse_composition_zip(buf.getvalue())


def test_fetch_ksei_composition_cached_filter_merge_and_view(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = Settings(data_dir=tmp_path)
    raw_dir = tmp_path / "rawksei"
    raw_dir.mkdir(parents=True)
    (raw_dir / "BalanceposEfek20261130.zip").write_bytes(
        _zip_bytes([_row("BBCA"), _row("TLKM")])
    )
    monkeypatch.setattr(
        ksei, "discover_composition_months", lambda *a, **k: ["20261130"]
    )
    out = ksei.fetch_ksei_composition(settings, ["BBCA"], raw_dir=raw_dir)
    assert out["archives_listed"] == 1 and out["archives_cached"] == 1
    assert out["archives_downloaded"] == 0 and out["failures"] == []
    assert out["rows_total"] == 1 and out["symbols"] == 1
    assert out["equities_seen"] == 2 and out["filter_symbols"] == 1

    again = ksei.fetch_ksei_composition(settings, ["BBCA"], raw_dir=raw_dir)
    assert again["rows_total"] == 1 and again["rows_fetched"] == 1

    path = tmp_path / "curated" / "ksei_composition_monthly.parquet"
    assert list(pd.read_parquet(path)["symbol"]) == ["BBCA"]
    con = duckdb.connect(str(settings.duckdb_path), read_only=True)
    try:
        count = con.execute("SELECT COUNT(*) FROM ksei_composition_monthly").fetchone()[
            0
        ]
    finally:
        con.close()
    assert count == 1
