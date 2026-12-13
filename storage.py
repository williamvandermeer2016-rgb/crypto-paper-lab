"""Opslagbeheer: houdt de database klein zonder trades, saldi of posities aan te raken.

Bewaarbeleid (draait maximaal 1x per uur):
- trades, accounts, positions, state: altijd volledig bewaard
- research_signals: afwijzingen (no_signal e.d.) 48 uur, overige signalen en levenstekens ('checked') 30 dagen;
  alles wat verwijderd wordt, wordt eerst als dagtelling opgeslagen in research_signal_daily
- research_market: 48 uur
- research_equity: alles van de laatste 7 dagen, daarna 1 meting per bot per uur;
  de all-time max drawdown wordt vooraf vastgelegd in research_dd
- VACUUM maximaal 1x per dag (alleen lokale database)
"""
import time

KEEP_ALWAYS = {'buy', 'checked'}          # echte instapsignalen en levenstekens: 30 dagen
SIGNAL_DAYS, REJECT_HOURS, MARKET_HOURS, EQUITY_DAYS = 30, 48, 48, 7


def init(db):
    db.executescript('''
    CREATE TABLE IF NOT EXISTS research_signal_daily(day TEXT,bot TEXT,status TEXT,n INTEGER,PRIMARY KEY(day,bot,status));
    CREATE TABLE IF NOT EXISTS research_dd(bot TEXT PRIMARY KEY,max_dd REAL);''')


def _state(db, key):
    row = db.execute('SELECT value FROM state WHERE key=?', (key,)).fetchone()
    return int(row[0]) if row else 0


def retention(db, now=None, vacuum=False, force=False):
    """Schoont op. Geeft dict met aantallen verwijderde regels terug (of None als het nog niet nodig was)."""
    now = int(now or time.time())
    init(db)
    if not force and now - _state(db, 'retention_last') < 3600:
        return None
    sig_cut, rej_cut = now - SIGNAL_DAYS * 86400, now - REJECT_HOURS * 3600
    keep = ','.join('?' * len(KEEP_ALWAYS))
    where = f'(ts<? AND status NOT IN ({keep})) OR ts<?'
    args = (rej_cut, *KEEP_ALWAYS, sig_cut)
    # 1) eerst tellen, dan pas verwijderen (zelfde transactie)
    db.execute(f'''INSERT INTO research_signal_daily(day,bot,status,n)
        SELECT date(ts,'unixepoch'),bot,status,COUNT(*) FROM research_signals WHERE {where} GROUP BY 1,2,3
        ON CONFLICT(day,bot,status) DO UPDATE SET n=n+excluded.n''', args)
    n_sig = db.execute(f'DELETE FROM research_signals WHERE {where}', args).rowcount
    n_mkt = db.execute('DELETE FROM research_market WHERE ts<?', (now - MARKET_HOURS * 3600,)).rowcount
    # 2) all-time max drawdown vastleggen voordat equity wordt uitgedund
    db.execute('''INSERT INTO research_dd(bot,max_dd) SELECT bot,MAX(drawdown) FROM research_equity GROUP BY bot
        ON CONFLICT(bot) DO UPDATE SET max_dd=MAX(max_dd,excluded.max_dd)''')
    eq_cut = now - EQUITY_DAYS * 86400
    n_eq = db.execute('''DELETE FROM research_equity WHERE ts<? AND rowid NOT IN
        (SELECT MAX(rowid) FROM research_equity WHERE ts<? GROUP BY bot,ts/3600)''', (eq_cut, eq_cut)).rowcount
    db.execute("INSERT OR REPLACE INTO state VALUES('retention_last',?)", (str(now),))
    db.commit()
    if vacuum and now - _state(db, 'vacuum_last') >= 86400:
        db.execute("INSERT OR REPLACE INTO state VALUES('vacuum_last',?)", (str(now),)); db.commit()
        db.execute('VACUUM')
    return dict(signals=n_sig, market=n_mkt, equity=n_eq)


def max_dd(db, bot):
    """All-time max drawdown (fractie) uit live equity + vastgelegde historie."""
    a = db.execute('SELECT MAX(drawdown) FROM research_equity WHERE bot=?', (bot,)).fetchone()[0]
    has = db.execute("SELECT 1 FROM sqlite_master WHERE name='research_dd'").fetchone()
    b = db.execute('SELECT max_dd FROM research_dd WHERE bot=?', (bot,)).fetchone() if has else None
    vals = [v for v in (a, b[0] if b else None) if v is not None]
    return max(vals) if vals else None
