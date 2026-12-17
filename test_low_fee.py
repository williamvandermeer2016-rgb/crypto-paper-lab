"""Tests voor de lage-kosten-varianten (0,1%) en de reden-kolom in het rapport."""
import sqlite3, time, unittest
import bot, storage
import bot
bot.BOTS=list(dict.fromkeys(bot.INTRADAY_BOTS+bot.BOTS))   # gearchiveerde intraday-bots testen alsof ze live staan


class LowFee(unittest.TestCase):
    def test_names_and_fee(self):
        self.assertEqual(bot.base_name('Grid 0,1%'), 'Grid')
        self.assertEqual(bot.fee_for('Grid 0,1%'), .001)
        self.assertEqual(bot.fee_for('Grid'), bot.FEE)
        for b in bot.LOW_FEE_LEGACY + bot.LOW_FEE_TIK: self.assertIn(b, bot.INTRADAY_BOTS)

    def test_buy_sell_use_own_fee(self):
        db = sqlite3.connect(':memory:'); bot.init(db)
        for b in ('Grid', 'Grid 0,1%'): bot.buy(db, b, 'BTC', 100, 100, 90, 120, 0)
        fees = dict(db.execute('SELECT bot, fee/(price*qty) FROM trades'))
        self.assertAlmostEqual(fees['Grid'], .004); self.assertAlmostEqual(fees['Grid 0,1%'], .001)

    def test_variant_trades_same_signals(self):
        db = sqlite3.connect(':memory:'); bot.init(db)
        ts = int(time.time()) // 900 * 900; data = bot.synthetic(ts)
        for k in range(40, 0, -1):
            t = ts - k * 900
            bot.cycle(db, {c: ([r for r in a if r[0] + 900 <= t], [r for r in h if r[0] + 3600 <= t]) for c, (a, h) in data.items()}, t)
        n = dict(db.execute("SELECT bot, COUNT(*) FROM trades WHERE side='BUY' GROUP BY bot"))
        self.assertGreater(n.get('Trend 0,1%', 0), 0)          # variant handelt echt
        self.assertGreaterEqual(n.get('Trend 0,1%', 0), n.get('Trend', 0))


class Reason(unittest.TestCase):
    def test_reason_and_alarm(self):
        db = sqlite3.connect(':memory:'); bot.init(db); storage.init(db); now = 10**9
        self.assertEqual(bot.reason(db, 'Grid', now), 'nog geen scan')
        bot.log_signal(db, now - 60, 'Grid', 'BTC', 'no_signal', {})
        bot.log_signal(db, now - 60, 'Grid', 'ETH', 'reward_too_low', {})
        self.assertEqual(bot.reason(db, 'Grid', now), 'winst < kosten (1x)')
        self.assertTrue(bot.reason(db, 'Grid', now + 3 * 3600).startswith('LET OP'))
        bot.log_signal(db, now, 'ETF EMA50/100', '*', 'checked', {})
        self.assertEqual(bot.reason(db, 'ETF EMA50/100', now + 3 * 86400), 'gecontroleerd')   # weekend: geen alarm

    def test_checked_survives_retention(self):
        db = sqlite3.connect(':memory:'); bot.init(db); storage.init(db); now = 10**9
        bot.log_signal(db, now - 3 * 86400, 'ETF EMA50/100', '*', 'checked', {})
        storage.retention(db, now=now, force=True)
        self.assertEqual(db.execute('SELECT COUNT(*) FROM research_signals').fetchone()[0], 1)


if __name__ == '__main__': unittest.main()
