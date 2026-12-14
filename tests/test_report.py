import sqlite3
import unittest

from survival.collect import SCHEMA
from survival.report import build


def db_with(pools, checks):
    db = sqlite3.connect(":memory:")
    db.executescript(SCHEMA)
    db.executemany("insert into pools values(?,?,?,?,?,?,?,?,?,?)", pools)
    db.executemany("insert into checks values(?,?,?,?,?,?,?)", checks)
    return db


def pool(addr, dex="pump-fun", price0=1.0, liq0=2000.0):
    return (addr, "t" + addr, addr, dex, "2026-12-14T14:00:00Z", "2026-12-14T14:01:00Z", liq0, price0, 10000.0, 3)


class ReportTest(unittest.TestCase):
    def test_trading_vanished_and_returns(self):
        pools = [pool(f"p{i}") for i in range(4)]
        checks = [
            ("p0", "1h", "x", 5000.0, 2.0, 900.0, 1),   # price moved: trading, up 100%
            ("p1", "1h", "x", 2000.0, 1.0, 50.0, 1),    # same price: no trade detected
            ("p2", "1h", "x", 0.0, None, None, 0),      # vanished: -100%
            ("p3", "1h", "x", 300.0, 0.4, 10.0, 1),     # traded down 60%
            ("p0", "6h", "x", 5000.0, 2.0, 900.0, 1),   # no change since 1h: not trading
            ("p3", "6h", "x", 300.0, 0.4, 25.0, 1),     # volume grew since 1h: trading
        ]
        d = build(db_with(pools, checks))
        h1 = d["horizons"]["1h"]["all"]
        self.assertEqual(h1["n"], 4)
        self.assertEqual(h1["trading_pct"], 50.0)
        self.assertEqual(h1["vanished_pct"], 25.0)
        self.assertEqual(h1["tradable_pct"], 50.0)
        self.assertEqual(h1["holding_pct"], 50.0)
        self.assertEqual(h1["median_return_pct"], -30.0)
        h6 = d["horizons"]["6h"]["all"]
        self.assertEqual((h6["n"], h6["trading_pct"]), (2, 50.0))

    def test_small_launchpads_are_grouped(self):
        pools = [pool("a", dex="rare-dex")] + [pool(f"p{i}") for i in range(20)]
        d = build(db_with(pools, []))
        self.assertIn("other", d["launchpads"])
        self.assertEqual(d["launchpads"]["pump-fun"]["launches"], 20)


if __name__ == "__main__":
    unittest.main()
