"""Tests voor de BTC-filter-varianten ('<bot> +BTC')."""
import sqlite3, time, unittest
import bot
import bot
bot.BOTS=list(dict.fromkeys(bot.INTRADAY_BOTS+bot.BOTS))   # gearchiveerde intraday-bots testen alsof ze live staan


class BtcFilter(unittest.TestCase):
    def test_names_fee(self):
        self.assertEqual(bot.base_name('Momentum +BTC'), 'Momentum')
        self.assertEqual(bot.fee_for('Momentum +BTC'), bot.FEE)
        for b in bot.BTC_FILTER_LEGACY: self.assertIn(b, bot.INTRADAY_BOTS); self.assertIn(b, bot.LEGACY_ALL)

    def test_uptrend(self):
        up = [[i, 0, 0, 0, 100 + i, 1] for i in range(220)]
        down = [[i, 0, 0, 0, 400 - i, 1] for i in range(220)]
        self.assertTrue(bot.btc_uptrend(up)); self.assertFalse(bot.btc_uptrend(down)); self.assertFalse(bot.btc_uptrend(up[:50]))

    def run_cycles(self, btc_up):
        db = sqlite3.connect(':memory:'); bot.init(db)
        ts = int(time.time()) // 900 * 900; data = bot.synthetic(ts)
        orig = bot.btc_uptrend; bot.btc_uptrend = lambda h: btc_up
        try:
            for k in range(40, 0, -1):
                t = ts - k * 900
                bot.cycle(db, {c: ([r for r in a if r[0] + 900 <= t], [r for r in h if r[0] + 3600 <= t]) for c, (a, h) in data.items()}, t)
        finally: bot.btc_uptrend = orig
        return db

    def test_blocks_when_btc_down(self):
        db = self.run_cycles(False)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM trades WHERE bot LIKE '% +BTC'").fetchone()[0], 0)
        self.assertGreater(db.execute("SELECT COUNT(*) FROM research_signals WHERE status='btc_filter'").fetchone()[0], 0)
        self.assertGreater(db.execute("SELECT COUNT(*) FROM trades WHERE bot='Trend'").fetchone()[0], 0)   # origineel handelt wel

    def test_same_as_original_when_btc_up(self):
        db = self.run_cycles(True)
        n = dict(db.execute("SELECT bot, COUNT(*) FROM trades WHERE side='BUY' GROUP BY bot"))
        self.assertEqual(n.get('Trend +BTC', 0), n.get('Trend', 0))
        self.assertGreater(n.get('Trend +BTC', 0), 0)


if __name__ == '__main__': unittest.main()
