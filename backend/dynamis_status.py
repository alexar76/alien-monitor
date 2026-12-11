"""DYNAMIS — GPUs and models shared by their owners, for the monitor node.

The DYNAMIS server relays buyers to provider computers through each provider's own outbound tunnel.
This poller reads only its free public documents — never a model, never a session:

  * ``/healthz``      — identity: version, providers online, the fee in basis points
  * ``/v1/providers`` — who is connected: GPU, memory, bandwidth, engine, OS, models, price
  * ``/v1/terms``     — the fee as a share of the buyer price, and whether payments are on

An empty list means no provider computer is connected right now, not that the market is empty:
the Hub lists DYNAMIS capabilities from its signed manifest either way.
"""

from __future__ import annotations

import os
from typing import Any

import httpx

from poll_cache import ttl_cached

DEFAULT_DYNAMIS_URL = "https://dynamis.modelmarket.dev"
PROVIDER_LIMIT = 64
MODEL_LIMIT = 32


def dynamis_url() -> str:
    return (os.environ.get("ALIEN_DYNAMIS_URL") or os.environ.get("DYNAMIS_URL") or DEFAULT_DYNAMIS_URL).rstrip("/")


def dynamis_public_url() -> str:
    return (os.environ.get("ALIEN_PUBLIC_DYNAMIS_URL") or dynamis_url()).rstrip("/")


def dynamis_links() -> dict[str, str]:
    public = dynamis_public_url()
    return {
        "dashboard": f"{public}/",
        "market": f"{public}/market/v1/models",
        "terms": f"{public}/v1/terms",
        "manifest": f"{public}/ai-market/v2/manifest",
    }


def _num(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out and abs(out) < 1e9 else None


def _provider_facts(row: Any) -> dict[str, Any] | None:
    """One provider card, bounded and typed; None for a row that is not a provider."""
    if not isinstance(row, dict) or not isinstance(row.get("id"), str):
        return None
    gpu = row.get("gpu") if isinstance(row.get("gpu"), dict) else {}
    models = []
    for m in row.get("models") if isinstance(row.get("models"), list) else []:
        if isinstance(m, dict) and isinstance(m.get("id"), str) and len(models) < MODEL_LIMIT:
            models.append({"id": m["id"][:120], "kind": "embed" if m.get("kind") == "embed" else "chat",
                           "loaded": bool(m.get("loaded"))})
    tariffs = row.get("buyerTariffs") if isinstance(row.get("buyerTariffs"), list) else row.get("tariffs")
    chat = next((t for t in tariffs or [] if isinstance(t, dict) and "chat" in str(t.get("capability", ""))), None)
    return {
        "id": row["id"][:40],
        "name": str(row.get("name") or "")[:80],
        "status": str(row.get("status") or "")[:20],
        "site": str(row.get("site") or "")[:60],
        "os": str(row.get("os") or "")[:40],
        "engine": str(next((m.get("engine") for m in row.get("models") or [] if isinstance(m, dict) and m.get("engine")), "") or "")[:20],
        "gpu": str(gpu.get("name") or "")[:60],
        "vram_gb": _num(gpu.get("vramTotalGb")),
        "bandwidth_gbs": _num(gpu.get("bandwidthGbs")),
        "unified": bool(gpu.get("unified")),
        "tok_s": _num(row.get("measuredTokPerSec")),
        "price_per_m": _num(chat.get("price")) if chat else None,
        "reserved": bool(row.get("reserved")),
        "pilot": bool(row.get("pilot")),
        "url": str(row.get("url") or "")[:200],
        "models": models,
    }


@ttl_cached(ttl_s=25.0, env_var="ALIEN_DYNAMIS_TTL_S")
def fetch_dynamis_status_sync() -> dict[str, Any] | None:
    base = dynamis_url()
    try:
        with httpx.Client(timeout=4.0) as client:
            resp = client.get(f"{base}/healthz")
            if resp.status_code != 200 or not isinstance(resp.json(), dict):
                return None
            health = resp.json()
            providers: list[dict[str, Any]] = []
            terms: dict[str, Any] = {}
            try:
                resp = client.get(f"{base}/v1/providers")
                rows = resp.json().get("providers") if resp.status_code == 200 else None
                for row in rows if isinstance(rows, list) else []:
                    facts = _provider_facts(row)
                    if facts and len(providers) < PROVIDER_LIMIT:
                        providers.append(facts)
            except Exception:
                pass
            try:
                resp = client.get(f"{base}/v1/terms")
                if resp.status_code == 200 and isinstance(resp.json(), dict):
                    terms = resp.json()
            except Exception:
                pass
    except Exception:
        return None
    return {"health": health, "providers": providers, "terms": terms}


def apply_dynamis_to_nodes(nodes: list[dict[str, Any]], status: dict[str, Any] | None) -> None:
    node = next((item for item in nodes if item.get("id") == "dynamis"), None)
    if node is None:
        return
    node["url"] = dynamis_public_url()
    node["links"] = dynamis_links()
    if not status:
        node["status"] = "offline"
        node.pop("dynamis_live", None)
        node["metrics"] = {"providers": 0}
        return
    health = status.get("health") or {}
    providers = status.get("providers") or []
    terms = status.get("terms") or {}
    models = {m["id"] for p in providers for m in p.get("models", [])}
    if not health.get("ok"):
        node["status"] = "error"
    else:
        node["status"] = "active" if providers else "idle"
    node["metrics"] = {
        "providers": len(providers),
        "gpu_gb": round(sum(p.get("vram_gb") or 0 for p in providers), 1),
        "models": len(models),
    }
    fee = terms.get("feeBps", health.get("feeBps"))
    node["dynamis_live"] = {
        "version": str(health.get("version") or "") or None,
        "fee_bps": int(fee) if isinstance(fee, (int, float)) else None,
        "payments": str(terms.get("payments") or "") or None,
        "dashboard_url": dynamis_links()["dashboard"],
        "market_url": dynamis_links()["market"],
        "providers": providers,
        "not": ["Hub", "HESTIA", "a cloud"],
    }


def apply_dynamis_graph(nodes: list[dict[str, Any]], *, mode: str = "real") -> None:
    _ = mode
    apply_dynamis_to_nodes(nodes, fetch_dynamis_status_sync())
