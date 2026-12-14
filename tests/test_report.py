import sqlite3
import unittest

from survival.collect import MIGRATIONS, SCHEMA
from survival.report import build, wilson


def db_with(pools, checks):
    db = sqlite3.connect(":memory:")
    db.executescript(SCHEMA)
    for m in MIGRATIONS:
        db.execute(m)
    db.executemany("insert into pools values(?,?,?,?,?,?,?,?,?,?)", pools)
    db.executemany("insert into checks values(?,?,?,?,?,?,?,?,?)", checks)
    return db


def pool(addr, dex="pump-fun", price0=1.0, liq0=2000.0):
    return (addr, "t" + addr, addr, dex, "2026-12-14T14:00:00Z", "2026-12-14T14:01:00Z", liq0, price0, 10000.0, 3)


class ReportTest(unittest.TestCase):
    def test_trading_vanished_and_returns(self):
        pools = [pool(f"p{i}") for i in range(5)]
        checks = [
            ("p0", "1h", "x", 5000.0, 2.0, 900.0, 1, 12, 30),   # traded in the last 30 min, up 100%
            ("p1", "1h", "x", 2000.0, 1.0, 50.0, 1, 0, 3),      # no trades in the last 30 min
            ("p2", "1h", "x", 0.0, None, None, 0, 0, 0),        # vanished: not trading, -100%
            ("p3", "1h", "x", 300.0, 0.4, 10.0, 1, 2, 2),       # traded, down 60%
            ("p4", "1h", "x", 800.0, None, 5.0, 1, None, None), # present, no price, no counts: left out
            ("p0", "6h", "x", 5000.0, 2.0, 900.0, 1, 0, 0),
        ]
        d = build(db_with(pools, checks))
        h1 = d["horizons"]["1h"]["all"]
        self.assertEqual((h1["n"], h1["n_trading"]), (5, 4))
        self.assertEqual(h1["trading_pct"], 50.0)
        self.assertEqual(h1["vanished_pct"], 20.0)
        self.assertEqual(h1["tradable_pct"], 40.0)
        self.assertEqual(h1["median_return_pct"], -30.0)
        self.assertEqual(h1["holding_pct"], 50.0)
        self.assertEqual(d["horizons"]["6h"]["all"]["trading_pct"], 0.0)

    def test_wilson(self):
        lo, hi = wilson(8, 10)
        self.assertTrue(40 < lo < 50 and 94 < hi < 97)
        self.assertIsNone(wilson(0, 0))

    def test_small_launchpads_are_grouped(self):
        pools = [pool("a", dex="rare-dex")] + [pool(f"p{i}") for i in range(20)]
        d = build(db_with(pools, []))
        self.assertIn("other", d["launchpads"])
        self.assertEqual(d["launchpads"]["pump-fun"]["launches"], 20)


if __name__ == "__main__":
    unittest.main()
