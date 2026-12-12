import sqlite3, unittest
import bot, trend_live

D = 86400; T0 = 1_700_000_000 // D * D


def days(closes):
    out = []; prev = closes[0]
    for i, c in enumerate(closes):
        out.append([T0 + i * D, prev, max(prev, c) * 1.005, min(prev, c) * .995, c, 100]); prev = c
    return out


class TestTrendLive(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:'); bot.init(self.db)
        self._lp = bot.live_prices; bot.live_prices = lambda fb: dict(fb)

    def tearDown(self): bot.live_prices = self._lp

    def test_registered_live(self):
        for n in trend_live.NAMES:
            self.assertIn(n, bot.BOTS)
            self.assertIsNotNone(self.db.execute('SELECT 1 FROM accounts WHERE bot=?', (n,)).fetchone())

    def test_entry_once_per_day_then_exit(self):
        flat = [100 + (i % 3) * .2 for i in range(200)]
        a = days(flat + [104])                               # uitbraak boven 20-daags high, boven EMA's
        now = a[-1][0] + D + 3600
        trend_live.live_scan(self.db, now, {'BTC': a})
        pos = dict(self.db.execute("SELECT bot, coin FROM positions").fetchall())
        self.assertEqual(pos.get('Turtle Donchian Dag'), 'BTC')
        n = self.db.execute('SELECT COUNT(*) FROM trades').fetchone()[0]
        trend_live.live_scan(self.db, now + 3600, {'BTC': a})   # zelfde dag: niets nieuws
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM trades').fetchone()[0], n)
        # risico ~1% van 1000
        _, c, q, e, cost, stop, target, _ = self.db.execute("SELECT * FROM positions WHERE bot='Turtle Donchian Dag'").fetchone()
        self.assertAlmostEqual(q * (e - stop), 10, delta=2.5)
        # koers zakt onder de stop -> verkocht
        b = days(flat + [104, 90])
        trend_live.live_scan(self.db, b[-1][0] + D + 3600, {'BTC': b})
        self.assertIsNone(self.db.execute("SELECT 1 FROM positions WHERE bot='Turtle Donchian Dag'").fetchone())
        self.assertEqual(self.db.execute("SELECT reason FROM trades WHERE bot='Turtle Donchian Dag' AND side='SELL'").fetchone()[0], 'stop')


if __name__ == '__main__':
    unittest.main()
