import sqlite3, unittest
import bot, etf_live

D = 86400; T0 = 1_600_000_000 // D * D


def days(closes):
    out = []; prev = closes[0]
    for i, c in enumerate(closes):
        out.append([T0 + i * D, prev, max(prev, c) * 1.004, min(prev, c) * .996, c, 1e6]); prev = c
    return out


class TestEtfLive(unittest.TestCase):
    def setUp(self): self.db = sqlite3.connect(':memory:'); bot.init(self.db)

    def test_registered(self):
        for n in etf_live.NAMES: self.assertIn(n, bot.BOTS)

    def test_golden_cross_entry_and_exit(self):
        down = [100 - i * .1 for i in range(260)]; up = [74 + i * .4 for i in range(80)]
        series = down + up
        spy = days([100 + i * .2 for i in range(len(series))])              # SPY stijgt: filter open
        # zoek de dag waarop SMA50 boven SMA200 kruist en draai de scan op precies die dag
        import strategy_grid as G
        I = G.Ind(days(series)); s50, s200 = I.sma(50), I.sma(200)
        k = next(i for i in range(201, len(series)) if s50[i - 1] <= s200[i - 1] and s50[i] > s200[i])
        data = {'XLK': days(series[:k + 1]), 'SPY': spy[:k + 1]}
        etf_live.live_scan(self.db, T0 + (k + 1) * D, data)
        pos = self.db.execute("SELECT coin, stop, entry FROM positions WHERE bot='ETF SMA50/200 + S&P-filter'").fetchall()
        self.assertEqual([p[0] for p in pos], ['ETF-XLK'])
        self.assertLess(pos[0][1], pos[0][2])
        # zelfde dag nog eens: niets nieuws
        n = self.db.execute('SELECT COUNT(*) FROM trades').fetchone()[0]
        etf_live.live_scan(self.db, T0 + (k + 1) * D, data)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM trades').fetchone()[0], n)
        # crash onder de stop -> verkocht
        crash = series[:k + 1] + [series[k] * .8]
        etf_live.live_scan(self.db, T0 + (k + 2) * D, {'XLK': days(crash), 'SPY': spy[:k + 2]})
        self.assertIsNone(self.db.execute("SELECT 1 FROM positions WHERE bot='ETF SMA50/200 + S&P-filter'").fetchone())

    def test_spy_filter_blocks(self):
        down = [100 - i * .1 for i in range(260)]; up = [74 + i * .4 for i in range(80)]; series = down + up
        import strategy_grid as G
        I = G.Ind(days(series)); s50, s200 = I.sma(50), I.sma(200)
        k = next(i for i in range(201, len(series)) if s50[i - 1] <= s200[i - 1] and s50[i] > s200[i])
        spy_down = days([200 - i * .2 for i in range(k + 1)])
        etf_live.live_scan(self.db, T0 + (k + 1) * D, {'XLK': days(series[:k + 1]), 'SPY': spy_down})
        self.assertIsNone(self.db.execute("SELECT 1 FROM positions WHERE bot='ETF SMA50/200 + S&P-filter'").fetchone())


if __name__ == '__main__':
    unittest.main()
