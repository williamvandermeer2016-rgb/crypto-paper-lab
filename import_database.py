"""Run locally, after stopping local bots, to import a verified existing database into empty cloud storage."""
import sqlite3,getpass,sys
from pathlib import Path
import psycopg
p=Path(sys.argv[1] if len(sys.argv)>1 else 'paper.sqlite')
if not p.is_file(): raise SystemExit('Database niet gevonden; niets geïmporteerd.')
with sqlite3.connect(p) as db:
    if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok': raise SystemExit('Database beschadigd')
    db.execute('SELECT count(*) FROM accounts'); payload=db.serialize()
url=getpass.getpass('Externe PostgreSQL URL (onzichtbaar): ')
try:
    with psycopg.connect(url,connect_timeout=15) as conn:
        conn.execute('CREATE TABLE IF NOT EXISTS paper_snapshot (id integer PRIMARY KEY, payload bytea NOT NULL)')
        conn.execute('INSERT INTO paper_snapshot VALUES(1,%s)',(payload,))
except Exception as e: raise SystemExit('Import niet gelukt: '+type(e).__name__+' (bestaande cloudstand wordt niet overschreven)')
print('Database geïmporteerd. Start de lokale bot niet opnieuw naast de cloudversie.')
