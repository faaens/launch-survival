"""Collect new Solana pools from the CoinGecko onchain API and re-check them at fixed horizons."""
from __future__ import annotations

import json
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

BASE = "https://api.geckoterminal.com/api/v2"
HORIZONS = {"1h": 60, "6h": 360, "24h": 1440}
DEAD_LIQUIDITY = 500.0
PAGES = 5  # 20 pools a page; launches peak near 30 a minute, and we poll every 90 seconds
UA = {"Accept": "application/json", "User-Agent": "launch-survival/0.1"}

SCHEMA = """
create table if not exists pools(
  address text primary key, token text, name text, dex text, created_at text, first_seen text,
  liquidity0 real, price0 real, fdv0 real, buyers_h1 integer);
create table if not exists checks(
  address text, horizon text, checked_at text, liquidity real, price real, volume_h24 real,
  alive integer, primary key(address, horizon));
create table if not exists misses(address text, horizon text, n integer, primary key(address, horizon));
"""
MIGRATIONS = ["alter table checks add column tx_m30 integer", "alter table checks add column tx_h1 integer"]


def now() -> datetime:
    return datetime.now(timezone.utc)


def get(path: str, tries: int = 4) -> dict:
    for i in range(tries):
        try:
            req = urllib.request.Request(BASE + path, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return {"data": []}
            if e.code != 429 or i == tries - 1:
                raise
            time.sleep(20 * (i + 1))
        except (urllib.error.URLError, TimeoutError):
            if i == tries - 1:
                raise
            time.sleep(10)
    return {"data": []}


def num(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def connect(path: str) -> sqlite3.Connection:
    db = sqlite3.connect(path)
    db.execute("pragma journal_mode=wal")
    db.executescript(SCHEMA)
    for m in MIGRATIONS:
        try:
            db.execute(m)
        except sqlite3.OperationalError:
            pass  # column already there
    return db


def observe(db: sqlite3.Connection) -> int:
    added = 0
    for page in range(1, PAGES + 1):
        for p in get(f"/networks/solana/new_pools?page={page}")["data"]:
            a, rel = p["attributes"], p["relationships"]
            cur = db.execute(
                "insert or ignore into pools values(?,?,?,?,?,?,?,?,?,?)",
                (a["address"], rel["base_token"]["data"]["id"].removeprefix("solana_"), a["name"],
                 rel["dex"]["data"]["id"], a["pool_created_at"], now().isoformat(timespec="seconds"),
                 num(a.get("reserve_in_usd")), num(a.get("base_token_price_usd")), num(a.get("fdv_usd")),
                 ((a.get("transactions") or {}).get("h1") or {}).get("buyers")))
            added += cur.rowcount
    db.commit()
    return added


def due(db: sqlite3.Connection, horizon: str, minutes: int) -> list[str]:
    cutoff = now().timestamp() - minutes * 60
    rows = db.execute(
        "select address, created_at from pools p where not exists"
        " (select 1 from checks c where c.address=p.address and c.horizon=?)", (horizon,)).fetchall()
    out = []
    for addr, created in rows:
        t = datetime.fromisoformat(created.replace("Z", "+00:00")).timestamp()
        if t <= cutoff:
            out.append(addr)
    return out


def check(db: sqlite3.Connection, horizon: str, addrs: list[str]) -> int:
    done = 0
    for i in range(0, len(addrs), 30):
        batch = addrs[i:i + 30]
        seen = {p["attributes"]["address"]: p["attributes"] for p in get("/networks/solana/pools/multi/" + ",".join(batch))["data"]}
        ts = now().isoformat(timespec="seconds")
        for addr in batch:
            a = seen.get(addr)
            if a is None:
                n = db.execute("insert into misses values(?,?,1) on conflict(address,horizon) do update set n=n+1"
                               " returning n", (addr, horizon)).fetchone()[0]
                if n < 2:
                    continue
                db.execute("insert or replace into checks values(?,?,?,?,?,?,0,0,0)", (addr, horizon, ts, 0.0, None, None))
            else:
                liq = num(a.get("reserve_in_usd")) or 0.0
                tx = a.get("transactions") or {}
                count = lambda w: None if w not in tx else int((tx[w] or {}).get("buys") or 0) + int((tx[w] or {}).get("sells") or 0)
                db.execute("insert or replace into checks values(?,?,?,?,?,?,?,?,?)",
                           (addr, horizon, ts, liq, num(a.get("base_token_price_usd")),
                            num((a.get("volume_usd") or {}).get("h24")), int(liq >= DEAD_LIQUIDITY), count("m30"), count("h1")))
            done += 1
        db.commit()
    return done


def cycle(db: sqlite3.Connection, budget: int = 12) -> dict:
    stats = {"new": observe(db)}
    for h, m in HORIZONS.items():
        addrs = due(db, h, m)[: budget * 30]
        stats[h] = check(db, h, addrs)
    return stats


def main() -> None:
    path = sys.argv[1] if len(sys.argv) > 1 else "survival.db"
    interval = int(sys.argv[2]) if len(sys.argv) > 2 else 120
    db = connect(path)
    while True:
        start = time.time()
        try:
            print(now().isoformat(timespec="seconds"), cycle(db), flush=True)
        except Exception as e:  # keep collecting through transient API errors
            print(now().isoformat(timespec="seconds"), "error", repr(e), flush=True)
        time.sleep(max(5, interval - (time.time() - start)))


if __name__ == "__main__":
    main()
