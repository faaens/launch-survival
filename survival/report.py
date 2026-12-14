"""Turn survival.db into docs/data.json for the static dashboard.

A launch is "still trading" at a checkpoint when its pool had at least one trade since the
previous checkpoint (launch, 1h, 6h): its 24h volume grew or its last-trade price moved.
"Tradable" means the pool still reports at least $1,000 of liquidity.
"Holds value" means the price is at least half of the price when we first saw the pool.
Pools that vanished from the API count as dead with a -100% return.
"""
from __future__ import annotations

import json
import sqlite3
import statistics as st
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone

HORIZONS = ["1h", "6h", "24h"]
TRADABLE = 1000.0
DEX_NAMES = {
    "pump-fun": "Pump.fun (bonding curve)", "pumpswap": "PumpSwap", "meteora-dbc": "Meteora DBC",
    "meteora-damm-v2": "Meteora DAMM v2", "raydium-launchlab": "Raydium LaunchLab", "bags-fm": "Bags",
    "raydium": "Raydium AMM", "raydium-clmm": "Raydium CLMM", "moonshot": "Moonshot", "meteora": "Meteora DLMM",
    "orca": "Orca", "boop-fun": "Boop", "believe": "Believe",
}
MIN_GROUP = 20  # launchpads with fewer checked pools are merged into "Other"


def pct(n: int, d: int) -> float | None:
    return round(100 * n / d, 1) if d else None


def build(db: sqlite3.Connection) -> dict:
    pools = {r[0]: r for r in db.execute("select address, dex, created_at, liquidity0, price0 from pools")}
    checks = defaultdict(dict)
    for addr, h, liq, price, vol, alive in db.execute("select address, horizon, liquidity, price, volume_h24, alive from checks"):
        checks[h][addr] = (liq or 0.0, price, vol, alive)
    prev_h = {"1h": None, "6h": "1h", "24h": "6h"}

    def trading(h: str, addr: str, price, vol, p0) -> bool:
        if price is None:
            return False  # pool vanished
        prev = checks[prev_h[h]].get(addr) if prev_h[h] else None
        if prev is None:
            return abs(price - p0) > 1e-12 * max(abs(p0), 1e-30) if p0 else False
        _, pp, pv, _ = prev
        return (vol or 0) > (pv or 0) + 0.01 or (pp is not None and abs(price - pp) > 1e-12 * max(abs(pp), 1e-30))

    counts = Counter(p[1] for p in pools.values())
    group = lambda dex: dex if counts[dex] >= MIN_GROUP else "other"

    out_h = {}
    for h in HORIZONS:
        rows = defaultdict(list)
        for addr, (liq, price, vol, _) in checks[h].items():
            p = pools.get(addr)
            if not p:
                continue
            p0 = p[4]
            ret = -100.0 if not price or not p0 else 100 * (price / p0 - 1)
            rows[group(p[1])].append((liq >= TRADABLE, bool(price is not None and p0 and price >= 0.5 * p0), ret, liq, trading(h, addr, price, vol, p0), price is None))
            rows["all"].append(rows[group(p[1])][-1])
        out_h[h] = {
            g: {
                "n": len(v),
                "tradable_pct": pct(sum(1 for x in v if x[0]), len(v)),
                "trading_pct": pct(sum(1 for x in v if x[4]), len(v)),
                "vanished_pct": pct(sum(1 for x in v if x[5]), len(v)),
                "holding_pct": pct(sum(1 for x in v if x[1]), len(v)),
                "median_return_pct": round(st.median(x[2] for x in v), 1),
                "up_pct": pct(sum(1 for x in v if x[2] > 0), len(v)),
                "median_liquidity": round(st.median(x[3] for x in v)),
            }
            for g, v in rows.items() if v
        }

    hourly = defaultdict(Counter)
    for _, dex, created, *_ in pools.values():
        hourly[created[:13] + ":00Z"][group(dex)] += 1
    created = sorted(p[2] for p in pools.values())
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "window": {"from": created[0] if created else None, "to": created[-1] if created else None},
        "pools": len(pools),
        "tradable_usd": TRADABLE,
        "launchpads": {g: {"name": DEX_NAMES.get(g, "Other launchpads" if g == "other" else g), "launches": sum(c for d, c in counts.items() if group(d) == g)}
                       for g in sorted({group(d) for d in counts}, key=lambda g: -sum(c for d, c in counts.items() if group(d) == g))},
        "horizons": out_h,
        "hourly": [{"hour": k, **v} for k, v in sorted(hourly.items())],
    }


def main() -> None:
    db_path = sys.argv[1] if len(sys.argv) > 1 else "survival.db"
    out = sys.argv[2] if len(sys.argv) > 2 else "docs/data.json"
    data = build(sqlite3.connect(f"file:{db_path}?mode=ro", uri=True))
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    print(out, data["pools"], "pools", {h: v.get("all", {}).get("n", 0) for h, v in data["horizons"].items()})


if __name__ == "__main__":
    main()
