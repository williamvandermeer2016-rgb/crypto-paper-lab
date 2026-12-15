"""Test van de dagelijkse Telegram-backup (Render-modus), zonder echte database of Telegram."""
import gzip, sqlite3, unittest
from datetime import datetime
from unittest import mock
import render_app as ra, telegram_link, bot


class Backup(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:'); bot.init(self.db); self.sent = []
        class Keep:  # load() geeft steeds dezelfde db terug; closing() mag hem niet sluiten
            def __init__(s, db): s.db = db
            def __getattr__(s, k): return getattr(s.db, k)
            def close(s): pass
        self.p = [mock.patch.object(ra, 'load', lambda: Keep(self.db)), mock.patch.object(ra, 'save', lambda db: None),
                  mock.patch.object(ra, 'LOCAL', False),
                  mock.patch.object(telegram_link, 'send_document', lambda n, d, c='': self.sent.append((n, d)) or True)]
        for x in self.p: x.start()

    def tearDown(self):
        for x in self.p: x.stop()

    def test_once_per_day_after_3(self):
        t = lambda h, d=16: datetime(2026, 12, d, h, 0, tzinfo=ra.NL)
        self.assertFalse(ra.daily_backup(t(2)))                  # voor 03:00: niets
        self.assertTrue(ra.daily_backup(t(4)))                   # eerste keer: verstuurd
        self.assertFalse(ra.daily_backup(t(10)))                 # zelfde dag: niet opnieuw
        self.assertTrue(ra.daily_backup(t(4, 17)))               # volgende dag: weer
        self.assertEqual(len(self.sent), 2)
        name, data = self.sent[0]
        self.assertEqual(name, 'paper_20261216.sqlite.gz')
        restored = sqlite3.connect(':memory:'); restored.deserialize(gzip.decompress(data))
        self.assertEqual(restored.execute('SELECT COUNT(*) FROM accounts').fetchone()[0],
                         self.db.execute('SELECT COUNT(*) FROM accounts').fetchone()[0])

    def test_local_mode_skips(self):
        with mock.patch.object(ra, 'LOCAL', True):
            self.assertFalse(ra.daily_backup(datetime(2026, 12, 16, 5, tzinfo=ra.NL)))
        self.assertEqual(self.sent, [])


if __name__ == '__main__': unittest.main()
