"""Virtuele ETF-papertrader (alleen nepgeld) met de twee strategieën die in de strategiefabriek
statistisch overtuigend waren in training (2006-2017) én test (2018-2026):

- 'ETF SMA50/200 + S&P-filter': SMA50 kruist boven SMA200, alleen als SPY boven zijn SMA200 staat
  (uit de regime-analyse), stop 3x ATR(14), verkopen als SMA50 onder SMA200 kruist.
- 'ETF EMA50/100': EMA50 kruist boven EMA100, stop 3x ATR(14), verkopen als EMA50 onder EMA100 kruist.

Signalen komen uit strategy_grid.py (exact dezelfde code als de backtest). 29 ETF's uit fetch_etf.py.
Eén keer per handelsdag, na de slot in New York (dagkoersen via yfinance).
Regels: 1% risico per trade, max 3 posities, geen nieuwe instap na 3% dagverlies,
kosten 0,1% fee + 0,05% slippage per kant. Koersen in USD; rekeningen beginnen op 1000 (virtueel).
Posities heten 'ETF-SPY' enz. zodat ze niet door elkaar lopen met crypto.
"""
import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import strategy_grid as G
from fetch_etf import ETFS

NY = ZoneInfo('America/New_York')
FEE, SLIP = .001, .0005
STRATS = {
    'ETF SMA50/200 + S&P-filter': dict(variant='SMA-cross 50/200 · stop 3xATR', spy_filter=True),
    'ETF EMA50/100': dict(variant='EMA-cross 50/100 · stop 3xATR', spy_filter=False),
}
NAMES = list(STRATS)
PFX = 'ETF-'


def fetch(symbols, period='2y'):
    """{symbool: dagcandles} met alleen GESLOTEN handelsdagen."""
    import yfinance as yf
    now = datetime.now(NY); out = {}
    df = yf.download(symbols, period=period, auto_adjust=True, group_by='ticker', progress=False, threads=True)
    for s in symbols:
        try: d = df[s].dropna()
        except KeyError: continue
        rows = []
        for i, r in d.iterrows():
            if i.date() == now.date() and (now.hour, now.minute) < (16, 30): continue   # dag nog niet gesloten
            rows.append([int(datetime(i.year, i.month, i.day, tzinfo=timezone.utc).timestamp()), float(r.Open), float(r.High), float(r.Low), float(r.Close), float(r.Volume)])
        if len(rows) >= 250: out[s] = rows
    return out


def _buy(db, b, c, price, budget, stop, ts):
    fill = price * (1 + SLIP); q = budget / (fill * (1 + FEE)); fee = q * fill * FEE
    db.execute('UPDATE accounts SET cash=cash-? WHERE bot=?', (budget, b))
    db.execute('INSERT INTO positions VALUES(?,?,?,?,?,?,?,?)', (b, c, q, fill, budget, stop, None, ts))
    db.execute('INSERT INTO trades(bot,coin,side,ts,price,qty,fee,pnl,reason) VALUES(?,?,?,?,?,?,?,?,?)', (b, c, 'BUY', ts, fill, q, fee, None, 'signal'))


def _sell(db, b, c, q, cost, price, ts, reason):
    fill = price * (1 - SLIP); fee = q * fill * FEE; proceeds = q * fill - fee
    db.execute('UPDATE accounts SET cash=cash+? WHERE bot=?', (proceeds, b)); db.execute('DELETE FROM positions WHERE bot=? AND coin=?', (b, c))
    db.execute('INSERT INTO trades(bot,coin,side,ts,price,qty,fee,pnl,reason) VALUES(?,?,?,?,?,?,?,?,?)', (b, c, 'SELL', ts, fill, q, fee, proceeds - cost, reason))


def due(db):
    """Alleen ophalen als er sinds de laatste verwerking een nieuwe NY-handelsdag gesloten kan zijn."""
    row = db.execute("SELECT value FROM state WHERE key='etf_checked'").fetchone()
    now = datetime.now(NY); stamp = now.date().isoformat() if (now.hour, now.minute) >= (16, 30) else 'pre-' + now.date().isoformat()
    return (row[0] if row else None) != stamp, stamp


def live_scan(db, ts, data=None):
    import bot
    if data is None:
        ok, stamp = due(db)
        if not ok: return
        data = fetch(list(ETFS))
        if len(data) < 10: raise RuntimeError(f'te weinig ETF-data ({len(data)})')
    else:
        stamp = None
    variants = {v['name']: v for v in G.variants()}
    inds = {s: G.Ind(b) for s, b in data.items()}
    spy = inds.get('SPY'); spy_up = bool(spy and spy.sma(200)[-1] and spy.c[-1] > spy.sma(200)[-1])
    last_bar = max(b[-1][0] for b in data.values())
    prices = {PFX + s: b[-1][4] for s, b in data.items()}
    with db:
        for name, cfg in STRATS.items():
            v = variants[cfg['variant']]
            key = 'etf_day_' + name; row = db.execute('SELECT value FROM state WHERE key=?', (key,)).fetchone()
            if row and int(row[0]) >= last_bar: continue
            # 1) stop geraakt op de nieuwe dagcandle(s)? (laag <= stop)
            for _, c, q, e, cost, stop, target, opened in list(db.execute('SELECT * FROM positions WHERE bot=?', (name,))):
                b = data.get(c[len(PFX):])
                if not b: continue
                new = [r for r in b if r[0] > (int(row[0]) if row else opened - 86400)]
                hit = next((r for r in new if r[3] <= stop), None)
                if hit: _sell(db, name, c, q, cost, min(hit[1], stop), ts, 'stop'); continue
                # 2) verkoopsignaal op de laatste slot
                I = inds[c[len(PFX):]]; _, exit_ = v['maker'](I); n = I.n - 1
                try: sell = exit_(n) and not exit_(n - 1)
                except (TypeError, IndexError): sell = False
                if sell: _sell(db, name, c, q, cost, I.c[-1], ts, 'signaal')
            # 3) nieuwe instappen op de laatste slot
            eq = db.execute('SELECT cash FROM accounts WHERE bot=?', (name,)).fetchone()[0] + \
                 sum(q * prices.get(c, e) for c, q, e in db.execute('SELECT coin,qty,entry FROM positions WHERE bot=?', (name,)))
            day = datetime.fromtimestamp(ts, timezone.utc).date().isoformat()
            old, base = db.execute('SELECT day,day_equity FROM accounts WHERE bot=?', (name,)).fetchone()
            if old != day: base = eq; db.execute('UPDATE accounts SET day=?,day_equity=? WHERE bot=?', (day, base, name))
            signals = 0
            for s, I in inds.items():
                if data[s][-1][0] != last_bar: continue
                entry, _ = v['maker'](I); n = I.n - 1; status = 'no_signal'; details = {}
                try: sig = entry(n) and I.atr(14)[n]
                except (TypeError, IndexError): sig = False
                if not sig: continue
                signals += 1
                stop = I.c[n] - v['k'] * I.atr(14)[n]; c = PFX + s
                if cfg['spy_filter'] and not spy_up: status = 'spy_filter'
                elif eq <= base * .97: status = 'daily_limit'
                elif db.execute('SELECT COUNT(*) FROM positions WHERE bot=?', (name,)).fetchone()[0] >= 3: status = 'position_limit'
                elif db.execute('SELECT 1 FROM positions WHERE bot=? AND coin=?', (name, c)).fetchone(): status = 'already_held'
                elif not 0 < stop < I.c[n]: status = 'invalid_stop'
                else:
                    p = I.c[n]; unit = p * (1 + SLIP) * (1 + FEE); risk = unit - stop * (1 - SLIP) * (1 - FEE)
                    cash = db.execute('SELECT cash FROM accounts WHERE bot=?', (name,)).fetchone()[0]
                    budget = min(cash, eq * .01 / risk * unit)
                    if budget < 10: status = 'too_small'
                    else: _buy(db, name, c, p, budget, stop, ts); status = 'entered'; details = dict(price=p, stop=round(stop, 4), budget=round(budget, 2))
                bot.log_signal(db, ts, name, c, status, details)
            # levensteken: deze strategie heeft de nieuwe slotkoersen bekeken (ook als er geen signaal was)
            bot.log_signal(db, ts, name, '*', 'checked', dict(etfs=len(inds), signals=signals, spy_up=spy_up, bar=last_bar))
            db.execute('INSERT OR REPLACE INTO state VALUES(?,?)', (key, str(last_bar)))
        old = db.execute("SELECT value FROM state WHERE key='prices'").fetchone()
        merged = {**(json.loads(old[0]) if old else {}), **prices}
        db.execute("INSERT OR REPLACE INTO state VALUES('prices',?)", (json.dumps(merged),))
        if stamp: db.execute("INSERT OR REPLACE INTO state VALUES('etf_checked',?)", (stamp,))
