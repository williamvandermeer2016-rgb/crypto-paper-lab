"""Live papertrading (virtueel) voor de dag-trendvolgers uit trend_strategies.py.

Bots: 'Turtle Donchian Dag' en 'RevXL Dagtrend' — de enige twee die in de backtest (jun 2022 – nov 2026)
na kosten positief waren. Munten: bot.COINS (BTC, ETH, SOL, XRP, LINK), zoals in de backtest.

Elke scan (GitHub Actions, ~1x per uur):
- Haalt gesloten dagcandles op bij Kraken (EUR-paren).
- Stop: als de actuele koers op of onder de stop staat, wordt meteen verkocht.
- Eén keer per nieuwe dagcandle (00:00 UTC): verkoopsignaal controleren en nieuwe instappen zoeken.
- Zelfde labregels: 1% risico per trade, max 3 posities, geen nieuwe instap na 3% dagverlies,
  0,4% fee + 0,05% slippage per kant (via bot.buy/bot.sell).
"""
import time
from datetime import datetime, timezone
import trend_strategies as tt

NAMES = ['Turtle Donchian Dag', 'RevXL Dagtrend']
DAY = 86400


def daily_candles(coins):
    import bot
    out = {}
    for c in coins:
        try:
            rows = bot.fetch(c, 1440)                       # laatste (open) dagcandle zit er niet in
            if len(rows) >= 160: out[c] = rows[-260:]
            else: print(f'{c}: te weinig daghistorie ({len(rows)})', flush=True)
        except Exception as e: print(f'Dagdata {c} overgeslagen: {e}', flush=True)
        time.sleep(1.1)
    return out


def live_scan(db, ts, data=None):
    """ts: huidige tijd (unix). data: {munt: dagcandles} (voor tests); anders live van Kraken."""
    import bot
    data = data if data is not None else daily_candles(bot.COINS)
    if not data: raise RuntimeError('geen dagdata')
    prices = bot.live_prices({c: a[-1][4] for c, a in data.items()}) if data else {}
    last_day = max(a[-1][0] for a in data.values())          # start van laatst gesloten dag
    day = datetime.fromtimestamp(ts, timezone.utc).date().isoformat()
    with db:
        for name in NAMES:
            spec = tt.STRATEGIES[name]
            # 1) stops: direct verkopen tegen de actuele koers
            for _, c, q, e, cost, stop, target, opened in list(db.execute('SELECT * FROM positions WHERE bot=?', (name,))):
                px = prices.get(c)
                if px is not None and px <= stop: bot.sell(db, name, c, q, cost, px, ts, 'stop')
            key = 'trend_day_' + name; row = db.execute('SELECT value FROM state WHERE key=?', (key,)).fetchone()
            if row and int(row[0]) >= last_day: continue          # deze dagcandle is al verwerkt
            # 2) verkoopsignalen op de slot van de gesloten dag
            for _, c, q, e, cost, stop, target, opened in list(db.execute('SELECT * FROM positions WHERE bot=?', (name,))):
                if c in data and spec.get('exit') and spec['exit'](data[c], dict(entry=e)):
                    bot.sell(db, name, c, q, cost, prices.get(c, data[c][-1][4]), ts, 'signaal')
            # 3) nieuwe instappen
            eq = bot.equity(db, name, prices)
            cash, old, base = db.execute('SELECT cash,day,day_equity FROM accounts WHERE bot=?', (name,)).fetchone()
            if old != day: base = eq; db.execute('UPDATE accounts SET day=?,day_equity=? WHERE bot=?', (day, base, name))
            for c, a in data.items():
                if a[-1][0] != last_day: continue
                stop = spec['entry'](a, dict(step=DAY)); status = 'no_signal'; details = {}
                if not stop: pass
                elif eq <= base * .97: status = 'daily_limit'
                elif db.execute('SELECT COUNT(*) FROM positions WHERE bot=?', (name,)).fetchone()[0] >= 3: status = 'position_limit'
                elif db.execute('SELECT 1 FROM positions WHERE bot=? AND coin=?', (name, c)).fetchone(): status = 'already_held'
                else:
                    p = prices.get(c, a[-1][4])
                    if not 0 < stop < p: status = 'invalid_stop'
                    else:
                        unit = p * (1 + bot.SLIP) * (1 + bot.FEE); risk = unit - stop * (1 - bot.SLIP) * (1 - bot.FEE)
                        cash = db.execute('SELECT cash FROM accounts WHERE bot=?', (name,)).fetchone()[0]
                        budget = min(cash, eq * .01 / risk * unit) if risk > 0 else 0
                        if budget < 10: status = 'too_small'
                        else:
                            bot.buy(db, name, c, p, budget, stop, None, ts); status = 'entered'
                            details = dict(price=p, stop=stop, budget=round(budget, 2))
                bot.log_signal(db, ts, name, c, status, details)
            bot.log_signal(db, ts, name, '*', 'checked', dict(coins=len(data), day=last_day))   # levensteken
            db.execute('INSERT OR REPLACE INTO state VALUES(?,?)', (key, str(last_day)))
