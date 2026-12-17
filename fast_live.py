"""Live papierhandel voor 1-minuut-strategieen (dec 2026). Nu alleen 'Soup 8AM IFVG SHORT':
de enige snelle strategie die in de jaar-backtest in zoek- EN controleperiode overeind bleef (bij 0% kosten).

De scan draait elke 5 minuten; hier wordt elke gemiste minuut alsnog afgelopen met precies dezelfde code als in
de backtest (tiktok_strategies.cycle met 1m-candles). Alleen actief in het handelsvenster van de strategie
(08:00-12:00 New York) of zolang er een positie open staat, zodat het weinig koersverzoeken kost.
Munten: de 5 vaste munten (net als de backtest).
"""
import time
from datetime import datetime

NAMES = ['Soup 8AM IFVG SHORT']
MAX_CATCHUP = 3 * 3600          # nooit meer dan 3 uur aan gemiste minuten inhalen


def active(db, ts):
    import tiktok_strategies as tik
    h = datetime.fromtimestamp(ts, tik.NY).hour
    if 8 <= h < 12: return True
    return any(db.execute('SELECT 1 FROM positions WHERE bot=?', (n,)).fetchone() for n in NAMES)


def live_scan(db, ts, data=None):
    import bot, tiktok_strategies as tik
    if not active(db, ts): return
    if data is None:
        data = {}
        for c in bot.COINS:
            try: data[c] = bot.fetch(c, 1)          # laatste ~12 uur aan 1m-candles
            except Exception as e: print('1m', c, 'overgeslagen:', e, flush=True)
            time.sleep(1.1)
    if not data: return
    newest = min(a[-1][0] for a in data.values() if a) + 60      # alle munten hebben deze minuut gesloten
    for name in NAMES:
        row = db.execute('SELECT value FROM state WHERE key=?', ('last_' + name,)).fetchone()
        t = max(int(row[0]) + 60 if row else newest - 300, newest - MAX_CATCHUP)
        while t <= newest:
            tik.cycle(db, data, t, [name])                          # zelfde code als de backtest
            t += 60
