"""Test honderden tot duizenden strategievarianten (strategy_grid.py) en zoekt de beste — eerlijk.

Gebruik: python grid_backtest.py data_1m --timeframes 1h 4h 1d --split 2025-01-01 --out grid_results

Waarom een split? Met 1000+ varianten ziet de beste er bijna altijd geweldig uit, puur door toeval
(overfitting / meervoudig testen). Daarom:
- TRAINING (voor --split): hierop worden de varianten gerangschikt.
- TEST (vanaf --split): hier kijken we of de winnaars van de training het blijven doen op data die ze
  nooit gezien hebben. Alleen wat in BEIDE periodes werkt, is interessant.
Labregels: long-only, 1% risico per trade, max 3 posities, geen nieuwe instap na 3% dagverlies,
0,4% fee + 0,05% slippage per kant, instap/uitstap op de open van de volgende candle, stop gaat voor.
"""
import argparse, csv, time
from datetime import datetime, timezone
from pathlib import Path
from tiktok_strategies import aggregate
from backtest_ft import load, TF
import strategy_grid as G

FEE, SLIP = .004, .0005


def base_step(rows):
    """Kleinste afstand tussen candles (60 = minuutdata, 3600 = uurdata, 86400 = dagdata)."""
    return min(b[0] - a[0] for a, b in zip(rows[:50], rows[1:51]))
MIN_TRADES = {'1h': 40, '4h': 25, '1d': 12}


def simulate(data, sigs, split_ts):
    """data {munt: bars}; sigs {munt: (entries {i: stop}, exits set)}. Geeft trades + equity-statistiek."""
    idx = {c: {b[0]: i for i, b in enumerate(bars)} for c, bars in data.items()}
    times = sorted({b[0] for bars in data.values() for b in bars[210:]})
    cash = 1000.0; pos = {}; trades = []; peak = 1000.0; maxdd = 0.0; day = None; base = 1000.0; last = {}
    eq_split = None
    for t in times:
        if eq_split is None and t >= split_ts:
            eq_split = cash + sum(p['q'] * last.get(c, p['e']) for c, p in pos.items())
        rows = {c: data[c][idx[c][t]] for c in data if t in idx[c]}
        for c in list(pos):                                           # verkoopsignaal vorige slot
            if c in rows and pos[c]['x']:
                p = pos.pop(c); pr = p['q'] * rows[c][1] * (1 - SLIP) * (1 - FEE); cash += pr
                trades.append((p['t'], (pr - p['cost']) / p['r'], c))
        eq = cash + sum(p['q'] * last.get(c, p['e']) for c, p in pos.items())
        d = t // 86400
        if d != day: day = d; base = eq
        if eq > base * .97:
            for c, r in rows.items():                                 # instap op de open
                i = idx[c][t]; stop = sigs[c][0].get(i - 1)
                if stop is None or c in pos or len(pos) >= 3: continue
                o = r[1]
                if not 0 < stop < o: continue
                unit = o * (1 + SLIP) * (1 + FEE); risk = unit - stop * (1 - SLIP) * (1 - FEE)
                budget = min(cash, eq * .01 / risk * unit)
                if budget < 10: continue
                q = budget / unit; cash -= budget
                pos[c] = dict(q=q, e=o, cost=budget, s=stop, r=q * risk, t=t, x=False)
        for c in list(pos):                                           # stop binnen de candle
            if c not in rows: continue
            _, o, h, l, cl, _ = rows[c]; p = pos[c]
            if l <= p['s']:
                pos.pop(c); pr = p['q'] * min(o, p['s']) * (1 - SLIP) * (1 - FEE); cash += pr
                trades.append((p['t'], (pr - p['cost']) / p['r'], c)); continue
            if idx[c][t] in sigs[c][1]: p['x'] = True
        for c, r in rows.items(): last[c] = r[4]
        eq = cash + sum(p['q'] * last[c] for c, p in pos.items())
        peak = max(peak, eq); maxdd = max(maxdd, 1 - eq / peak)
    for c, p in pos.items():                                          # einde test: tegen slot
        pr = p['q'] * last[c] * (1 - SLIP) * (1 - FEE); cash += pr; trades.append((p['t'], (pr - p['cost']) / p['r'], c))
    return trades, cash, maxdd, eq_split or 1000.0


def rstats(R):
    """t = gem. R / standaardfout. t >= 2 betekent: waarschijnlijk geen toeval (ca. 95% zeker)."""
    if not R: return dict(n=0, winrate=0, somR=0, gemR=0, pf=0, t=0)
    n = len(R); m = sum(R) / n; w = sum(x for x in R if x > 0); l = -sum(x for x in R if x <= 0)
    sd = (sum((x - m) ** 2 for x in R) / (n - 1)) ** .5 if n > 1 else 0
    return dict(n=n, winrate=100 * sum(x > 0 for x in R) / n, somR=sum(R), gemR=m, pf=w / l if l else 99, t=m / (sd / n ** .5) if sd else 0)


def run(folder, tfs, split, out):
    t0 = time.time(); split_ts = int(datetime.fromisoformat(split).replace(tzinfo=timezone.utc).timestamp())
    raw = {p.stem.upper(): load(p) for p in sorted(Path(folder).glob('*.csv'))}
    out = Path(out); out.mkdir(parents=True, exist_ok=True); rows = []
    V = G.variants()
    tfile = (out / 'grid_trades.csv').open('w', newline='', encoding='utf-8'); tw = csv.writer(tfile)
    tw.writerow(['timeframe', 'strategie', 'familie', 'stop_atr', 'filter', 'munt', 'opened', 'R'])
    for tf in tfs:
        data = {c: aggregate(a, TF[tf], base_step(a)) for c, a in raw.items() if TF[tf] >= base_step(a)}
        if not data: print(f'{tf}: kleiner dan de data, overgeslagen'); continue
        data = {c: b for c, b in data.items() if len(b) > 400}
        if not data: print(f'{tf}: te weinig candles (minimaal 400 nodig), overgeslagen'); continue
        allsig = [dict() for _ in V]                       # munt voor munt rekenen: weinig geheugen
        for c, b in data.items():
            I = G.Ind(b)
            for k, v in enumerate(V): allsig[k][c] = G.signals(I, v)
            del I
        print(f'{tf}: signalen berekend voor {len(data)} munten ({time.time() - t0:.0f}s)', flush=True)
        start = min(b[210][0] for b in data.values()); end = max(b[-1][0] for b in data.values())
        def bh(a_ts, b_ts):
            vals = []
            for b in data.values():                       # alleen munten die er het hele stuk al waren
                if b[210][0] > a_ts or b[-1][0] < b_ts - TF[tf] * 2: continue
                o = next(x[1] for x in b if x[0] >= a_ts); cl = next(x[4] for x in reversed(b) if x[0] < b_ts)
                vals.append(cl / o)
            return (sum(vals) / len(vals) - 1) * 100 if vals else 0.0
        rows.append(dict(timeframe=tf, strategie='Benchmark (kopen en vasthouden)', train_n=0, train_winrate=0, train_somR=0, train_gemR=0, train_pf=0, train_t=0,
                         test_n=0, test_winrate=0, test_somR=0, test_gemR=0, test_pf=0, test_t=0,
                         rendement_train=bh(start, split_ts), rendement_test=bh(split_ts, end + 1), rendement_totaal=bh(start, end + 1), max_drawdown=0))
        for k, v in enumerate(V):
            sigs = allsig[k]
            trades, eq, dd, eq_split = simulate(data, sigs, split_ts)
            tr = rstats([r for t, r, _ in trades if t < split_ts]); te = rstats([r for t, r, _ in trades if t >= split_ts])
            tw.writerows([tf, v['name'], v['base'], v['k'], int(v['filt']), c, t, round(r, 4)] for t, r, c in trades)
            rows.append(dict(timeframe=tf, strategie=v['name'], **{'train_' + a: b for a, b in tr.items()}, **{'test_' + a: b for a, b in te.items()},
                             rendement_train=eq_split / 10 - 100, rendement_test=(eq / eq_split - 1) * 100, rendement_totaal=eq / 10 - 100, max_drawdown=dd * 100))
            if k % 100 == 0: print(f'{tf}: {k}/{len(V)} varianten ({time.time() - t0:.0f}s)', flush=True)
        print(f'{tf}: klaar. Periode {datetime.fromtimestamp(start, timezone.utc):%Y-%m-%d} t/m {datetime.fromtimestamp(end, timezone.utc):%Y-%m-%d}, split {split}', flush=True)
    tfile.close()
    rows = [{k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()} for r in rows]
    with (out / 'grid_summary.csv').open('w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    report(rows, tfs, split, out)


def report(rows, tfs, split, out):
    L = [f'# Strategiefabriek – {sum(r["strategie"] != "Benchmark (kopen en vasthouden)" for r in rows)} varianten', '',
         f'Training = vóór {split} (hierop gerangschikt). Test = vanaf {split} (nooit gezien). R = winst/verlies in eenheden van het risico per trade. Kosten: {FEE:.2%} fee + {SLIP:.2%} slippage per kant.', '']
    for tf in tfs:
        rs = [r for r in rows if r['timeframe'] == tf and not r['strategie'].startswith('Benchmark')]
        b = next((r for r in rows if r['timeframe'] == tf and r['strategie'].startswith('Benchmark')), None)
        if b is None: continue
        ok = [r for r in rs if r['train_n'] >= MIN_TRADES[tf]]
        top = sorted(ok, key=lambda r: r['train_gemR'], reverse=True)[:20]
        pos_train = sum(r['train_gemR'] > 0 for r in ok); both = [r for r in ok if r['train_t'] >= 2 and r['test_t'] >= 2 and r['test_n'] >= MIN_TRADES[tf] // 2]
        top_ok = sum(r['test_gemR'] > 0 for r in top)
        L += [f'## {tf}', '',
              f'Benchmark: training {b["rendement_train"]:+.0f}%, test {b["rendement_test"]:+.0f}%.',
              f'{len(ok)} van {len(rs)} varianten hadden genoeg trades (≥{MIN_TRADES[tf]}) in de training; {pos_train} daarvan waren positief.',
              f'Van de top-20 uit de training bleven er **{top_ok}** positief in de test.',
              f'Statistisch overtuigend in training én test (t ≥ 2 in beide, ≥{MIN_TRADES[tf] // 2} testtrades): **{len(both)}** varianten.', '',
              '| # | Strategie | Train trades | Train gem. R | Train t | Test trades | Test gem. R | Test t | Rendement totaal | Max DD |', '|---|---|---|---|---|---|---|---|---|---|']
        for i, r in enumerate(top, 1):
            L.append(f"| {i} | {r['strategie']} | {r['train_n']} | {r['train_gemR']:+.2f} | {r['train_t']:.1f} | {r['test_n']} | {r['test_gemR']:+.2f} | {r['test_t']:.1f} | {r['rendement_totaal']:+.0f}% | {r['max_drawdown']:.0f}% |")
        if both:
            L += ['', 'Overtuigend in beide periodes (gesorteerd op laagste t-waarde):', '',
                  '| Strategie | Train gem. R (t) | Test gem. R (t) | Trades (train/test) | Rendement totaal | Max DD |', '|---|---|---|---|---|---|']
            for r in sorted(both, key=lambda r: min(r['train_t'], r['test_t']), reverse=True)[:15]:
                L.append(f"| {r['strategie']} | {r['train_gemR']:+.2f} ({r['train_t']:.1f}) | {r['test_gemR']:+.2f} ({r['test_t']:.1f}) | {r['train_n']}/{r['test_n']} | {r['rendement_totaal']:+.0f}% | {r['max_drawdown']:.0f}% |")
        L.append('')
    text = '\n'.join(L); (out / 'grid_report.md').write_text(text, encoding='utf-8'); print(text)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('folder')
    ap.add_argument('--timeframes', nargs='+', default=['1h', '4h', '1d'], choices=list(TF))
    ap.add_argument('--split', default='2025-01-01'); ap.add_argument('--out', default='grid_results')
    ap.add_argument('--fee', type=float, default=.004, help='fee per kant (crypto 0.004, ETF bv. 0.001)')
    ap.add_argument('--slip', type=float, default=.0005)
    a = ap.parse_args(); FEE, SLIP = a.fee, a.slip; run(a.folder, a.timeframes, a.split, a.out)
