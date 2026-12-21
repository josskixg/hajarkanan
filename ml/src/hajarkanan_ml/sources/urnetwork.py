"""URnetwork proxy API client (key from env URNETWORK_API_KEY)."""

from __future__ import annotations

import json
import os
import urllib.request
from typing import Any

URNETWORK_PROXIES_URL = "https://api.bringyour.com/network/proxies"


def resolve_api_key(api_key: str | None = None) -> str | None:
    """Return explicit key or URNETWORK_API_KEY, or None when unset."""
    key = (api_key or os.getenv("URNETWORK_API_KEY") or "").strip()
    return key or None


def list_proxy_urls(api_key: str | None = None, *, timeout: float = 20.0) -> list[str]:
    """List proxy client URLs from the URnetwork account API (secret; never log)."""
    key = resolve_api_key(api_key)
    if not key:
        raise ValueError("URNETWORK_API_KEY is not set")
    req = urllib.request.Request(
        URNETWORK_PROXIES_URL,
        headers={"Authorization": f"Bearer {key}", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload: Any = json.loads(resp.read().decode("utf-8"))
    clients = payload.get("clients") if isinstance(payload, dict) else None
    urls: list[str] = []
    for client in clients or []:
        proxy_client = client.get("proxy_client") if isinstance(client, dict) else None
        if not isinstance(proxy_client, dict):
            continue
        url = str(proxy_client.get("https_proxy_url") or "").strip()
        if url:
            urls.append(url)
    return urls
