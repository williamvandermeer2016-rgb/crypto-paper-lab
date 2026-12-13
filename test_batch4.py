import unittest, random
from datetime import datetime
import bot, batch4_strategies as b4, tiktok_strategies as tik


class TestBatch4(unittest.TestCase):
    def test_registry(self):
        self.assertEqual(len(b4.NAMES), 3)
        self.assertTrue(set(b4.NAMES) <= set(tik.NAMES))
        self.assertTrue(set(b4.NAMES) <= tik.BACKTEST_ONLY)
        self.assertTrue(set(b4.NAMES).isdisjoint(bot.BOTS))      # niet live
        self.assertTrue(b4.FAST <= tik.FAST)

    def walk(self, step, n, seed):
        random.seed(seed); t0 = int(datetime(2026, 11, 3, 0, 0, tzinfo=b4.NY).timestamp())
        price = 100.0; a = []
        for i in range(n):
            o = price; price = max(1, price + random.gauss(0, .15 if step == 60 else .6)); c = price
            a.append([t0 + i * step, o, max(o, c) + random.random() * .2, min(o, c) - random.random() * .2, c, random.random() * 5 + 1])
        return a

    def check(self, names, step, n, seed):
        a = self.walk(step, n, seed); hits = {x: 0 for x in names}
        for k in range(720, len(a)):
            ts = a[k - 1][0] + step; w = a[k - 720:k]
            for x in names:
                s = tik.setup(x, w, ts)
                if s:
                    stop, target = s; p = w[-1][4]
                    self.assertTrue(0 < stop < p); self.assertTrue(target is None or target > p)
                    hits[x] += 1
        print('\nsignalen op random walk:', hits)

    def test_fast_random(self):
        self.check(['Percoco CHoCH FVG', 'TJR NY Open'], 60, 2880, 2)

    def test_rsi_random(self):
        self.check(['RSI Bullish Divergence'], 300, 2000, 3)

    def test_rsi_series(self):
        self.assertAlmostEqual(b4.rsi_series(list(range(1, 40)))[-1], 100.0)
        c = [100 + (i % 2) for i in range(60)]
        self.assertAlmostEqual(b4.rsi_series(c)[-1], bot.rsi(c), places=6)


if __name__ == '__main__':
    unittest.main()
