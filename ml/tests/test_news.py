"""Tests for RSS/Google News parsing, symbol tagging, and dedup merge."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import duckdb
import pandas as pd

from hajarkanan_ml.config import Settings
from hajarkanan_ml.sources import news


def _rss(
    title: str, link: str, desc: str = "", pub: str = "Mon, 21 Dec 2026 09:00:00 GMT"
) -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>'
        f"<item><title>{title}</title><link>{link}</link>"
        f"<description>{desc}</description><pubDate>{pub}</pubDate></item>"
        "</channel></rss>"
    ).encode("utf-8")


def test_clean_text_and_tag_symbols() -> None:
    assert (
        news.clean_text("<b>Harga</b> minyak&nbsp;naik&#8203;.") == "Harga minyak naik."
    )
    pattern = news.symbol_pattern(["BBCA", "BBRI", "BUMI"])
    text = "BBCA dan BBRI naik, bumi membaik; auto bukan emiten"
    assert news.tag_symbols(text, pattern) == "BBCA,BBRI"
    assert (
        news.tag_symbols("Saham bbca menguat", pattern, extra_symbol="BBCA") == "BBCA"
    )
    assert news.tag_symbols("Tanpa ticker", pattern) == ""


def test_parse_rss_items_tags_and_skips_missing_fields() -> None:
    blob = (
        b'<rss version="2.0"><channel>'
        b"<item><title>ERAA Gandeng CDH</title><link>https://x/1</link>"
        b"<description><![CDATA[<b>Erajaya</b> (ERAA) tumbuh]]></description>"
        b"<pubDate>Sun, 20 Dec 2026 20:01:19 +0700</pubDate></item>"
        b"<item><title>Tanpa link</title></item>"
        b"</channel></rss>"
    )
    items = news.parse_rss_items(blob, "kontan", news.symbol_pattern(["ERAA"]))
    assert len(items) == 1
    row = items[0]
    assert row["source"] == "kontan" and row["link"] == "https://x/1"
    assert row["summary"] == "Erajaya (ERAA) tumbuh"
    assert row["mentioned_symbols"] == "ERAA"


def test_google_windows_split_into_quarters() -> None:
    windows = news.google_windows(date(2025, 1, 1), date(2025, 12, 31))
    assert windows == [
        ("2025-01-01", "2025-04-01"),
        ("2025-04-01", "2025-07-01"),
        ("2025-07-01", "2025-10-01"),
        ("2025-10-01", "2026-01-01"),
    ]
    assert news.google_windows(date(2025, 3, 1), date(2025, 3, 1)) == [
        ("2025-03-01", "2025-03-02")
    ]


def test_merge_news_dedup_unions_symbols_and_sorts() -> None:
    existing = pd.DataFrame(
        [
            {
                "source": "kontan",
                "pub_date": "Sun, 20 Dec 2026 20:01:19 +0700",
                "title": "ERAA Gandeng CDH",
                "link": "https://x/1",
                "summary": "summary",
                "mentioned_symbols": "ERAA",
            }
        ]
    )
    incoming = [
        {
            "source": "google_news",
            "pub_date": "Mon, 21 Dec 2026 09:00:00 GMT",
            "title": "ERAA dan BBRI",
            "link": "https://x/1",
            "summary": "",
            "mentioned_symbols": "BBRI,ERAA",
        },
        {
            "source": "google_news",
            "pub_date": "Sat, 19 Dec 2026 09:00:00 GMT",
            "title": "TLKM",
            "link": "https://x/2",
            "summary": "",
            "mentioned_symbols": "TLKM",
        },
    ]
    merged = news.merge_news_frames(existing, incoming)
    assert list(merged["link"]) == ["https://x/1", "https://x/2"]
    assert list(merged["mentioned_symbols"]) == ["BBRI,ERAA", "TLKM"]
    assert list(merged["source"]) == ["kontan", "google_news"]


def test_fetch_market_news_incremental_and_view(tmp_path: Path, monkeypatch) -> None:
    settings = Settings(data_dir=tmp_path)

    def fake_live(pattern, **kwargs):
        items = news.parse_rss_items(
            _rss("BBCA dan BBRI menguat", "https://live/1", "<b>IHSG</b> hijau"),
            "kontan",
            pattern,
        )
        return items, []

    def fake_google(symbol, since, until, pattern, **kwargs):
        blob = _rss(f"{symbol} catat laba", f"https://g/{symbol}", "Kinerja bank")
        items = news.parse_rss_items(
            blob, "google_news", pattern, extra_symbol=symbol, force_extra=True
        )
        return items, []

    monkeypatch.setattr(news, "fetch_live_rss", fake_live)
    monkeypatch.setattr(news, "fetch_google_symbol", fake_google)

    out = news.fetch_market_news(
        settings,
        ["BBCA", "BBRI"],
        since=date(2026, 1, 1),
        until=date(2026, 3, 31),
        workers=2,
    )
    assert out["live_items"] == 1 and out["google_items"] == 2
    assert out["rows_total"] == 3 and out["new_links"] == 3
    assert out["live_failures"] == [] and out["google_failures"] == 0
    assert out["mentioned_symbols"] == 2
    assert out["sources"] == {"kontan": 1, "google_news": 2}

    again = news.fetch_market_news(
        settings,
        ["BBCA", "BBRI"],
        since=date(2026, 1, 1),
        until=date(2026, 3, 31),
        workers=2,
    )
    assert again["rows_total"] == 3 and again["new_links"] == 0

    path = tmp_path / "curated" / "market_news_rss.parquet"
    assert len(pd.read_parquet(path)) == 3
    con = duckdb.connect(str(settings.duckdb_path), read_only=True)
    try:
        count = con.execute("SELECT COUNT(*) FROM market_news_rss").fetchone()[0]
    finally:
        con.close()
    assert count == 3
