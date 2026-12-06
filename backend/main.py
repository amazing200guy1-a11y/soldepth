"""SolDepth FastAPI Backend: Pre-Trade Solana Execution Depth & Price-Gap Terminal."""

from __future__ import annotations

from pathlib import Path
import time

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from backend.coingecko_client import fetch_token_pools_and_spot, fetch_trending_mints
from backend.depth_bridge import evaluate_depth_curves
from backend.jupiter_client import (
    build_protected_swap_tx,
    fetch_jupiter_quote,
    fetch_multi_size_quotes,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
FRONTEND_HTML = ROOT_DIR / "frontend" / "index.html"
DEFAULT_TRADE_SIZES = [100.0, 500.0, 1000.0, 5000.0, 25000.0]

app = FastAPI(
    title="SolDepth API",
    description="C++17 Multi-Size Execution Depth & CoinGecko-vs-Jupiter Price-Gap Terminal for Solana",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class ProtectedSwapRequest(BaseModel):
    output_mint: str = Field(..., min_length=32)
    user_public_key: str = Field(..., min_length=32)
    trade_size_usd: float = Field(500.0, gt=0, le=100_000)
    max_slippage_pct: float = Field(2.0, ge=0.1, le=25.0)


@app.get("/", include_in_schema=False)
async def serve_home() -> FileResponse:
    return FileResponse(FRONTEND_HTML)


@app.get("/api/health")
async def health() -> dict[str, object]:
    return {
        "status": "ok",
        "service": "soldepth",
        "track": "Trading & Financial Markets",
        "data_providers": ["CoinGecko Analyst API", "Jupiter Swap v1"],
    }


@app.get("/api/trending")
async def trending_mints() -> dict[str, object]:
    try:
        items = await fetch_trending_mints(limit=10)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"CoinGecko error: {exc}") from exc
    return {"count": len(items), "tokens": items}


@app.get("/api/depth/analyze")
async def analyze_depth(
    token_mint: str = Query(..., min_length=32),
    max_slippage_pct: float = Query(2.0, ge=0.1, le=25.0),
) -> dict[str, object]:
    try:
        cg = await fetch_token_pools_and_spot(token_mint)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"CoinGecko lookup failed: {exc}") from exc

    if not cg["pools"] or cg["spot_price_usd"] <= 0:
        raise HTTPException(status_code=404, detail="No active Solana DEX pools found for mint.")

    jup_quotes = await fetch_multi_size_quotes(
        output_mint=token_mint,
        sizes_usd=DEFAULT_TRADE_SIZES,
        token_decimals=cg["decimals"],
        slippage_bps=int(round(max_slippage_pct * 100)),
    )

    primary_reserve = max(p["reserve_usd"] for p in cg["pools"])
    queries = []
    for sz in DEFAULT_TRADE_SIZES:
        jq = jup_quotes.get(sz, {})
        queries.append(
            {
                "reserve_usd": primary_reserve,
                "spot_price_usd": cg["spot_price_usd"],
                "trade_size_usd": sz,
                "jupiter_exec_price_usd": jq.get("exec_price_usd", 0.0),
                "max_slippage_pct": max_slippage_pct,
            }
        )

    cpp_out = evaluate_depth_curves(queries)
    curve_rows = []
    for sz, row in zip(DEFAULT_TRADE_SIZES, cpp_out["results"]):
        jq = jup_quotes.get(sz, {})
        curve_rows.append(
            {
                **row,
                "jupiter_exec_price_usd": round(float(jq.get("exec_price_usd") or 0.0), 8),
                "jupiter_impact_pct": round(float(jq.get("price_impact_pct") or 0.0), 4),
                "jupiter_hops": jq.get("route_hops"),
                "context_slot": jq.get("context_slot"),
            }
        )

    return {
        "token": {
            "mint": cg["token_mint"],
            "symbol": cg["symbol"],
            "name": cg["name"],
            "decimals": cg["decimals"],
            "spot_price_usd": cg["spot_price_usd"],
            "primary_pool_reserve_usd": round(primary_reserve, 2),
            "total_pool_reserve_usd": cg["total_pool_reserve_usd"],
        },
        "engine": cpp_out["engine"],
        "cpp_elapsed_ms": cpp_out["elapsed_ms"],
        "cpp_elapsed_us": cpp_out["elapsed_us"],
        "max_slippage_pct": max_slippage_pct,
        "depth_curve": curve_rows,
        "pools": cg["pools"],
    }


@app.post("/api/swap/protected")
async def protected_swap(req: ProtectedSwapRequest) -> dict[str, object]:
    """Enforce C++17 slippage & CoinGecko price-gap circuit breaker before building Jupiter TX."""
    try:
        cg = await fetch_token_pools_and_spot(req.output_mint)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"CoinGecko lookup failed: {exc}") from exc

    if not cg["pools"] or cg["spot_price_usd"] <= 0:
        raise HTTPException(status_code=404, detail="No active Solana DEX pools for mint.")

    slip_bps = int(round(req.max_slippage_pct * 100))
    raw_quote = await fetch_jupiter_quote(req.output_mint, req.trade_size_usd, slippage_bps=slip_bps)
    if not raw_quote or not raw_quote.get("outAmount"):
        raise HTTPException(status_code=502, detail="Jupiter quote unavailable for this size.")

    scale = 10.0 ** max(0, cg["decimals"])
    out_tokens = float(raw_quote["outAmount"]) / scale
    jup_px = (req.trade_size_usd / out_tokens) if out_tokens > 0 else 0.0
    primary_reserve = max(p["reserve_usd"] for p in cg["pools"])

    gate = evaluate_depth_curves(
        [
            {
                "reserve_usd": primary_reserve,
                "spot_price_usd": cg["spot_price_usd"],
                "trade_size_usd": req.trade_size_usd,
                "jupiter_exec_price_usd": jup_px,
                "max_slippage_pct": req.max_slippage_pct,
            }
        ]
    )["results"][0]

    if gate["circuit_breaker_tripped"] != 0:
        raise HTTPException(
            status_code=409,
            detail=f"Circuit breaker tripped ({gate['verdict']}): slippage={gate['one_way_slippage_pct']}%, price_gap={gate['price_gap_bps']} bps.",
        )

    if req.user_public_key == "11111111111111111111111111111111":
        return {
            "status": "QUOTE_VERIFIED_CONNECT_WALLET_TO_SIGN",
            "gate": gate,
            "swap_transaction": None,
            "last_valid_block_height": raw_quote.get("contextSlot"),
            "prioritization_fee_lamports": "auto",
        }

    try:
        tx_data = await build_protected_swap_tx(raw_quote, req.user_public_key)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Swap TX build error: {exc}") from exc

    return {
        "status": "TX_BUILT_CLEARED",
        "gate": gate,
        "swap_transaction": tx_data["swap_transaction"],
        "last_valid_block_height": tx_data["last_valid_block_height"],
        "prioritization_fee_lamports": tx_data["prioritization_fee_lamports"],
    }


@app.get("/api/benchmark/depth")
async def benchmark_depth(curve_count: int = Query(5000, ge=100, le=20000)) -> dict[str, object]:
    """Benchmark C++17 batch depth curve evaluation vs naive Python loop."""
    queries = [
        {
            "reserve_usd": float((i % 100) * 1500 + 2500),
            "spot_price_usd": 1.25,
            "trade_size_usd": float(((i % 5) + 1) * 500),
            "jupiter_exec_price_usd": 1.26,
            "max_slippage_pct": 2.0,
        }
        for i in range(curve_count)
    ]

    cpp_res = evaluate_depth_curves(queries)

    t0 = time.perf_counter()
    py_cleared = 0
    for q in queries:
        half = max(1.0, q["reserve_usd"] * 0.5)
        slip = (q["trade_size_usd"] / (half + q["trade_size_usd"])) * 100.0
        if slip <= q["max_slippage_pct"]:
            py_cleared += 1
    py_ms = (time.perf_counter() - t0) * 1000.0

    cleared_count = sum(1 for r in cpp_res["results"] if r["circuit_breaker_tripped"] == 0)
    return {
        "curve_count": curve_count,
        "engine": cpp_res["engine"],
        "cpp_elapsed_ms": cpp_res["elapsed_ms"],
        "cpp_elapsed_us": cpp_res["elapsed_us"],
        "python_loop_ms": round(py_ms, 3),
        "cleared_count": cleared_count,
        "blocked_count": curve_count - cleared_count,
    }
