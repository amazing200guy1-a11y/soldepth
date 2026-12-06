"""CoinGecko Analyst API client for Solana token spot price, pool reserves & DEX matrix."""

from __future__ import annotations

import os
from typing import Any

import httpx

COINGECKO_BASE = "https://pro-api.coingecko.com/api/v3"


def _headers() -> dict[str, str]:
    key = os.getenv("COINGECKO_API_KEY", "").strip()
    return {"x-cg-pro-api-key": key} if key else {}


async def fetch_token_pools_and_spot(token_mint: str) -> dict[str, Any]:
    """Fetch CoinGecko on-chain Solana pools + token info for any mint."""
    mint = token_mint.strip()
    pools_url = f"{COINGECKO_BASE}/onchain/networks/solana/tokens/{mint}/pools"
    info_url = f"{COINGECKO_BASE}/onchain/networks/solana/tokens/{mint}"

    async with httpx.AsyncClient(timeout=12.0) as client:
        pools_resp = await client.get(pools_url, headers=_headers())
        pools_resp.raise_for_status()
        raw_pools = pools_resp.json().get("data", [])[:12]

        token_meta: dict[str, Any] = {}
        try:
            info_resp = await client.get(info_url, headers=_headers())
            if info_resp.status_code == 200:
                token_meta = info_resp.json().get("data", {}).get("attributes", {}) or {}
        except Exception:
            token_meta = {}

    pools: list[dict[str, Any]] = []
    for item in raw_pools:
        attrs = item.get("attributes", {}) or {}
        vol = attrs.get("volume_usd", {}) or {}
        pc = attrs.get("price_change_percentage", {}) or {}
        rels = item.get("relationships", {}) or {}
        dex_id = (rels.get("dex", {}).get("data", {}) or {}).get("id", "solana-dex")
        pools.append(
            {
                "pool_address": attrs.get("address", ""),
                "name": attrs.get("name", "SOLANA/POOL"),
                "dex": dex_id,
                "price_usd": float(attrs.get("base_token_price_usd") or 0.0),
                "reserve_usd": float(attrs.get("reserve_in_usd") or 0.0),
                "volume_24h_usd": float(vol.get("h24") or 0.0),
                "fdv_usd": float(attrs.get("fdv_usd") or 0.0),
                "price_change_24h_pct": float(pc.get("h24") or 0.0),
            }
        )

    spot_price = float(token_meta.get("price_usd") or 0.0)
    if spot_price <= 0.0 and pools:
        spot_price = float(pools[0].get("price_usd") or 0.0)

    decimals = int(token_meta.get("decimals") or 6)
    total_reserve = sum(p["reserve_usd"] for p in pools)

    return {
        "token_mint": mint,
        "symbol": str(token_meta.get("symbol") or (pools[0]["name"].split("/")[0].strip() if pools else "TOKEN")),
        "name": str(token_meta.get("name") or mint[:8]),
        "decimals": decimals,
        "spot_price_usd": spot_price,
        "total_pool_reserve_usd": round(total_reserve, 2),
        "pools": pools,
    }


async def fetch_trending_mints(limit: int = 12) -> list[dict[str, Any]]:
    """Fetch top trending Solana tokens & primary pool TVL from CoinGecko."""
    url = f"{COINGECKO_BASE}/onchain/networks/solana/trending_pools"
    async with httpx.AsyncClient(timeout=12.0) as client:
        resp = await client.get(url, headers=_headers())
        resp.raise_for_status()
        raw = resp.json().get("data", [])[:limit]

    out: list[dict[str, Any]] = []
    for item in raw:
        attrs = item.get("attributes", {}) or {}
        rels = item.get("relationships", {}) or {}
        base_id = (rels.get("base_token", {}).get("data", {}) or {}).get("id", "")
        mint = base_id.replace("solana_", "") if base_id else ""
        if not mint:
            continue
        out.append(
            {
                "mint": mint,
                "name": attrs.get("name", "POOL"),
                "price_usd": float(attrs.get("base_token_price_usd") or 0.0),
                "reserve_usd": float(attrs.get("reserve_in_usd") or 0.0),
            }
        )
    return out
