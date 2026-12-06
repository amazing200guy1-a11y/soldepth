"""Jupiter Swap v1 client for multi-size Solana quotes and protected TX building."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
JUPITER_QUOTE_URLS = [
    "https://lite-api.jup.ag/swap/v1/quote",
    "https://api.jup.ag/swap/v1/quote",
]
JUPITER_SWAP_URLS = [
    "https://lite-api.jup.ag/swap/v1/swap",
    "https://api.jup.ag/swap/v1/swap",
]


async def fetch_jupiter_quote(
    output_mint: str,
    amount_usdc: float,
    slippage_bps: int = 100,
) -> dict[str, Any] | None:
    """Fetch a live USDC -> output_mint quote from Jupiter Swap v1."""
    raw_usdc = max(1_000_000, int(round(amount_usdc * 1_000_000)))
    params = {
        "inputMint": USDC_MINT,
        "outputMint": output_mint,
        "amount": str(raw_usdc),
        "slippageBps": str(slippage_bps),
    }
    async with httpx.AsyncClient(timeout=8.0) as client:
        for url in JUPITER_QUOTE_URLS:
            for _attempt in range(2):
                try:
                    resp = await client.get(url, params=params)
                    if resp.status_code == 200:
                        return resp.json()
                except Exception:
                    continue
    return None


async def fetch_multi_size_quotes(
    output_mint: str,
    sizes_usd: list[float],
    token_decimals: int = 6,
    slippage_bps: int = 100,
) -> dict[float, dict[str, Any]]:
    """Query Jupiter Swap v1 concurrently across multiple trade sizes."""
    tasks = [fetch_jupiter_quote(output_mint, sz, slippage_bps=slippage_bps) for sz in sizes_usd]
    raw_results = await asyncio.gather(*tasks, return_exceptions=True)
    out: dict[float, dict[str, Any]] = {}
    scale = 10.0 ** max(0, token_decimals)

    for sz, res in zip(sizes_usd, raw_results):
        if isinstance(res, dict) and res.get("outAmount"):
            out_tokens = float(res["outAmount"]) / scale
            exec_px = (sz / out_tokens) if out_tokens > 0 else 0.0
            out[sz] = {
                "exec_price_usd": exec_px,
                "out_amount_tokens": round(out_tokens, 4),
                "price_impact_pct": float(res.get("priceImpactPct") or 0.0) * 100.0,
                "route_hops": len(res.get("routePlan") or []),
                "context_slot": res.get("contextSlot"),
                "raw_quote": res,
            }
    return out


async def build_protected_swap_tx(
    quote_response: dict[str, Any],
    user_public_key: str,
) -> dict[str, Any]:
    """Build a base64 Solana swap transaction via Jupiter Swap v1 for wallet signing."""
    payload = {
        "quoteResponse": quote_response,
        "userPublicKey": user_public_key,
        "wrapAndUnwrapSol": True,
        "dynamicComputeUnitLimit": True,
        "prioritizationFeeLamports": "auto",
    }
    async with httpx.AsyncClient(timeout=10.0) as client:
        for url in JUPITER_SWAP_URLS:
            resp = await client.post(url, json=payload)
            if resp.status_code == 200:
                data = resp.json()
                return {
                    "swap_transaction": data.get("swapTransaction"),
                    "last_valid_block_height": data.get("lastValidBlockHeight"),
                    "prioritization_fee_lamports": data.get("prioritizationFeeLamports"),
                }
    raise RuntimeError("Jupiter swap builder unavailable")
