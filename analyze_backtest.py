"""Vat een of meer backtest-mappen (met backtest.sqlite) samen per strategie.

Gebruik: python analyze_backtest.py bt_h1 bt_h2 --out samenvatting.csv
KPI's per strategie en periode: eindwaarde (incl. open posities tegen laatste koers), rendement,
gesloten trades, winrate, profit factor, gemiddelde trade, fees, max drawdown,
plus de beste/slechtste instap-uren (NL-tijd) en munten.
"""
import argparse, csv, json, sqlite3, sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
NL = ZoneInfo('Europe/Amsterdam')


def summarize(folder):
    db = sqlite3.connect(Path(folder) / 'backtest.sqlite')
    prices = json.loads((db.execute("SELECT value FROM state WHERE key='prices'").fetchone() or ['{}'])[0])
    has_dd = db.execute("SELECT 1 FROM sqlite_master WHERE name='research_dd'").fetchone()
    rows = []
    for bot, cash in db.execute('SELECT bot,cash FROM accounts'):
        pos = db.execute('SELECT coin,qty,entry FROM positions WHERE bot=?', (bot,)).fetchall()
        value = cash + sum(q * prices.get(c, e) for c, q, e in pos)
        sells = db.execute("SELECT pnl,fee,coin,ts FROM trades WHERE bot=? AND side IN ('SELL','COVER')", (bot,)).fetchall()
        fees = db.execute('SELECT COALESCE(SUM(fee),0) FROM trades WHERE bot=?', (bot,)).fetchone()[0]
        buys = {}
        for coin, ts in db.execute("SELECT coin,ts FROM trades WHERE bot=? AND side='BUY' ORDER BY id", (bot,)):
            buys.setdefault(coin, []).append(ts)
        pnl = [s[0] for s in sells]; win = [p for p in pnl if p > 0]; loss = [p for p in pnl if p <= 0]
        dd = [db.execute('SELECT MAX(drawdown) FROM research_equity WHERE bot=?', (bot,)).fetchone()[0]]
        if has_dd: dd.append((db.execute('SELECT max_dd FROM research_dd WHERE bot=?', (bot,)).fetchone() or [None])[0])
        dd = max([d for d in dd if d is not None], default=0)
        by_hour, by_coin = defaultdict(float), defaultdict(float)
        for p, f, coin, ts in sells:
            by_coin[coin] += p
            entry = buys.get(coin, [ts]).pop(0) if buys.get(coin) else ts
            by_hour[datetime.fromtimestamp(entry, NL).hour] += p
        best_h = max(by_hour, key=by_hour.get) if by_hour else None
        rows.append(dict(
            periode=Path(folder).name, strategie=bot, eindwaarde=round(value, 2), rendement_pct=round((value / 1000 - 1) * 100, 2),
            trades=len(pnl), winrate_pct=round(len(win) / len(pnl) * 100, 1) if pnl else None,
            profit_factor=round(sum(win) / -sum(loss), 2) if loss and sum(loss) < 0 else (None if not win else float('inf')),
            gem_trade=round(sum(pnl) / len(pnl), 2) if pnl else None, fees=round(fees, 2), max_dd_pct=round(dd * 100, 2),
            open_posities=len(pos), beste_uur_nl=best_h, beste_munt=max(by_coin, key=by_coin.get) if by_coin else None,
            slechtste_munt=min(by_coin, key=by_coin.get) if by_coin else None))
    return rows


if __name__ == '__main__':
    a = argparse.ArgumentParser(); a.add_argument('folders', nargs='+'); a.add_argument('--out', default='samenvatting.csv'); x = a.parse_args()
    rows = [r for f in x.folders for r in summarize(f)]
    with open(x.out, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    w = csv.DictWriter(sys.stdout, fieldnames=list(rows[0])); w.writeheader(); w.writerows(sorted(rows, key=lambda r: (r['periode'], -r['rendement_pct'])))
