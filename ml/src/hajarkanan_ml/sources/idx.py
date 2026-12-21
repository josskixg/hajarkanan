"""IDX public endpoint clients.

Per explicit operator authorization, all requests use curl_cffi browser TLS
impersonation (`chrome136`) to read official IDX JSON (Stock Summary and ticker
list). Proxies are optional; no CAPTCHA solving and no fabricated market data.
"""

from __future__ import annotations

from typing import Any

from curl_cffi import requests as curl_requests

from hajarkanan_ml.idx_rules import is_regular_equity_symbol, normalize_symbol
from hajarkanan_ml.storage import utc_now_iso

IDX_SECURITIES_URL = "https://www.idx.co.id/primary/StockData/GetSecuritiesStock"
IDX_SUMMARY_URL = "https://www.idx.co.id/primary/TradingSummary/GetStockSummary"
IDX_IMPERSONATE = "chrome136"


class IdxBlockedError(RuntimeError):
    """Raised when IDX returns a WAF challenge or non-JSON response."""


def new_idx_session(*, proxy_url: str | None = None) -> Any:
    """Create a curl_cffi session with optional HTTP(S) proxy URL."""
    kwargs: dict[str, Any] = {"impersonate": IDX_IMPERSONATE}
    if proxy_url:
        kwargs["proxies"] = {"http": proxy_url, "https": proxy_url}
    return curl_requests.Session(**kwargs)


def fetch_idx_summary_rows(
    day: str,
    session: Any,
    *,
    timeout: float = 30.0,
) -> list[dict[str, Any]]:
    """Fetch official IDX Stock Summary rows for one YYYY-MM-DD trading day.

    Returns [] on holidays (IDX returns HTTP 200 with an empty data list).
    Raises IdxBlockedError on Cloudflare challenge/non-JSON/HTTP failures.
    """
    resp = session.get(
        IDX_SUMMARY_URL,
        params={"date": day, "length": "9999", "start": "0"},
        timeout=timeout,
    )
    content_type = str(resp.headers.get("content-type", "")).lower()
    cf_mitigated = resp.headers.get("cf-mitigated")
    if cf_mitigated or resp.status_code in (401, 403, 429, 503):
        raise IdxBlockedError(
            f"IDX blocked {day}: HTTP {resp.status_code} cf-mitigated={cf_mitigated}"
        )
    if resp.status_code != 200 or "json" not in content_type:
        raise IdxBlockedError(
            f"IDX unexpected response {day}: HTTP {resp.status_code} content-type={content_type[:40]}"
        )
    payload = resp.json()
    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise IdxBlockedError(f"IDX summary {day}: JSON missing data list")
    return rows


_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.idx.co.id/id/data-pasar/ringkasan-perdagangan/ringkasan-saham/",
}


def probe_idx(timeout: float = 10.0) -> dict[str, Any]:
    """Probe the IDX public JSON API with the curl_cffi browser-impersonation client."""
    checked = utc_now_iso()
    session = new_idx_session()
    try:
        resp = session.get(
            IDX_SECURITIES_URL,
            params={"start": 0, "length": 10},
            headers=_HEADERS,
            timeout=timeout,
        )
        if resp.status_code == 200:
            try:
                data = resp.json()
                if isinstance(data, dict) and "data" in data:
                    return {
                        "name": "idx_public",
                        "status": "ok",
                        "last_checked": checked,
                        "detail": f"200 OK (IDX GetSecuritiesStock reachable via curl_cffi {IDX_IMPERSONATE})",
                    }
            except ValueError:
                pass
            return {
                "name": "idx_public",
                "status": "blocked",
                "last_checked": checked,
                "detail": "200 OK non-JSON challenge page; retry later or use manual CSV import (`import-idx-csv`)",
            }
        if resp.status_code in (401, 403, 429, 503):
            return {
                "name": "idx_public",
                "status": "blocked",
                "last_checked": checked,
                "detail": f"HTTP {resp.status_code}; retry later or use manual CSV import (`import-idx-csv`)",
            }
        return {
            "name": "idx_public",
            "status": "error",
            "last_checked": checked,
            "detail": f"HTTP {resp.status_code}",
        }
    except Exception as exc:
        return {
            "name": "idx_public",
            "status": "error",
            "last_checked": checked,
            "detail": f"{type(exc).__name__}: {exc}",
        }
    finally:
        session.close()


def fetch_idx_equity_symbols(timeout: float = 15.0) -> tuple[list[str], dict[str, Any]]:
    """Fetch regular IDX equity ticker list if accessible; returns ([], status) if blocked."""
    checked = utc_now_iso()
    session = new_idx_session()
    try:
        resp = session.get(
            IDX_SECURITIES_URL,
            params={"start": 0, "length": 2000},
            headers=_HEADERS,
            timeout=timeout,
        )
        if resp.status_code != 200:
            return [], {
                "name": "idx_public",
                "status": "blocked"
                if resp.status_code in (401, 403, 429, 503)
                else "error",
                "last_checked": checked,
                "detail": f"HTTP {resp.status_code}; provide --symbols or ML_SYMBOLS_FILE",
            }
        payload = resp.json()
        rows = payload.get("data") or []
        codes = []
        for row in rows:
            raw_code = str(row.get("Code") or row.get("StockCode") or "")
            name = str(row.get("Name") or row.get("StockName") or "")
            if is_regular_equity_symbol(raw_code, instrument_name=name):
                codes.append(normalize_symbol(raw_code))
        unique_codes = sorted(set(codes))
        return unique_codes, {
            "name": "idx_public",
            "status": "ok",
            "last_checked": checked,
            "detail": f"200 OK ({len(unique_codes)} regular equity tickers via curl_cffi {IDX_IMPERSONATE})",
        }
    except Exception as exc:
        return [], {
            "name": "idx_public",
            "status": "error",
            "last_checked": checked,
            "detail": f"{type(exc).__name__}: {exc}",
        }
    finally:
        session.close()
