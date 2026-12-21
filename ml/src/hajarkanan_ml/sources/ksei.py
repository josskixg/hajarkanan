"""KSEI 'Kepemilikan Efek' monthly composition archive fetcher and parser."""

from __future__ import annotations

import io
import logging
import re
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd
import requests

from hajarkanan_ml.config import Settings

logger = logging.getLogger(__name__)

LISTING_URL = "https://www.ksei.co.id/id/publikasi/data-dan-statistik/kepemilikan-efek"
ARCHIVE_URL = "https://www.ksei.co.id/storage/Download/BalanceposEfek{date}.zip"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)
MAX_PAGES = 5
MAX_ZIP_BYTES = 32 * 1024 * 1024
MAX_TEXT_BYTES = 64 * 1024 * 1024

BUCKETS = ("IS", "CP", "PF", "IB", "ID", "MF", "SC", "FD", "OT")
COMPOSITION_HEADER = [
    "Date",
    "Code",
    "Type",
    "Sec. Num",
    "Price",
    *[f"Local {b}" for b in BUCKETS],
    "Total",
    *[f"Foreign {b}" for b in BUCKETS],
    "Total",
]
COMPOSITION_COLUMNS = [
    "as_of",
    "symbol",
    "price",
    "shares_listed",
    *[f"local_{b.lower()}" for b in BUCKETS],
    "local_total",
    *[f"foreign_{b.lower()}" for b in BUCKETS],
    "foreign_total",
]


def _session() -> requests.Session:
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    return session


def parse_composition_listing(html: str) -> list[str]:
    """Return sorted YYYYMMDD archive dates linked from one KSEI listing page."""
    return sorted(set(re.findall(r"BalanceposEfek(\d{8})\.zip", html)))


def discover_composition_months(
    session: requests.Session | None = None,
    *,
    max_pages: int = MAX_PAGES,
    timeout: float = 45.0,
) -> list[str]:
    """Walk KSEI listing pages (newest first, 8 months each) until empty."""
    own = session is None
    sess = session or _session()
    months: set[str] = set()
    try:
        for page in range(1, max(1, max_pages) + 1):
            try:
                resp = sess.get(LISTING_URL, params={"page": page}, timeout=timeout)
            except requests.RequestException:
                if page == 1:
                    raise
                logger.warning("KSEI listing page %d failed; stopping walk", page)
                break
            if resp.status_code != 200:
                if page == 1:
                    resp.raise_for_status()
                logger.warning(
                    "KSEI listing page %d returned HTTP %d; stopping walk",
                    page,
                    resp.status_code,
                )
                break
            found = parse_composition_listing(resp.text)
            if not found:
                break
            months.update(found)
    finally:
        if own:
            sess.close()
    return sorted(months)


def _parse_date(raw: str) -> str | None:
    try:
        cleaned = raw.strip().title()
        return datetime.strptime(cleaned, "%d-%b-%Y").strftime("%Y-%m-%d")
    except ValueError:
        return None


def _parse_int(raw: str) -> int | None:
    text = raw.strip().replace(",", "")
    if not text or not text.isdigit():
        return None
    return int(text)


def parse_composition_zip(blob: bytes) -> pd.DataFrame:
    """Parse one BalanceposEfek<YYYYMMDD>.zip into EQUITY composition rows."""
    if len(blob) > MAX_ZIP_BYTES:
        raise ValueError(f"composition archive exceeds {MAX_ZIP_BYTES} bytes")
    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        infos = zf.infolist()
        if len(infos) > 16:
            raise ValueError("composition archive has more than 16 entries")
        txt = None
        for info in infos:
            parts = Path(info.filename).parts
            if (
                ".." in parts
                or Path(info.filename).is_absolute()
                or ":" in info.filename
            ):
                raise ValueError("composition archive contains an unsafe path")
            if info.filename.lower().endswith(".txt"):
                txt = info
                break
        if txt is None:
            raise ValueError("composition archive has no .txt member")
        if txt.file_size > MAX_TEXT_BYTES:
            raise ValueError("composition text member is too large")
        data = zf.read(txt)
    if len(data) > MAX_TEXT_BYTES:
        raise ValueError("composition text member is too large")
    lines = data.decode("utf-8-sig").splitlines()
    if not lines or [c.strip() for c in lines[0].split("|")] != COMPOSITION_HEADER:
        raise ValueError("unexpected KSEI composition header")
    expected = len(COMPOSITION_HEADER)
    records: list[list[Any]] = []
    skipped = 0
    for line in lines[1:]:
        if not line.strip():
            continue
        cells = line.split("|")
        if len(cells) != expected or cells[2].strip().upper() != "EQUITY":
            continue
        as_of = _parse_date(cells[0])
        symbol = cells[1].strip().upper().removesuffix(".JK")
        nums = [_parse_int(c) for c in cells[3:]]
        if (
            not as_of
            or not symbol
            or len(nums) != expected - 3
            or any(n is None for n in nums)
            or nums[0] <= 0
        ):
            skipped += 1
            continue
        # cells[3:] = Sec. Num, Price, 9 local, local total, 9 foreign, foreign total
        records.append([as_of, symbol, nums[1], nums[0], *nums[2:]])
    if skipped:
        logger.warning("KSEI composition archive skipped %d malformed rows", skipped)
    if not records:
        return pd.DataFrame(columns=COMPOSITION_COLUMNS)
    out = pd.DataFrame.from_records(records, columns=COMPOSITION_COLUMNS)
    out = out.drop_duplicates(subset=["symbol", "as_of"], keep="last")
    return out.sort_values(["as_of", "symbol"]).reset_index(drop=True)


def _write_view(duckdb_path: Path, parquet_path: Path, view: str) -> None:
    duckdb_path.parent.mkdir(parents=True, exist_ok=True)
    escaped = str(parquet_path).replace("\\", "/").replace("'", "''")
    con = duckdb.connect(str(duckdb_path))
    try:
        con.execute(
            f"CREATE OR REPLACE VIEW {view} AS SELECT * FROM read_parquet('{escaped}')"
        )
    finally:
        con.close()


def fetch_ksei_composition(
    settings: Settings,
    symbols: list[str] | None = None,
    *,
    max_pages: int = MAX_PAGES,
    raw_dir: str | Path | None = None,
    timeout: float = 45.0,
) -> dict[str, Any]:
    """Fetch all listed KSEI composition archives and update curated Parquet + view."""
    settings.ensure_dirs()
    target = {
        s.strip().upper().removesuffix(".JK") for s in (symbols or []) if str(s).strip()
    }
    raw_root = (
        Path(raw_dir) if raw_dir else settings.data_dir / "raw" / "ksei" / "composition"
    )
    raw_root.mkdir(parents=True, exist_ok=True)

    session = _session()
    try:
        months = discover_composition_months(
            session, max_pages=max_pages, timeout=timeout
        )
        downloaded = 0
        cached = 0
        failures: list[dict[str, str]] = []
        frames: list[pd.DataFrame] = []
        equities_seen = 0
        for month in months:
            zip_path = raw_root / f"BalanceposEfek{month}.zip"
            try:
                if zip_path.exists():
                    blob = zip_path.read_bytes()
                    cached += 1
                else:
                    url = ARCHIVE_URL.format(date=month)
                    resp = session.get(url, timeout=timeout)
                    if resp.status_code != 200:
                        raise requests.HTTPError(f"HTTP {resp.status_code}")
                    blob = resp.content
                    tmp = zip_path.with_suffix(".zip.tmp")
                    tmp.write_bytes(blob)
                    tmp.replace(zip_path)
                    downloaded += 1
                parsed = parse_composition_zip(blob)
            except Exception as exc:
                failures.append(
                    {"date": month, "error": f"{type(exc).__name__}: {exc}"}
                )
                logger.warning("KSEI composition %s failed: %s", month, exc)
                continue
            equities_seen += len(parsed)
            if target:
                parsed = parsed[parsed["symbol"].isin(target)].reset_index(drop=True)
            if not parsed.empty:
                frames.append(parsed)
    finally:
        session.close()

    outgoing = (
        pd.concat(frames, ignore_index=True)
        if frames
        else pd.DataFrame(columns=COMPOSITION_COLUMNS)
    )
    out_path = settings.curated_dir / "ksei_composition_monthly.parquet"
    existing = (
        pd.read_parquet(out_path)
        if out_path.exists()
        else pd.DataFrame(columns=COMPOSITION_COLUMNS)
    )
    combined = pd.concat([existing, outgoing], ignore_index=True)
    if not combined.empty:
        combined = (
            combined.drop_duplicates(subset=["symbol", "as_of"], keep="last")
            .sort_values(["as_of", "symbol"])
            .reset_index(drop=True)
        )
    else:
        combined = pd.DataFrame(columns=COMPOSITION_COLUMNS)
    tmp_out = out_path.with_suffix(".parquet.tmp")
    combined.to_parquet(tmp_out, index=False, compression="zstd")
    tmp_out.replace(out_path)
    _write_view(settings.duckdb_path, out_path, "ksei_composition_monthly")

    return {
        "archives_listed": len(months),
        "archives_downloaded": downloaded,
        "archives_cached": cached,
        "failures": failures,
        "months": int(combined["as_of"].nunique()) if not combined.empty else 0,
        "symbols": int(combined["symbol"].nunique()) if not combined.empty else 0,
        "rows_fetched": int(len(outgoing)),
        "rows_total": int(len(combined)),
        "equities_seen": equities_seen,
        "date_min": str(combined["as_of"].min()) if not combined.empty else None,
        "date_max": str(combined["as_of"].max()) if not combined.empty else None,
        "filter_symbols": len(target) if target else None,
        "output_parquet": str(out_path),
        "view": "ksei_composition_monthly",
    }
