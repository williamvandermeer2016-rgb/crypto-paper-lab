"""Live papierhandel voor de LANGZAME strategieen uit backtest_daily.py (dec 2026).

Zelfde regels als de dag-backtest (zie daar), 1x per dag na de dagslot (00:00 UTC):
- 'Turtle 20/10 (19 munten)'  : instap bij slot boven hoogste slot van 20 dagen, uit bij slot onder laagste van 10
- 'Top-5 momentum + BTC'      : 1x per week de 5 munten met het hoogste 30-dagenrendement, alleen als BTC > SMA200

Gelijk gewicht per munt (Turtle: 1/aantal munten met >= 200 dagen historie; Top-5: 1/5 van de rekening).
Er wordt alleen gehandeld als er munten bij komen of af gaan; bestaande posities worden niet bijgestuurd.
Verschil met de backtest: Kraken EUR-koersen (backtest: Binance USDT) en geen BNB (niet op Kraken).
"""
import json, time
from datetime import datetime, timezone

import backtest_daily as bd

COINS = ['BTC', 'ETH', 'XRP', 'ADA', 'DOGE', 'SOL', 'DOT', 'LINK', 'LTC', 'BCH',
         'TRX', 'XLM', 'ETC', 'ATOM', 'AVAX', 'UNI', 'FIL', 'NEAR', 'ALGO']
NAMES = ['Turtle 20/10 (19 munten)', 'Top-5 momentum + BTC']
RULES = {NAMES[0]: bd.s_turtle, NAMES[1]: bd.make_topk(5)}
DAY = 86400


def daily_candles(coins):
    import bot
    if not bot.PAIR_MAP:
        _, bot.PAIR_MAP = bot.universe(bot.public('AssetPairs'), bot.public('Ticker'))
    out = {}
    for c in coins:
        try:
            rows = bot.fetch(c, 1440)                     # laatste (open) dagcandle zit er niet in
            if rows: out[c] = rows
        except Exception as e: print(f'Dagdata {c} overgeslagen: {e}', flush=True)
        time.sleep(1.1)
    return out


def targets(name, data, held):
    """Gewenste munten volgens de regels (None = niets veranderen)."""
    hist = {c: [r[4] for r in a] for c, a in data.items()}
    day_i = max(a[-1][0] for a in data.values()) // DAY
    state = {'held': set(held)}
    return RULES[name](hist, day_i, state)


def live_scan(db, ts, data=None):
    """ts: huidige tijd. data: {munt: dagcandles} (tests); anders live van Kraken, alleen als er een nieuwe dag is."""
    import bot
    today = ts // DAY * DAY                                    # begin van de huidige (open) UTC-dag
    todo = [n for n in NAMES if not (r := db.execute('SELECT value FROM state WHERE key=?', ('daily_' + n,)).fetchone()) or int(r[0]) < today - DAY]
    if not todo: return
    if ts - today < 300: return                                # eerst een paar minuten na de slot, zodat de candle er is
    data = data if data is not None else daily_candles(COINS)
    if not data: raise RuntimeError('geen dagdata')
    last_day = max(a[-1][0] for a in data.values())            # start van laatst gesloten dag
    data = {c: a for c, a in data.items() if a[-1][0] == last_day}
    prices = bot.live_prices({c: a[-1][4] for c, a in data.items()})
    with db:
        for name in todo:
            held = {r[0]: r for r in db.execute('SELECT coin,qty,entry,cost FROM positions WHERE bot=?', (name,))}
            want = targets(name, data, held)
            changes = {}
            if want is not None and set(want) != set(held):
                for c, (_, q, e, cost) in held.items():
                    if c not in want:
                        bot.sell(db, name, c, q, cost, prices.get(c, e), ts, 'signaal'); changes[c] = 'verkocht'
                eq = bot.equity(db, name, prices)
                for c, w in want.items():
                    if c in held or c not in prices: continue
                    cash = db.execute('SELECT cash FROM accounts WHERE bot=?', (name,)).fetchone()[0]
                    budget = min(cash, eq * w)
                    if budget >= 10:
                        bot.buy(db, name, c, prices[c], budget, 0, 1e18, ts); changes[c] = 'gekocht'
                        bot.log_signal(db, ts, name, c, 'buy', dict(weight=round(w, 4)))
            bot.log_signal(db, ts, name, '*', 'checked', dict(day=last_day, coins=len(data), held=sorted(held), changes=changes))
            db.execute('INSERT OR REPLACE INTO state VALUES(?,?)', ('daily_' + name, str(last_day)))
