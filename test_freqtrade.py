import unittest
import bot, orb, tiktok_strategies as tik, freqtrade_strategies as ft

T0 = 1_700_000_100 // 3600 * 3600  # rond uur


def candles(closes, step=300, vol=10):
    out = []; prev = closes[0]
    for i, c in enumerate(closes):
        o = prev; out.append([T0 + i * step, o, max(o, c) * 1.001, min(o, c) * .999, c, vol]); prev = c
    return out


class TestFreqtrade(unittest.TestCase):
    def test_registry_backtest_only(self):
        self.assertTrue(set(ft.NAMES) <= set(tik.NAMES))
        self.assertTrue(set(ft.NAMES) <= tik.BACKTEST_ONLY)
        self.assertTrue(set(ft.NAMES).isdisjoint(bot.BOTS))          # niet live
        self.assertEqual(set(ft.NAMES), set(ft.SOURCE))

    def test_indicators_in_range(self):
        a = candles([100 + (i % 7) - (i % 3) for i in range(200)])
        self.assertTrue(0 <= ft.mfi(a) <= 100)
        self.assertTrue(0 <= ft.stoch_slowk(a) <= 100)
        k, d = ft.stoch_fast(a); self.assertTrue(0 <= k <= 100 and 0 <= d <= 100)
        self.assertTrue(ft.hammer([0, 10, 10.05, 8, 10, 1]))
        self.assertFalse(ft.hammer([0, 8, 10, 7.9, 10, 1]))

    def test_strategy001_cross(self):
        closes = [100 - i * .05 for i in range(150)] + [92.5 + i * .25 for i in range(40)]
        a = candles(closes); hits = []
        for n in range(150, len(a) + 1):
            w = a[:n]; ts = w[-1][0] + 300
            if tik.setup('FT Strategy001', w, ts): hits.append(n)
        self.assertTrue(hits, 'EMA20/50-kruising moet een signaal geven')
        self.assertLessEqual(len(hits), 2, 'alleen op de kruising zelf')

    def test_bandtastic_drop(self):
        closes = [100 + (i % 2) * .1 for i in range(400)] + [97, 95]
        a = candles(closes); ts = a[-1][0] + 300
        # laatste 15m-candle moet net gesloten zijn
        while ts % 900: a = a[:-1]; ts = a[-1][0] + 300
        s = tik.setup('FT Bandtastic', a, ts)
        self.assertIsNotNone(s); self.assertLess(s[0], a[-1][4])

    def test_hlhb_only_on_hour_close(self):
        a = candles([100 + i * .01 for i in range(700)])
        ts = a[-1][0] + 300
        if ts % 3600 == 0: a = a[:-1]; ts -= 300
        self.assertIsNone(tik.setup('FT HLHB', a, ts))


if __name__ == '__main__':
    unittest.main()
