import unittest, random
from datetime import datetime
import bot, batch5_strategies as b5, tiktok_strategies as tik


class TestBatch5(unittest.TestCase):
    def test_registry(self):
        self.assertTrue(set(b5.NAMES) <= set(tik.NAMES))
        self.assertTrue(set(b5.NAMES) <= tik.BACKTEST_ONLY)
        self.assertTrue(set(b5.NAMES).isdisjoint(bot.BOTS))      # niet live

    def day(self, t0, breakout_at):
        """5m-candles vanaf t0; vlak rond 100, met een uitbraak op tijdstip breakout_at."""
        a = []
        for i in range(576):
            t = t0 + i * 300; o = 100.0; c = 100.2 if t == breakout_at else 100.0
            if t > breakout_at: o = c = 100.3
            a.append([t, o, max(o, c) + .05, min(o, c) - .05, c, 1])
        return a

    def signals(self, name, h, m):
        t0 = int(datetime(2026, 11, 2, 0, 0, tzinfo=b5.NY).timestamp())   # dag extra historie
        bo = int(datetime(2026, 11, 3, h, m, tzinfo=b5.NY).timestamp())
        a = self.day(t0, bo)
        hits = [k for k in range(100, len(a)) if tik.setup(name, a[:k], a[k - 1][0] + 300)]
        return [a[k - 1][0] for k in hits], bo

    def test_8am_first_breakout_only(self):
        hits, bo = self.signals('Fitz 8AM ORB', 8, 40)
        self.assertEqual(hits, [bo])                              # precies één signaal, op de uitbraakcandle

    def test_8am_outside_window(self):
        hits, _ = self.signals('Fitz 8AM ORB', 10, 0)                 # na 9:30 NY: niets
        self.assertEqual(hits, [])

    def test_18(self):
        hits, bo = self.signals('Fitz 18:00 ORB', 18, 30)
        self.assertEqual(hits, [bo])

    def test_random_walk_valid(self):
        random.seed(5); t0 = int(datetime(2026, 11, 3, 0, 0, tzinfo=b5.NY).timestamp()); p = 100.0; a = []
        for i in range(2000):
            o = p; p = max(1, p + random.gauss(0, .6))
            a.append([t0 + i * 300, o, max(o, p) + random.random() * .2, min(o, p) - random.random() * .2, p, 1])
        n = 0
        for k in range(720, len(a)):
            for x in b5.NAMES:
                s = tik.setup(x, a[k - 720:k], a[k - 1][0] + 300)
                if s: n += 1; self.assertTrue(0 < s[0] < a[k - 1][4])
        print('\nsignalen op random walk:', n)


if __name__ == '__main__':
    unittest.main()
