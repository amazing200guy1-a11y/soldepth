"""Tests for SolDepth C++17 depth bridge, circuit breaker, and FastAPI routes."""

from fastapi.testclient import TestClient

from backend.depth_bridge import evaluate_depth_curves
from backend.main import app

client = TestClient(app)


def test_health() -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["track"] == "Trading & Financial Markets"


def test_depth_circuit_breaker_blocks_thin_pool_and_price_gap() -> None:
    res = evaluate_depth_curves(
        [
            {
                "reserve_usd": 500_000.0,
                "spot_price_usd": 1.0,
                "trade_size_usd": 500.0,
                "jupiter_exec_price_usd": 1.002,
                "max_slippage_pct": 2.0,
            },
            {
                "reserve_usd": 10_000.0,
                "spot_price_usd": 1.0,
                "trade_size_usd": 2_000.0,
                "jupiter_exec_price_usd": 1.01,
                "max_slippage_pct": 2.0,
            },
            {
                "reserve_usd": 500_000.0,
                "spot_price_usd": 1.0,
                "trade_size_usd": 500.0,
                "jupiter_exec_price_usd": 1.08,
                "max_slippage_pct": 2.0,
            },
        ]
    )
    rows = res["results"]
    assert rows[0]["verdict"] == "CLEARED"
    assert rows[1]["verdict"] == "HIGH_SLIPPAGE_BLOCK"
    assert rows[2]["verdict"] == "PRICE_GAP_BLOCK"


def test_depth_benchmark_endpoint() -> None:
    resp = client.get("/api/benchmark/depth?curve_count=200")
    assert resp.status_code == 200
    body = resp.json()
    assert body["curve_count"] == 200
    assert body["cleared_count"] + body["blocked_count"] == 200
