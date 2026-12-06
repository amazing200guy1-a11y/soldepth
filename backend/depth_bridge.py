"""ctypes bridge to compiled C++17 depth_engine shared library with Python fallback."""

from __future__ import annotations

import ctypes
import os
import time
from pathlib import Path
from typing import Any

CPP_DIR = Path(__file__).resolve().parent.parent / "cpp_depth"
LIB_NAME = "depth_engine.dll" if os.name == "nt" else "libdepth_engine.so"
LIB_PATH = CPP_DIR / LIB_NAME


class DepthQueryC(ctypes.Structure):
    _fields_ = [
        ("reserve_usd", ctypes.c_double),
        ("spot_price_usd", ctypes.c_double),
        ("trade_size_usd", ctypes.c_double),
        ("jupiter_exec_price_usd", ctypes.c_double),
        ("max_slippage_pct", ctypes.c_double),
    ]


class DepthResultC(ctypes.Structure):
    _fields_ = [
        ("effective_price_usd", ctypes.c_double),
        ("one_way_slippage_pct", ctypes.c_double),
        ("round_trip_loss_pct", ctypes.c_double),
        ("break_even_gain_pct", ctypes.c_double),
        ("price_gap_bps", ctypes.c_double),
        ("max_safe_size_usd", ctypes.c_double),
        ("circuit_breaker_tripped", ctypes.c_int32),
    ]


def _load_lib():
    if LIB_PATH.exists():
        lib = ctypes.CDLL(str(LIB_PATH))
        lib.evaluate_depth_batch.argtypes = [
            ctypes.POINTER(DepthQueryC),
            ctypes.POINTER(DepthResultC),
            ctypes.c_int32,
        ]
        lib.evaluate_depth_batch.restype = ctypes.c_double
        return lib
    return None


_CPP_LIB = _load_lib()


def _python_eval(q: dict[str, Any]) -> dict[str, Any]:
    reserve = max(1.0, float(q.get("reserve_usd", 1.0)))
    spot = max(1e-9, float(q.get("spot_price_usd", 1.0)))
    size = max(1.0, float(q.get("trade_size_usd", 100.0)))
    jup_px = float(q.get("jupiter_exec_price_usd") or spot)
    if jup_px <= 0:
        jup_px = spot
    max_slip = max(0.1, float(q.get("max_slippage_pct", 2.0)))

    half_depth = max(1.0, reserve * 0.5)
    slip_pct = (size / (half_depth + size)) * 100.0
    eff_px = spot * (1.0 + slip_pct / 100.0)
    rt_loss = min(95.0, slip_pct * 2.0)
    break_even = (rt_loss / max(1.0, 100.0 - rt_loss)) * 100.0
    gap_bps = abs((jup_px - spot) / spot) * 10000.0
    max_safe = half_depth * (max_slip / max(0.1, 100.0 - max_slip))

    breaker = 0
    if slip_pct > max_slip:
        breaker = 1
    elif gap_bps > 250.0:
        breaker = 2

    return {
        "trade_size_usd": size,
        "effective_price_usd": round(eff_px, 8),
        "one_way_slippage_pct": round(slip_pct, 3),
        "round_trip_loss_pct": round(rt_loss, 3),
        "break_even_gain_pct": round(break_even, 3),
        "price_gap_bps": round(gap_bps, 2),
        "max_safe_size_usd": round(max_safe, 2),
        "circuit_breaker_tripped": breaker,
        "verdict": (
            "CLEARED"
            if breaker == 0
            else ("HIGH_SLIPPAGE_BLOCK" if breaker == 1 else "PRICE_GAP_BLOCK")
        ),
    }


def evaluate_depth_curves(queries: list[dict[str, Any]]) -> dict[str, Any]:
    """Evaluate a batch of depth queries in compiled C++17 (or Python fallback)."""
    n = len(queries)
    if _CPP_LIB is not None and n > 0:
        in_arr = (DepthQueryC * n)()
        out_arr = (DepthResultC * n)()
        for i, q in enumerate(queries):
            in_arr[i] = DepthQueryC(
                reserve_usd=float(q.get("reserve_usd", 1.0)),
                spot_price_usd=float(q.get("spot_price_usd", 1.0)),
                trade_size_usd=float(q.get("trade_size_usd", 100.0)),
                jupiter_exec_price_usd=float(q.get("jupiter_exec_price_usd") or 0.0),
                max_slippage_pct=float(q.get("max_slippage_pct", 2.0)),
            )
        elapsed_us = float(_CPP_LIB.evaluate_depth_batch(in_arr, out_arr, n))
        results = []
        for i, q in enumerate(queries):
            r = out_arr[i]
            breaker = int(r.circuit_breaker_tripped)
            results.append(
                {
                    "trade_size_usd": float(q.get("trade_size_usd", 100.0)),
                    "effective_price_usd": round(float(r.effective_price_usd), 8),
                    "one_way_slippage_pct": float(r.one_way_slippage_pct),
                    "round_trip_loss_pct": float(r.round_trip_loss_pct),
                    "break_even_gain_pct": float(r.break_even_gain_pct),
                    "price_gap_bps": float(r.price_gap_bps),
                    "max_safe_size_usd": float(r.max_safe_size_usd),
                    "circuit_breaker_tripped": breaker,
                    "verdict": (
                        "CLEARED"
                        if breaker == 0
                        else ("HIGH_SLIPPAGE_BLOCK" if breaker == 1 else "PRICE_GAP_BLOCK")
                    ),
                }
            )
        engine = "cpp17_native"
    else:
        t0 = time.perf_counter()
        results = [_python_eval(q) for q in queries]
        elapsed_us = (time.perf_counter() - t0) * 1_000_000.0
        engine = "python_fallback"

    return {
        "engine": engine,
        "count": n,
        "elapsed_ms": round(elapsed_us / 1000.0, 4),
        "elapsed_us": round(elapsed_us, 2),
        "results": results,
    }
