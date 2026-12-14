"""Turn survival.db into docs/data.json and docs/pools.csv for the static dashboard.

"Still trading" at a checkpoint (1h, 6h, 24h after pool creation) means the pool had at least one
buy or sell in the 30 minutes before the check, as counted by CoinGecko's onchain API
(transactions.m30). Every checkpoint uses the same 30-minute window, so horizons compare fairly.
Checks recorded before the collector stored these counts are left out of the trading metric.
"Tradable" means the pool still reports at least $1,000 of liquidity.
"Holds value" means the price is at least half of the price when we first saw the pool.
Pools that vanished from the API (missing on two checks in a row) count as not trading, with a
-100% return. A pool that is present but has no price is left out of the price statistics.
"""
from __future__ import annotations

import csv
import json
import math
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


def wilson(k: int, n: int, z: float = 1.96) -> list[float] | None:
    """95% confidence interval for a share, in percent."""
    if not n:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(100 * max(0.0, c - h), 1), round(100 * min(1.0, c + h), 1)]


def build(db: sqlite3.Connection) -> dict:
    pools = {r[0]: r for r in db.execute("select address, dex, created_at, liquidity0, price0 from pools")}
    cols = {r[1] for r in db.execute("pragma table_info(checks)")}
    tx = "tx_m30" if "tx_m30" in cols else "null"
    checks = defaultdict(dict)
    for addr, h, liq, price, alive, m30 in db.execute(f"select address, horizon, liquidity, price, alive, {tx} from checks"):
        checks[h][addr] = (liq or 0.0, price, alive, m30)

    counts = Counter(p[1] for p in pools.values())
    group = lambda dex: dex if counts[dex] >= MIN_GROUP else "other"

    out_h = {}
    for h in HORIZONS:
        rows = defaultdict(list)
        for addr, (liq, price, alive, m30) in checks[h].items():
            p = pools.get(addr)
            if not p:
                continue
            p0 = p[4]
            vanished = price is None and not alive and liq == 0.0 and m30 in (0, None)
            if vanished:
                ret, trading = -100.0, False
            else:
                ret = 100 * (price / p0 - 1) if price and p0 else None
                trading = None if m30 is None else m30 > 0
            row = (liq >= TRADABLE, ret is not None and ret >= -50, ret, liq, trading, vanished)
            rows[group(p[1])].append(row)
            rows["all"].append(row)

        def summary(v):
            act = [x[4] for x in v if x[4] is not None]
            rets = [x[2] for x in v if x[2] is not None]
            k = sum(act)
            return {
                "n": len(v),
                "n_trading": len(act),
                "trading_pct": pct(k, len(act)),
                "trading_ci": wilson(k, len(act)),
                "tradable_pct": pct(sum(1 for x in v if x[0]), len(v)),
                "vanished_pct": pct(sum(1 for x in v if x[5]), len(v)),
                "holding_pct": pct(sum(1 for x in v if x[1]), len(rets)),
                "median_return_pct": round(st.median(rets), 1) if rets else None,
                "up_pct": pct(sum(1 for r in rets if r > 0), len(rets)),
                "median_liquidity": round(st.median(x[3] for x in v)),
            }
        out_h[h] = {g: summary(v) for g, v in rows.items() if v}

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


def export_csv(db: sqlite3.Connection, path: str) -> int:
    """One row per pool with its checks, so every number on the page can be traced to Solana addresses."""
    checks = defaultdict(dict)
    cols_db = {r[1] for r in db.execute("pragma table_info(checks)")}
    tx = "tx_m30" if "tx_m30" in cols_db else "null"
    for addr, h, liq, price, vol, m30 in db.execute(f"select address, horizon, liquidity, price, volume_h24, {tx} from checks"):
        checks[addr][h] = (liq, price, vol, m30)
    cols = ["pool", "token_mint", "launchpad", "created_at", "first_seen", "liquidity0_usd", "price0_usd"]
    for h in HORIZONS:
        cols += [f"liquidity_{h}_usd", f"price_{h}_usd", f"volume24h_{h}_usd", f"trades_last30m_{h}"]
    n = 0
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for addr, token, dex, created, seen, liq0, p0 in db.execute(
                "select address, token, dex, created_at, first_seen, liquidity0, price0 from pools order by created_at"):
            row = [addr, token, dex, created, seen, liq0, p0]
            for h in HORIZONS:
                row += list(checks[addr].get(h, (None, None, None, None)))
            w.writerow(row)
            n += 1
    return n


def main() -> None:
    db_path = sys.argv[1] if len(sys.argv) > 1 else "survival.db"
    out = sys.argv[2] if len(sys.argv) > 2 else "docs/data.json"
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    data = build(db)
    export_csv(db, out.rsplit("/", 1)[0] + "/pools.csv" if "/" in out else "pools.csv")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    print(out, data["pools"], "pools", {h: v.get("all", {}).get("n", 0) for h, v in data["horizons"].items()})


if __name__ == "__main__":
    main()
