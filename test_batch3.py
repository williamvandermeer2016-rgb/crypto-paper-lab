import unittest, random
from datetime import datetime
import bot, batch3_strategies as b3, tiktok_strategies as tik


def candles(t_end, closes, spread=.4):
    """5m-candles die eindigen op t_end (start laatste candle = t_end-300), uit een lijst closes."""
    n = len(closes); out = []; o = closes[0]
    for i, c in enumerate(closes):
        out.append([t_end - (n - i) * 300, o, max(o, c) + spread, min(o, c) - spread, c, 10.0]); o = c
    return out


class TestBatch3(unittest.TestCase):
    def test_registry(self):
        self.assertEqual(len(b3.NAMES), 11)
        self.assertTrue(set(b3.NAMES) <= set(tik.NAMES))
        self.assertTrue(set(b3.NAMES) <= tik.BACKTEST_ONLY)
        self.assertTrue(set(b3.NAMES).isdisjoint(bot.BOTS))      # niet live

    def test_random_no_crash_and_valid(self):
        random.seed(1)
        t0 = int(datetime(2026, 11, 3, 0, 0, tzinfo=b3.NY).timestamp())
        price = 100.0; a = []
        for i in range(2000):
            o = price; price = max(1, price + random.gauss(0, .6)); c = price
            a.append([t0 + i * 300, o, max(o, c) + random.random() * .5, min(o, c) - random.random() * .5, c, random.random() * 5 + 1])
        hits = {n: 0 for n in b3.NAMES}
        for k in range(720, len(a)):
            ts = a[k - 1][0] + 300; w = a[k - 720:k]
            for n in b3.NAMES:
                s = tik.setup(n, w, ts)
                if s:
                    stop, target = s; p = w[-1][4]
                    self.assertTrue(0 < stop < p); self.assertTrue(target is None or target > p)
                    hits[n] += 1
        print('\nsignalen op random walk:', hits)

    def test_hammer(self):
        t = 1_800_000_000 // 300 * 300
        closes = [120 - i * .8 for i in range(140)]
        a = candles(t, closes)
        low = a[-1][4]
        a[-1] = [a[-1][0], low + .2, low + .4, low - 4, low + .3, 10]            # hamer
        a.append([a[-1][0] + 300, low + .3, low + 1.5, low + .2, low + 1.4, 10])  # bevestiging
        s = tik.setup('Hammer Reversal', a, a[-1][0] + 300)
        self.assertIsNotNone(s)
        self.assertLess(s[0], low - 4)

    def test_double_bottom(self):
        t = 1_800_000_000 // 300 * 300
        base = [110 - i * .2 for i in range(100)]
        shape = [90, 88, 86, 84, 82, 80, 82, 84, 86, 88, 90, 88, 86, 84, 82, 80.1, 82, 84, 86, 88, 90.6]
        a = candles(t, base + shape, spread=.2)
        s = tik.setup('Double Bottom', a, a[-1][0] + 300)
        self.assertIsNotNone(s)


if __name__ == '__main__':
    unittest.main()
