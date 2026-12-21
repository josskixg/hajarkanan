"""Parsing, symbol tagging, windowing, and merge helpers for market news."""

from __future__ import annotations

import calendar
import html
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta

import pandas as pd

NEWS_COLUMNS = [
    "source",
    "pub_date",
    "title",
    "link",
    "summary",
    "mentioned_symbols",
]
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_ZERO_WIDTH = {0x200B: None, 0x200C: None, 0x200D: None, 0xFEFF: None}


def clean_text(raw: str | None) -> str:
    """Strip HTML tags/entities/zero-width chars and collapse whitespace."""
    text = html.unescape(_TAG_RE.sub(" ", raw or "")).translate(_ZERO_WIDTH)
    return _WS_RE.sub(" ", text.replace("\xa0", " ")).strip()


def symbol_pattern(symbols: list[str]) -> re.Pattern[str]:
    """Case-sensitive whole-token matcher for uppercase IDX tickers."""
    uniq = sorted(
        {s.strip().upper().removesuffix(".JK") for s in symbols if str(s).strip()},
        key=len,
        reverse=True,
    )
    if not uniq:
        return re.compile(r"(?!x)x")
    body = "|".join(re.escape(s) for s in uniq)
    return re.compile(rf"(?<![A-Za-z0-9])(?:{body})(?![A-Za-z0-9])")


def tag_symbols(
    text: str,
    pattern: re.Pattern[str],
    extra_symbol: str | None = None,
    *,
    force_extra: bool = False,
) -> str:
    """Return sorted comma-separated tickers found in text."""
    tags = {m.group(0) for m in pattern.finditer(text)}
    sym = (extra_symbol or "").strip().upper().removesuffix(".JK")
    if sym and (
        force_extra
        or re.search(
            rf"(?<![A-Za-z0-9]){re.escape(sym)}(?![A-Za-z0-9])",
            text,
            re.IGNORECASE,
        )
    ):
        tags.add(sym)
    return ",".join(sorted(tags))


def parse_rss_items(
    blob: bytes,
    source: str,
    pattern: re.Pattern[str],
    extra_symbol: str | None = None,
    *,
    force_extra: bool = False,
) -> list[dict[str, str]]:
    """Parse RSS 2.0 XML bytes into news row dicts."""
    try:
        root = ET.fromstring(blob)
    except ET.ParseError:
        return []
    items: list[dict[str, str]] = []
    for node in root.findall("./channel/item"):
        title = clean_text(node.findtext("title"))
        link = (node.findtext("link") or "").strip()
        if not title or not link:
            continue
        summary = clean_text(node.findtext("description"))
        pub_date = (node.findtext("pubDate") or "").strip()
        items.append(
            {
                "source": source,
                "pub_date": pub_date,
                "title": title,
                "link": link,
                "summary": summary,
                "mentioned_symbols": tag_symbols(
                    f"{title} {summary}",
                    pattern,
                    extra_symbol,
                    force_extra=force_extra,
                ),
            }
        )
    return items


def _add_months(day: date, months: int) -> date:
    month0 = day.month - 1 + months
    year = day.year + month0 // 12
    month = month0 % 12 + 1
    dom = min(day.day, calendar.monthrange(year, month)[1])
    return date(year, month, dom)


def google_windows(since: date, until: date) -> list[tuple[str, str]]:
    """Split inclusive [since, until] into contiguous 3-month after/before windows."""
    end = until + timedelta(days=1)
    windows: list[tuple[str, str]] = []
    cur = since
    while cur < end:
        nxt = _add_months(cur, 3)
        if nxt > end:
            nxt = end
        windows.append((cur.isoformat(), nxt.isoformat()))
        cur = nxt
    return windows


def _coerce_date(value: str | date | None) -> date:
    if isinstance(value, date):
        return value
    if value is None:
        return datetime.now().date()
    return date.fromisoformat(str(value))


def merge_news_frames(
    existing: pd.DataFrame | None, incoming: pd.DataFrame | list[dict[str, str]] | None
) -> pd.DataFrame:
    """Merge news rows, deduplicating by link and unioning mentioned symbols."""
    if isinstance(incoming, list):
        inc = (
            pd.DataFrame(incoming, columns=NEWS_COLUMNS)
            if incoming
            else pd.DataFrame(columns=NEWS_COLUMNS)
        )
    elif incoming is None:
        inc = pd.DataFrame(columns=NEWS_COLUMNS)
    else:
        inc = incoming.copy()
    parts: list[pd.DataFrame] = []
    for frame in (existing, inc):
        if frame is None or frame.empty:
            continue
        part = frame.copy()
        for col in NEWS_COLUMNS:
            if col not in part.columns:
                part[col] = ""
        part = part[NEWS_COLUMNS].fillna("")
        for col in NEWS_COLUMNS:
            part[col] = part[col].astype(str)
        parts.append(part)
    if not parts:
        return pd.DataFrame(columns=NEWS_COLUMNS)
    combined = pd.concat(parts, ignore_index=True)
    combined = combined[combined["link"].str.strip() != ""].copy()
    if combined.empty:
        return pd.DataFrame(columns=NEWS_COLUMNS)

    def _union(values: pd.Series) -> str:
        syms = sorted(
            {s.strip() for v in values for s in str(v).split(",") if s.strip()}
        )
        return ",".join(syms)

    grouped = combined.groupby("link", as_index=False, sort=False).agg(
        source=("source", "first"),
        pub_date=("pub_date", "first"),
        title=("title", "first"),
        summary=("summary", "first"),
        mentioned_symbols=("mentioned_symbols", _union),
    )
    grouped["_dt"] = pd.to_datetime(
        grouped["pub_date"], format="mixed", utc=True, errors="coerce"
    )
    grouped = (
        grouped.sort_values(
            ["_dt", "pub_date"], ascending=[False, False], na_position="last"
        )
        .drop(columns="_dt")
        .reset_index(drop=True)
    )
    return grouped[NEWS_COLUMNS]


def _date_bounds(df: pd.DataFrame) -> tuple[str | None, str | None]:
    if df.empty:
        return None, None
    parsed = pd.to_datetime(df["pub_date"], format="mixed", utc=True, errors="coerce")
    if not parsed.notna().any():
        return None, None
    return (
        parsed.min().strftime("%Y-%m-%d"),
        parsed.max().strftime("%Y-%m-%d"),
    )
