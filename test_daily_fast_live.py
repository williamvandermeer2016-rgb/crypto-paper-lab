"""Tests voor daily_live (langzame strategieen) en fast_live (Soup 8AM IFVG SHORT op 1m)."""
import sqlite3, unittest
from datetime import datetime
from unittest import mock
import bot, daily_live as dl, fast_live as fl, tiktok_strategies as tik

D = 86400


def series(n, f):                       # dagcandles [t,o,h,l,c,v], dag i heeft slot f(i)
    return [[i * D, f(i - 1) if i else f(0), f(i) * 1.01, f(i) * .99, f(i), 1] for i in range(n)]


class DailyLive(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:'); bot.init(self.db)
        self.p = mock.patch.object(bot, 'live_prices', lambda fb: fb); self.p.start()

    def tearDown(self): self.p.stop()

    def test_turtle_buys_breakout_once_per_day_and_sells(self):
        flat = series(300, lambda i: 100.0)
        brk = series(300, lambda i: 100.0 if i < 299 else 110.0)        # uitbraak op de laatste dag
        data = {'BTC': flat, 'ETH': brk}; now = 300 * D + 600
        dl.live_scan(self.db, now, data)
        pos = [r[0] for r in self.db.execute("SELECT coin FROM positions WHERE bot='Turtle 20/10 (19 munten)'")]
        self.assertEqual(pos, ['ETH'])
        dl.live_scan(self.db, now + 3600, data)                            # zelfde dag: niets nieuws
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM trades WHERE bot='Turtle 20/10 (19 munten)'").fetchone()[0], 1)
        drop = brk + [[300 * D, 110, 111, 80, 80, 1]]                      # volgende dag: slot onder 10-daags laagste
        dl.live_scan(self.db, now + D, {'BTC': flat + [[300 * D, 100, 101, 99, 100, 1]], 'ETH': drop})
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM positions WHERE bot='Turtle 20/10 (19 munten)'").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT side FROM trades WHERE bot='Turtle 20/10 (19 munten)' ORDER BY id DESC").fetchone()[0], 'SELL')

    def test_top5_needs_btc_uptrend(self):
        n = 301 if (301 - 1) % 7 == 0 else 301 + (7 - (300 % 7))           # laatste dag = rebalance-dag (day_i % 7 == 0)
        up = lambda k: (lambda i: 100 * (1 + k / 1000) ** i)
        data = {c: series(n, up(k)) for k, c in enumerate(['BTC', 'ETH', 'SOL', 'XRP', 'LINK', 'ADA', 'DOT'], 1)}
        now = n * D + 600
        dl.live_scan(self.db, now, data)
        held = {r[0] for r in self.db.execute("SELECT coin FROM positions WHERE bot='Top-5 momentum + BTC'")}
        self.assertEqual(held, {'DOT', 'ADA', 'LINK', 'XRP', 'SOL'})          # 5 sterkste stijgers
        db2 = sqlite3.connect(':memory:'); bot.init(db2)
        data['BTC'] = series(n, lambda i: 100 * .999 ** i)                  # BTC daalt: niets kopen
        dl.live_scan(db2, now, data)
        self.assertEqual(db2.execute("SELECT COUNT(*) FROM positions WHERE bot='Top-5 momentum + BTC'").fetchone()[0], 0)


class FastLive(unittest.TestCase):
    def test_window_and_catchup(self):
        db = sqlite3.connect(':memory:'); bot.init(db)
        day = datetime(2026, 12, 17, 10, 0, tzinfo=tik.NY); now = int(day.timestamp())
        data = {c: [[now - 720 * 60 + i * 60, 1, 1, 1, 1, 1] for i in range(720)] for c in bot.COINS}
        seen = []
        with mock.patch.object(tik, 'cycle', lambda db, d, t, names, *a: seen.append(t)):
            fl.live_scan(db, now, data)
        self.assertEqual(seen, list(range(now - 300, now + 1, 60)))       # elke minuut, vanaf 5 min terug
        db.execute("INSERT OR REPLACE INTO state VALUES('last_Soup 8AM IFVG SHORT',?)", (str(now - 120),)); seen.clear()
        with mock.patch.object(tik, 'cycle', lambda db, d, t, names, *a: seen.append(t)):
            fl.live_scan(db, now, data)
        self.assertEqual(seen, [now - 60, now])                             # alleen gemiste minuten
        night = int(datetime(2026, 12, 17, 20, 0, tzinfo=tik.NY).timestamp())
        self.assertFalse(fl.active(db, night))                              # buiten venster, geen positie
        self.assertTrue(fl.active(db, now))


if __name__ == '__main__': unittest.main()


class Opgeruimd(unittest.TestCase):
    def test_default_live_set(self):
        import importlib, os
        os.environ.pop('LIVE_INTRADAY', None); b = importlib.reload(bot)
        self.assertNotIn('MultiFactor', b.BOTS); self.assertNotIn('TradeWithPat ORB', b.BOTS)
        for n in ['Turtle 20/10 (19 munten)', 'Top-5 momentum + BTC', 'Soup 8AM IFVG SHORT', 'Turtle Donchian Dag']: self.assertIn(n, b.BOTS)
