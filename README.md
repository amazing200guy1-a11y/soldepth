# SolDepth

> **Charts show one price—order size reveals the truth. Know your real exit cost before you swap on Solana.**
>
> **C++17 Multi-Size Execution Depth Curve, CoinGecko-vs-Jupiter Price-Gap Circuit Breaker & Protected Solana Swap Builder**

- **Live Deployment:** https://soldepth.onrender.com
- **Source Code:** https://github.com/amazing200guy1-a11y/soldepth
- **Hackathon Track:** `Trading & Financial Markets` (Long Tail Solana Hackathon — CoinGecko API + Superteam)

### 10-Second Judge Summary
- **The Problem:** Retail Solana traders see a spot price (`$1.00`) and enter a `$5,000` swap without seeing that AMM depth collapses above `$1,200` or that live DEX execution diverges sharply from CoinGecko market price.
- **The Solution:** **SolDepth** queries **CoinGecko On-Chain Pools** + **live Jupiter Swap v1** across 5 order sizes (`$100` to `$25,000`), runs a compiled **C++17 (`g++ -O3`) microstructure circuit breaker**, and refuses to build a wallet transaction if slippage or price-gap exceeds the trader's limit.
- **C++17 Microstructure Formulas (`cpp_depth/depth_engine.cpp`):**
  $$\text{Slip}_{1\text{-way}} = \frac{Q}{\max(1,\; 0.5 R) + Q} \times 100\%, \qquad \text{Break-Even Gain} = \frac{\text{RT}_{\text{loss}}}{100 - \text{RT}_{\text{loss}}} \times 100\%, \qquad \text{Gap}_{\text{bps}} = \left|\frac{P_{\text{Jup}} - P_{\text{CG}}}{P_{\text{CG}}}\right| \times 10^4$$

## Try It in Two Minutes

| Step | What to do | What you should see |
| :--- | :--- | :--- |
| **1** | Open https://soldepth.onrender.com and analyze a Solana mint (or click a trending mint) | **Multi-size Depth Curve** (`$100` → `$25,000`) + CoinGecko-vs-Jupiter price gap in bps |
| **2** | Set a tight max slippage (e.g. `1.0%`) on a thin pool | C++17 circuit breaker **BLOCKS execution (`HTTP 409`)** before a bad swap TX can be built |
| **3** | Switch to a deep liquid pool within tolerance & inspect **Math Lab** | Status turns **`CLEARED`** with signable swap TX preview; **5,000-curve** C++17 benchmark runs live |

## What Is Verified vs. Current Boundary

| What is live and verified | Where the boundary is |
| :--- | :--- |
| Live CoinGecko Solana pool reserves & trending mints + live **Jupiter Swap v1** quotes across order sizes | Building a live broadcastable swap TX requires **Phantom / Solflare** wallet keypair; without an extension, TX check runs in clean demo-wallet verification mode |
| Compiled **C++17 (`g++ -O3`)** depth & price-gap circuit breaker refusing unsafe swaps (`HTTP 409`) | Non-custodial: SolDepth builds & inspects routes; user always signs inside their own wallet |
| Local verification suite: `python -m pytest` (**3 passed**) & live `/api/health` (**200 OK**) | Price feeds reflect live CoinGecko/Jupiter quotes at request time subject to upstream rate limits |

---

## System Architecture

```mermaid
flowchart LR
    A["Solana Token Mint + Max Slippage"] --> B["CoinGecko Analyst API\n(Spot Price + All DEX Pools)"]
    A --> C["Jupiter Swap v1\n(Live Quotes: $100 -> $25,000)"]
    B --> D["C++17 Depth & Circuit-Breaker Kernel\n(g++ -O3 ctypes evaluate_depth_batch)"]
    C --> D
    D -->|"CLEARED"| E["Protected Jupiter TX Builder\n(Phantom / Solflare Signable TX)"]
    D -->|"HIGH_SLIPPAGE / PRICE_GAP"| F["Execution Blocked (HTTP 409)"]
```

---

## How Coingecko API is used

- `GET /onchain/networks/solana/tokens/{mint}/pools` & `/tokens/{mint}` — retrieves live Solana pool reserves (`reserve_in_usd`), DEX venue (`raydium`, `orca`, `meteora`), spot price, and token decimals.
- `GET /onchain/networks/solana/trending_pools` — powers the live **Trending Solana Mints** quick-selector in Tab 2.
- All market displays include explicit [CoinGecko API](https://www.coingecko.com/en/api) attribution in the header and footer.

## How Solana is used

- **Wallet Integration:** Connects **Phantom / Solflare** directly in the browser (`window.solana` / `window.solflare`) to supply the signer's public key.
- **Live Jupiter Swap v1 Execution (`lite-api.jup.ag/swap/v1/quote` & `/swap`):** Queries concurrent multi-size routes (`$100`–`$25,000`) and builds a guarded base64 Solana swap transaction (`wrapAndUnwrapSol`, `prioritizationFeeLamports: "auto"`) only when the C++17 circuit breaker returns `CLEARED`.

---

## Screenshots

### 1. Execution Depth & Price-Gap Terminal
![SolDepth Execution Depth Terminal](assets/tab1-depth.png)

### 2. Cross-DEX Pool Matrix & Trending Mints
![SolDepth Cross-DEX Pool Matrix](assets/tab2-pools.png)

### 3. C++17 Microstructure Math Lab (5,000-Curve Benchmark)
![SolDepth C++17 Math Lab](assets/tab3-lab.png)

---

## Setup (`.env.example`)

```bash
cp .env.example .env   # add COINGECKO_API_KEY
pip install -r requirements.txt
pytest -v
uvicorn backend.main:app --reload
```

> *Built originally during the Long Tail Solana Hackathon (`Trading & Financial Markets` track). Data powered by CoinGecko API.*
