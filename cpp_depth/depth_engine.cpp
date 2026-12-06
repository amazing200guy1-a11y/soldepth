#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>

#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT
#endif

extern "C" {

struct DepthQueryC {
    double reserve_usd;
    double spot_price_usd;
    double trade_size_usd;
    double jupiter_exec_price_usd;
    double max_slippage_pct;
};

struct DepthResultC {
    double effective_price_usd;
    double one_way_slippage_pct;
    double round_trip_loss_pct;
    double break_even_gain_pct;
    double price_gap_bps;
    double max_safe_size_usd;
    int32_t circuit_breaker_tripped; // 0=CLEARED, 1=HIGH_SLIPPAGE, 2=PRICE_GAP
};

EXPORT double evaluate_depth_batch(
    const DepthQueryC* inputs,
    DepthResultC* outputs,
    int32_t count
) {
    auto t0 = std::chrono::high_resolution_clock::now();
    for (int32_t i = 0; i < count; ++i) {
        double reserve = std::max(1.0, inputs[i].reserve_usd);
        double spot = std::max(1e-9, inputs[i].spot_price_usd);
        double size = std::max(1.0, inputs[i].trade_size_usd);
        double jup_px = inputs[i].jupiter_exec_price_usd > 0.0 ? inputs[i].jupiter_exec_price_usd : spot;
        double max_slip = std::max(0.1, inputs[i].max_slippage_pct);

        double half_depth = std::max(1.0, reserve * 0.5);
        double slip_pct = (size / (half_depth + size)) * 100.0;
        double eff_px = spot * (1.0 + slip_pct / 100.0);
        double rt_loss = std::min(95.0, slip_pct * 2.0);
        double break_even = (rt_loss / std::max(1.0, 100.0 - rt_loss)) * 100.0;

        double gap_bps = std::abs((jup_px - spot) / spot) * 10000.0;
        double max_safe = half_depth * (max_slip / std::max(0.1, 100.0 - max_slip));

        int32_t breaker = 0;
        if (slip_pct > max_slip) {
            breaker = 1;
        } else if (gap_bps > 250.0) {
            breaker = 2;
        }

        outputs[i].effective_price_usd = eff_px;
        outputs[i].one_way_slippage_pct = std::round(slip_pct * 1000.0) / 1000.0;
        outputs[i].round_trip_loss_pct = std::round(rt_loss * 1000.0) / 1000.0;
        outputs[i].break_even_gain_pct = std::round(break_even * 1000.0) / 1000.0;
        outputs[i].price_gap_bps = std::round(gap_bps * 100.0) / 100.0;
        outputs[i].max_safe_size_usd = std::round(max_safe * 100.0) / 100.0;
        outputs[i].circuit_breaker_tripped = breaker;
    }
    auto t1 = std::chrono::high_resolution_clock::now();
    return std::chrono::duration<double, std::micro>(t1 - t0).count();
}

}
