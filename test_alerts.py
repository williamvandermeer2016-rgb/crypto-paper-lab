"""Tests: scanfouten -> Telegram (max 1x per 6 uur per soort) en lichte koersupdate."""
import json, sqlite3, unittest
from unittest import mock
import bot, render_app as ra


class Alerts(unittest.TestCase):
    def test_once_per_6h_per_kind(self):
        db = sqlite3.connect(':memory:'); bot.init(db); sent = []
        with mock.patch.object(ra, 'send', lambda m: sent.append(m) or True), mock.patch.object(ra, 'save', lambda d: None):
            ra.alert_errors(db, ['ETF: time-out', 'Koersen: HTTP 429'], 1000)
            ra.alert_errors(db, ['ETF: time-out'], 1000 + 3600)              # binnen 6 uur: stil
            ra.alert_errors(db, ['ETF: weer time-out'], 1000 + 7 * 3600)    # daarna: opnieuw
        self.assertEqual(len(sent), 3); self.assertIn('scanfout bij ETF', sent[0])


class Prices(unittest.TestCase):
    def test_refresh_updates_held_and_benchmark_coins(self):
        db = sqlite3.connect(':memory:'); bot.init(db)
        db.execute("INSERT INTO positions VALUES('Turtle 20/10 (19 munten)','DOGE',10,1,10,0,1e18,0)")
        with mock.patch.object(bot, 'public', lambda m: {}), mock.patch.object(bot, 'universe', lambda p, t, h=(): ([], {})), \
             mock.patch.object(bot, 'live_prices', lambda fb: {c: 2.0 for c in fb}):
            bot.refresh_prices(db)
        prices = json.loads(db.execute("SELECT value FROM state WHERE key='prices'").fetchone()[0])
        self.assertEqual(set(prices), set(bot.COINS) | {'DOGE'})





class Gap(unittest.TestCase):
    def test_gap_alert(self):
        db = sqlite3.connect(':memory:'); bot.init(db); sent = []
        with mock.patch.object(ra, 'send', lambda m: sent.append(m) or True):
            self.assertIsNone(ra.check_gap(db, 1_000_000))            # eerste scan
            self.assertIsNone(ra.check_gap(db, 1_000_300))            # 5 min later: normaal
            msg = ra.check_gap(db, 1_000_300 + 3 * 3600)              # 3 uur gat
        self.assertEqual(len(sent), 1); self.assertIn('3u00m', msg)
if __name__ == '__main__': unittest.main()
