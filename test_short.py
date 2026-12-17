"""Tests voor de SHORT-varianten (gespiegelde strategieën, alleen papier)."""
import sqlite3, unittest
from datetime import datetime
import bot, orb, tiktok_strategies as tik
import bot
bot.BOTS=list(dict.fromkeys(bot.INTRADAY_BOTS+bot.BOTS))   # gearchiveerde intraday-bots testen alsof ze live staan


def long_fixture():
    # zelfde opzet als test_orb: ORB-uitbraak omhoog met retest, verre weerstand op 120
    s = int(datetime(2026, 12, 7, 9, 30, tzinfo=orb.NY).timestamp())
    a = [[s + i * 300, 95, 96, 94, 95, 1] for i in range(-300, 0)]
    a[-15] = [a[-15][0], 95, 120, 94, 95, 1]; a[-21][2] = 120
    a += [[s, 98, 100, 97, 99, 1], [s + 300, 99, 100, 96, 98, 1], [s + 600, 98, 100, 97, 99, 1],
          [s + 900, 99, 104, 99, 103, 1], [s + 1200, 103, 105, 102, 104, 1], [s + 1500, 100.2, 102, 99.9, 101.5, 1]]
    return a, s + 1800


def mirror(rows, K=101.5 * 101.5):
    return [[r[0], K / r[1], K / r[3], K / r[2], K / r[4], r[5]] for r in rows]


class Short(unittest.TestCase):
    def test_registry(self):
        self.assertIn('TradeWithPat ORB SHORT', bot.INTRADAY_BOTS)        # gearchiveerd (alleen live met LIVE_INTRADAY=1)
        for n in ('TJR Liquidity SHORT', 'TJR NY Open SHORT'):
            self.assertIn(n, tik.NAMES); self.assertNotIn(n, bot.BOTS)    # 1m: alleen backtest, net als long
        self.assertIn('Soup 8AM IFVG SHORT', bot.BOTS)                      # uitzondering: live via fast_live (dec 2026)
        self.assertFalse(any('SHORT' in n for n in bot.LOW_FEE_TIK))

    def test_mirror_gives_breakdown_short(self):
        a, t = long_fixture()
        self.assertIsNotNone(orb.setup(a, t)[2])                         # long-ORB triggert op origineel
        down = mirror(a)                                                  # spiegelbeeld = uitbraak omlaag
        self.assertIsNone(orb.setup(down, t)[2])                         # long-regels zien hier niets
        s = tik.setup('TradeWithPat ORB SHORT', down, t)
        self.assertIsNotNone(s); stop, target = s; p = down[-1][4]
        self.assertGreater(stop, p); self.assertLess(target, p)
        self.assertIsNone(tik.setup('TradeWithPat ORB SHORT', a, t))      # en op de stijgende grafiek geen short

    def test_accounting(self):
        db = sqlite3.connect(':memory:'); bot.init(db); b = 'TradeWithPat ORB SHORT'
        bot.short(db, b, 'BTC', 100, 100, 105, 90, 0)
        self.assertAlmostEqual(bot.equity(db, b, {'BTC': 100 * (1 - bot.SLIP)}), 1000 - 100 * bot.FEE / (1 + bot.FEE), places=6)
        self.assertGreater(bot.equity(db, b, {'BTC': 90}), bot.equity(db, b, {'BTC': 110}))   # daling = winst
        _, c, q, e, cost, *_ = db.execute('SELECT * FROM positions').fetchone()
        bot.cover(db, b, c, q, e, cost, 90, 0, 8 * 3600, 'target')
        pnl = db.execute("SELECT pnl FROM trades WHERE side='COVER'").fetchone()[0]
        qty = 100 / (100 * (1 - bot.SLIP) * (1 + bot.FEE)); entry = 100 * (1 - bot.SLIP); exit_ = 90 * (1 + bot.SLIP)
        expected = qty * (entry - exit_) - qty * exit_ * bot.FEE - qty * entry * bot.FUNDING_8H - 100 * bot.FEE / (1 + bot.FEE)
        self.assertAlmostEqual(pnl, expected, places=6); self.assertGreater(pnl, 8)
        self.assertEqual(db.execute('SELECT COUNT(*) FROM positions').fetchone()[0], 0)
        self.assertAlmostEqual(bot.equity(db, b, {}), 1000 + pnl, places=6)

    def test_cycle_opens_and_stops(self):
        db = sqlite3.connect(':memory:'); bot.init(db); b = 'TradeWithPat ORB SHORT'
        a, t = long_fixture(); down = mirror(a); px = down[-1][4]
        tik.cycle(db, {'BTC': down}, t, [b], {'BTC': px})
        pos = db.execute('SELECT qty,stop,target FROM positions WHERE bot=?', (b,)).fetchone()
        self.assertIsNotNone(pos); self.assertLess(pos[0], 0); self.assertGreater(pos[1], px); self.assertLess(pos[2], px)
        self.assertEqual(db.execute("SELECT side FROM trades").fetchone()[0], 'SHORT')
        down.append([t, px, pos[1] * 1.01, px * .999, px, 1])                # koers schiet omhoog door de stop
        tik.cycle(db, {'BTC': down}, t + 300, [b], {'BTC': px})
        side, reason, pnl = db.execute("SELECT side,reason,pnl FROM trades WHERE side='COVER'").fetchone()
        self.assertEqual(reason, 'stop'); self.assertLess(pnl, 0)
        n, _ = db.execute("SELECT COUNT(*),0 FROM trades WHERE bot=? AND side IN ('SELL','COVER')", (b,)).fetchone(); self.assertEqual(n, 1)


if __name__ == '__main__': unittest.main()


class FitzShort(unittest.TestCase):
    def test_8am_breakdown(self):
        import batch5_strategies as b5
        t0 = int(datetime(2026, 11, 2, 0, 0, tzinfo=b5.NY).timestamp()); bo = int(datetime(2026, 11, 3, 8, 40, tzinfo=b5.NY).timestamp())
        a = []
        for i in range(576):                                     # vlak rond 100, om 8:40 NY een daling onder de range
            t = t0 + i * 300; o = 100.0; c = 99.8 if t == bo else 100.0
            if t > bo: o = c = 99.7
            a.append([t, o, max(o, c) + .05, min(o, c) - .05, c, 1])
        k = next(i for i, r in enumerate(a) if r[0] == bo) + 1
        s = tik.setup('Fitz 8AM ORB SHORT', a[:k], bo + 300)
        self.assertIsNotNone(s); self.assertGreater(s[0], a[k - 1][4])
        self.assertIsNone(tik.setup('Fitz 8AM ORB', a[:k], bo + 300))   # long ziet niets
