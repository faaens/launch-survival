# Launch Survival

**How many new Solana tokens are still trading 1, 6 and 24 hours after launch, by launchpad?**

Live dashboard: **https://fogvale.github.io/launch-survival/**

Launch Survival records the new Solana pools that CoinGecko's onchain API lists (the first five pages of its `new_pools` feed every 90 seconds), then checks each pool again 1, 6 and 24 hours after it was created. It answers three questions a trader, a launchpad or a researcher cares about:

- **Still trading:** did the pool have at least one buy or sell in the 30 minutes before the check? The window is the same at every age, so 1h, 6h and 24h compare fairly.
- **Tradable:** does it still report at least $1,000 of liquidity?
- **Price:** median change from the first price we saw, and the share of pools above it.

Everything is split by launchpad (Pump.fun bonding curve, PumpSwap, Meteora DAMM v2, Meteora DBC, Raydium LaunchLab and others), so you can compare where launches survive.

| Desktop | Phone |
| --- | --- |
| ![Dashboard on desktop](screenshots/desktop.png) | ![Dashboard on a phone](screenshots/mobile.png) |

## How Coingecko API is used

All data comes from CoinGecko's keyless public onchain API (GeckoTerminal, `https://api.geckoterminal.com/api/v2`). No API key is needed or stored.

| Endpoint | What for |
| --- | --- |
| `GET /networks/solana/new_pools?page=1..5` | Every 90 seconds: record each new pool, its launchpad (`dex`), creation time, first price, liquidity and FDV. |
| `GET /networks/solana/pools/multi/{up to 30 addresses}` | At 1, 6 and 24 hours after creation: liquidity (`reserve_in_usd`), last-trade price (`base_token_price_usd`), 24-hour volume and the buy and sell counts of the last 30 minutes and hour (`transactions.m30`, `transactions.h1`). |

A pool that the API no longer returns on two tries in a row counts as vanished (−100%). The collector stays under the public rate limit (one request every few seconds, with back-off on HTTP 429).

## How Solana is used

The subject of the study is Solana itself: every pool is a Solana program account (Pump.fun bonding curves, PumpSwap, Meteora and Raydium pools) and every token is a Solana SPL or Token-2022 mint. The launchpad breakdown is the set of Solana programs that created the pools. [`docs/pools.csv`](https://fogvale.github.io/launch-survival/pools.csv) lists every pool address and token mint with its checks, so any number on the page can be traced to accounts on a Solana explorer.

## Method and limits

- **Still trading** means CoinGecko counted at least one buy or sell in the 30 minutes before the check. A quiet pool can come back later. Checks made in the first hours of the window, before the collector stored these counts, are left out of this metric (they still count for liquidity and price). Shares come with 95% Wilson intervals, and groups with fewer than 20 checks are shown as "too few".
- **Liquidity** is what the API reports. Some pools report odd values (for example near-zero reserves next to high volume), which is why trading activity, not liquidity, is the main survival metric.
- The **first price** is the price when we first saw the pool, usually within a few minutes of creation, not the very first trade.
- One token can have several pools (for example a Pump.fun bonding curve and, after it graduates, a PumpSwap pool). Each pool is counted on its own.
- The window is the time the collector ran, shown on the page: one stretch of about a day and a half, not all of Solana's history. The collector was paused for about five minutes at 15:52 UTC on 14 December. Results on the page are preliminary until the window closes.
- **Coverage:** five pages of `new_pools` (100 pools) every 90 seconds is above the launch rate we saw, but it is a sample of what the feed listed, not a census. Until 16:30 UTC on 14 December the collector read three pages (60 pools), and some 90-second cycles hit that cap, so launches in those busy minutes are under-counted. "Launchpad" is the DEX that CoinGecko reports for the pool.
- A pool that is present but has no price is left out of the price figures instead of counting as −100%.

## Run it yourself

```bash
python -m survival.collect survival.db 90      # record new pools and run the checks (leave running)
python -m survival.report survival.db docs/data.json
python -m http.server 8000 --directory docs     # open http://localhost:8000
python -m unittest discover -s tests -t .       # tests
```

Python 3.10+ with the standard library only. `publish.sh` regenerates `docs/data.json` and pushes it on a timer, which is how the live page stays current.

## Files

- `survival/collect.py`: collector (CoinGecko onchain API → SQLite).
- `survival/report.py`: metrics → `docs/data.json`, and every pool with its checks → `docs/pools.csv`.
- `docs/`: the static dashboard (GitHub Pages).
- `tests/test_report.py`: metric tests.

Not financial advice. MIT licence.
