"""Test van de Render/PostgreSQL-opslag. Draait alleen als TEST_PG_URL is gezet (echte PostgreSQL)."""
import os, sqlite3, unittest, importlib, time, gzip
URL = os.getenv('TEST_PG_URL')


@unittest.skipUnless(URL, 'TEST_PG_URL niet gezet')
class RenderStorage(unittest.TestCase):
    def setUp(self):
        os.environ['DATABASE_URL'] = URL; os.environ.pop('DB_PATH', None); os.environ['ALLOW_NEW_PAPER_ACCOUNT'] = 'yes'
        import psycopg
        with psycopg.connect(URL) as p: p.execute('DROP TABLE IF EXISTS paper_snapshot')
        import render_app; self.ra = importlib.reload(render_app); self.ra.dbpath.unlink(missing_ok=True)
        import bot; self.bot = bot

    def pg_payload(self):
        import psycopg
        with psycopg.connect(URL) as p:
            r = p.execute('SELECT payload FROM paper_snapshot WHERE id=1').fetchone()
        return bytes(r[0]) if r else None

    def test_throttled_compressed_and_restored(self):
        ra = self.ra
        db = ra.load(); self.bot.init(db); ra.save(db); db.close()
        self.assertIsNone(self.pg_payload())                       # net geladen: nog niet terugschrijven
        ra._last_push -= ra.PG_PUSH_SECONDS + 1
        db = ra.load(); db.execute("INSERT OR REPLACE INTO state VALUES('x','1')"); ra.save(db); db.close()
        p = self.pg_payload(); self.assertEqual(p[:2], b'\x1f\x8b')  # gecomprimeerd opgeslagen
        db = ra.load(); db.execute("INSERT OR REPLACE INTO state VALUES('x','2')"); ra.save(db); db.close()
        # binnen 30 min: niet opnieuw naar PG, maar lokaal wel bewaard
        self.assertEqual(sqlite3.connect(ra.dbpath).execute("SELECT value FROM state WHERE key='x'").fetchone()[0], '2')
        self.assertEqual(self.pg_payload(), p)
        ra.push_pg(force=True)                                        # afsluiten: geforceerd
        # nieuwe start (proces herstart): stand komt terug uit PG
        ra.dbpath.unlink(); ra = importlib.reload(ra)
        db = ra.load(); self.assertEqual(db.execute("SELECT value FROM state WHERE key='x'").fetchone()[0], '2')

    def test_reads_old_uncompressed_snapshot(self):
        src = sqlite3.connect(':memory:'); self.bot.init(src); src.execute("INSERT OR REPLACE INTO state VALUES('oud','ja')"); src.commit()
        import psycopg
        with psycopg.connect(URL) as p:
            p.execute('CREATE TABLE paper_snapshot (id integer PRIMARY KEY, payload bytea NOT NULL)')
            p.execute('INSERT INTO paper_snapshot VALUES(1,%s)', (src.serialize(),))
        db = self.ra.load(); self.assertEqual(db.execute("SELECT value FROM state WHERE key='oud'").fetchone()[0], 'ja')

    def test_pg_down_keeps_local(self):
        ra = self.ra; db = ra.load(); self.bot.init(db); db.close()
        os.environ['DATABASE_URL'] = 'postgresql://x@127.0.0.1:1/none'; ra._last_push = 0
        db = ra.load(); db.execute("INSERT OR REPLACE INTO state VALUES('y','1')"); ra.save(db); db.close()   # geen exception
        self.assertEqual(sqlite3.connect(ra.dbpath).execute("SELECT value FROM state WHERE key='y'").fetchone()[0], '1')
        os.environ['DATABASE_URL'] = URL

    def test_website_reads_compressed_snapshot(self):
        ra = self.ra
        db = ra.load(); self.bot.init(db); db.close(); ra.push_pg(force=True)
        self.assertEqual(self.pg_payload()[:2], b'\x1f\x8b')
        data = ra.read_snapshot(); self.assertIsNotNone(data)            # werkkopie
        ra._pg_loaded = False; data = ra.read_snapshot(); self.assertIsNotNone(data)   # direct uit PostgreSQL (gzip)
        data, err = ra.snapshot(); self.assertIsNone(err)


if __name__ == '__main__': unittest.main()
