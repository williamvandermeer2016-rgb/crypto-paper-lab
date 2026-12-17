"""Analyse van een backtest-database: per strategie WANNEER hij werkt.

Gebruik: python analyze_trades.py backtest_results/backtest.sqlite --data data_1m --split 2026-08-01

Wat het laat zien (tekst, zodat het ook in de GitHub-logs leesbaar is):
- per strategie: aantal trades, winstpercentage, netto resultaat, gemiddeld per trade
- ZOEK- vs CONTROLEPERIODE (voor/na --split): alleen wat in beide werkt is interessant
- uitsplitsing naar tijdblok (NL-tijd), weekdag en markttype (BTC boven/onder 200-uursgemiddelde)
- lijst 'consistent': winst in beide periodes met genoeg trades

Let op: met veel strategieen x tijdblokken x dagen vind je altijd wel een toevalstreffer.
Een patroon telt pas als het in de controleperiode terugkomt.
"""
import argparse, csv, sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

NL = ZoneInfo('Europe/Amsterdam')
DAYS = ['ma', 'di', 'wo', 'do', 'vr', 'za', 'zo']


def btc_regime(folder):
    """{uur-tijdstempel: True als BTC-uurslot boven gemiddelde van laatste 200 uursloten}."""
    p = Path(folder) / 'BTC.csv'
    if not p.exists(): return {}
    closes = {}
    with p.open(encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            t = int(r['time'])
            if t % 3600 == 3540: closes[t - 3540] = float(r['close'])   # slot van het uur
    hours = sorted(closes); out = {}; window = []
    for h in hours:
        window.append(closes[h])
        if len(window) > 200: window.pop(0)
        if len(window) == 200: out[h + 3600] = closes[h] > sum(window) / 200   # bekend vanaf het volgende uur
    return out


def round_trips(db):
    """Koppelt elke opening (BUY/SHORT) aan zijn sluiting (SELL/COVER) per bot+munt."""
    open_ = {}; out = []
    for bot, coin, side, ts, pnl, fee in db.execute('SELECT bot,coin,side,ts,pnl,fee FROM trades ORDER BY id'):
        if bot == 'Benchmark': continue
        if side in ('BUY', 'SHORT'): open_[(bot, coin)] = (ts, side, fee or 0)
        elif side in ('SELL', 'COVER') and (bot, coin) in open_:
            t0, s, f0 = open_.pop((bot, coin))
            out.append(dict(bot=bot, coin=coin, entry=t0, exit=ts, pnl=pnl or 0, fees=f0 + (fee or 0),
                            short=(s == 'SHORT')))
    return out


def fmt(xs):
    n = len(xs)
    if not n: return '-'
    return f'{sum(xs):+.0f}({n})'


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('db'); ap.add_argument('--data', default='data_1m')
    ap.add_argument('--split', required=True, help='begin controleperiode, JJJJ-MM-DD (UTC)')
    ap.add_argument('--min', type=int, default=20, help='minimaal aantal trades voor uitsplitsing')
    a = ap.parse_args()
    split = int(datetime.fromisoformat(a.split).replace(tzinfo=timezone.utc).timestamp())
    db = sqlite3.connect(a.db); trips = round_trips(db); reg = btc_regime(a.data)
    by = defaultdict(list)
    for t in trips: by[t['bot']].append(t)

    print(f'\n=== PER STRATEGIE (zoek < {a.split} <= controle) ===')
    print(f'{"Strategie":28} {"trades":>6} {"win%":>5} {"netto":>8} {"/trade":>7} {"kosten":>7} {"zoek":>12} {"controle":>12}')
    rows = []
    for b, ts in by.items():
        p = [t['pnl'] for t in ts]; z = [t['pnl'] for t in ts if t['entry'] < split]; c = [t['pnl'] for t in ts if t['entry'] >= split]
        rows.append((sum(p), b, ts, p, z, c))
    for tot, b, ts, p, z, c in sorted(rows, reverse=True):
        print(f'{b[:28]:28} {len(p):6} {100*sum(x > 0 for x in p)/len(p):5.0f} {tot:+8.0f} {tot/len(p):+7.2f} '
              f'{sum(t["fees"] for t in ts):7.0f} {fmt(z):>12} {fmt(c):>12}')

    print(f'\n=== CONSISTENT: winst in zoek- EN controleperiode (elk >= {a.min//2} trades) ===')
    hits = [(b, z, c) for _, b, _, _, z, c in rows if len(z) >= a.min // 2 and len(c) >= a.min // 2 and sum(z) > 0 and sum(c) > 0]
    for b, z, c in hits: print(f'  {b}: zoek {fmt(z)}, controle {fmt(c)}')
    if not hits: print('  (geen)')

    print(f'\n=== WANNEER (strategieen met >= {a.min} trades) — netto EUR (aantal) ===')
    print('Tijdblok = NL-tijd van instap. Markt = BTC boven/onder 200-uursgemiddelde bij instap.')
    for tot, b, ts, *_ in sorted(rows, reverse=True):
        if len(ts) < a.min: continue
        blocks = defaultdict(list); days = defaultdict(list); mk = defaultdict(list)
        for t in ts:
            d = datetime.fromtimestamp(t['entry'], NL)
            blocks[d.hour // 4].append(t['pnl']); days[d.weekday()].append(t['pnl'])
            r = reg.get(t['entry'] // 3600 * 3600)
            if r is not None: mk['BTC↑' if r else 'BTC↓'].append(t['pnl'])
        print(f'\n{b}')
        print('  uur  ' + '  '.join(f'{4*k:02d}-{4*k+4:02d}:{fmt(blocks[k])}' for k in range(6)))
        print('  dag  ' + '  '.join(f'{DAYS[k]}:{fmt(days[k])}' for k in range(7)))
        print('  markt ' + '  '.join(f'{k}:{fmt(v)}' for k, v in sorted(mk.items())))

    print('\n=== ALLE STRATEGIEEN SAMEN ===')
    allp = [t for ts in by.values() for t in ts]
    if allp:
        blocks = defaultdict(list); mk = defaultdict(list); side = defaultdict(list)
        for t in allp:
            blocks[datetime.fromtimestamp(t['entry'], NL).hour // 4].append(t['pnl'])
            r = reg.get(t['entry'] // 3600 * 3600)
            if r is not None: mk['BTC↑' if r else 'BTC↓'].append(t['pnl'])
            side['short' if t['short'] else 'long'].append(t['pnl'])
        print('  uur  ' + '  '.join(f'{4*k:02d}-{4*k+4:02d}:{fmt(blocks[k])}' for k in range(6)))
        print('  markt ' + '  '.join(f'{k}:{fmt(v)}' for k, v in sorted(mk.items())))
        print('  kant ' + '  '.join(f'{k}:{fmt(v)}' for k, v in sorted(side.items())))
        print(f'  totaal kosten: {sum(t["fees"] for t in allp):.0f} EUR over {len(allp)} trades')


if __name__ == '__main__': main()
