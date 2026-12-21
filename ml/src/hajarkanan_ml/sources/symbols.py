"""Universe ticker loader from CLI flags, CSV file, or IDX public endpoint."""

from __future__ import annotations

import csv
from pathlib import Path

from hajarkanan_ml.idx_rules import is_regular_equity_symbol, normalize_symbol
from hajarkanan_ml.sources.idx import fetch_idx_equity_symbols

# Verified real blue-chip / liquid IDX stock codes only used when the user passes
# `--starter` explicitly or when no file/IDX source is configured during smoke runs.
VERIFIED_IDX_LIQUID_STARTER = [
    "BBCA",
    "BBRI",
    "BMRI",
    "BBNI",
    "TLKM",
    "ASII",
    "UNVR",
    "ICBP",
    "INDF",
    "ADRO",
    "ANTM",
    "INCO",
    "PTBA",
    "ITMG",
    "PGAS",
    "KLBF",
    "CPIN",
    "SMGR",
    "EXCL",
    "ISAT",
]


def load_symbols_from_csv(path: Path) -> list[str]:
    """Load stock codes from a CSV with header symbol/code/stock_code/StockCode/Code."""
    if not path.exists():
        raise FileNotFoundError(f"Symbols file not found: {path}")

    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames:
            return []
        candidates = {name.lower().strip(): name for name in reader.fieldnames}
        col = None
        for key in ("symbol", "code", "stock_code", "stockcode", "ticker", "emiten"):
            if key in candidates:
                col = candidates[key]
                break
        if col is None:
            col = reader.fieldnames[0]
        symbols = []
        for row in reader:
            raw = (row.get(col) or "").strip()
            if not raw:
                continue
            code = normalize_symbol(raw)
            if is_regular_equity_symbol(code):
                symbols.append(code)
    return sorted(set(symbols))


def resolve_symbols(
    *,
    symbols_arg: str | None = None,
    symbols_file: Path | None = None,
    try_idx_public: bool = True,
    fallback_existing_dir: Path | None = None,
) -> tuple[list[str], str]:
    """Resolve tickers cleanly without inventing symbols.

    Priority:
    1. Explicit `--symbols BBCA,BBRI,...`
    2. Explicit `--symbols-file` / `ML_SYMBOLS_FILE`
    3. Existing downloaded raw symbols in `data/raw/eod/yahoo` (for daily refresh)
    4. IDX public list (only if reachable without WAF block)
    """
    if symbols_arg and symbols_arg.strip():
        parsed = [
            normalize_symbol(s)
            for s in symbols_arg.replace(";", ",").split(",")
            if s.strip()
        ]
        filtered = sorted({s for s in parsed if is_regular_equity_symbol(s)})
        if not filtered:
            raise ValueError(f"No valid regular IDX equity symbols in --symbols: {symbols_arg!r}")
        return filtered, "cli_arg"

    if symbols_file is not None:
        loaded = load_symbols_from_csv(symbols_file)
        if not loaded:
            raise ValueError(f"No valid regular IDX equity symbols found in {symbols_file}")
        return loaded, f"csv:{symbols_file}"

    if try_idx_public:
        idx_syms, status = fetch_idx_equity_symbols()
        if status.get("status") == "ok" and idx_syms:
            return idx_syms, "idx_public"

    if fallback_existing_dir is not None and fallback_existing_dir.exists():
        existing = sorted(
            {
                normalize_symbol(p.stem)
                for p in fallback_existing_dir.glob("*.parquet")
                if is_regular_equity_symbol(p.stem)
            }
        )
        if existing:
            return existing, "existing_raw_parquet"

    raise RuntimeError(
        "Could not resolve IDX symbols: IDX public API is unreachable/blocked and no "
        "--symbols or ML_SYMBOLS_FILE was supplied. Provide --symbols BBCA,BBRI,... "
        "or a CSV file via --symbols-file."
    )
