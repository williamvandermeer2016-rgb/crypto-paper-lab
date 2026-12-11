"""Backtest van de freqtrade-strategieën op hogere timeframes (standaard 1h en 4h), met en zonder kosten.

Gebruik: python backtest_ft.py data_1m --timeframes 1h 4h --out ft_results

Zelfde labregels als de andere bots: long-only, 1% risico per trade, max 3 open posities,
geen nieuwe entries na 3% dagverlies, doel 2R na kosten, instap op de open van de volgende candle,
stop gaat voor als stop en doel in dezelfde candle geraakt worden.
Scenario's: 'met kosten' (0,4% fee + 0,05% slippage per kant) en 'zonder kosten' (0/0).
Zonder kosten laat zien of een strategie überhaupt een voordeel heeft.
"""
import argparse, csv, math
from datetime import datetime, timezone
from pathlib import Path
import freqtrade_strategies as ft
from tiktok_strategies import aggregate

TF = {'5m': 300, '15m': 900, '30m': 1800, '1h': 3600, '2h': 7200, '4h': 14400, '1d': 86400}
SCENARIOS = {'met kosten': (.004, .0005), 'zonder kosten': (0.0, 0.0)}
WINDOW = 260      # candles historie per signaalberekening
WARMUP = 150      # eerste candles alleen voor opwarming indicatoren


def load(p):
    with p.open(encoding='utf-8-sig') as f:
        return [[int(r['time']), *[float(r[k]) for k in ('open', 'high', 'low', 'close', 'volume')]] for r in csv.DictReader(f)]


def signals(bars, name):
    """{candle-index: stop} voor alle candles waarop de strategie een instapsignaal geeft."""
    out = {}
    for i in range(WARMUP, len(bars) - 1):
        s = ft.signal(name, bars[max(0, i - WINDOW + 1):i + 1])
        if s: out[i] = s
    return out


def simulate(data, sigs, fee, slip, step):
    """data: {coin: bars}, sigs: {coin: {i: stop}}. Portefeuille over alle munten tegelijk."""
    times = sorted({b[0] for bars in data.values() for b in bars[WARMUP:]})
    idx = {c: {b[0]: i for i, b in enumerate(bars)} for c, bars in data.items()}
    cash = 1000.0; pos = {}; trades = []; peak = 1000.0; maxdd = 0.0; day = None; base = 1000.0; last_px = {}
    for t in times:
        # 1) instappen op de open van deze candle als de vorige candle een signaal gaf
        d = datetime.fromtimestamp(t, timezone.utc).date()
        eq = cash + sum(p['qty'] * last_px.get(c, p['entry']) for c, p in pos.items())
        if d != day: day = d; base = eq
        for c, bars in data.items():
            i = idx[c].get(t)
            if i is None or i == 0: continue
            stop = sigs[c].get(i - 1)
            if stop is None or c in pos or len(pos) >= 3 or eq <= base * .97: continue
            p = bars[i][1]
            if not 0 < stop < p: continue
            unit = p * (1 + slip) * (1 + fee); risk = unit - stop * (1 - slip) * (1 - fee)
            if risk <= 0: continue
            budget = min(cash, eq * .01 / risk * unit)
            if budget < 10: continue
            qty = budget / unit; target = (unit + 2 * risk) / ((1 - slip) * (1 - fee))
            cash -= budget
            pos[c] = dict(qty=qty, entry=p, cost=budget, stop=stop, target=target, risk_eur=qty * risk, opened=t)
        # 2) exits binnen deze candle (stop eerst, conservatief)
        for c in list(pos):
            i = idx[c].get(t)
            if i is None: continue
            _, o, h, l, cl, _ = data[c][i]; p = pos[c]; px = None
            if l <= p['stop']: px = min(o, p['stop']); why = 'stop'
            elif h >= p['target']: px = p['target']; why = 'target'
            if px is not None:
                proceeds = p['qty'] * px * (1 - slip) * (1 - fee); pnl = proceeds - p['cost']; cash += proceeds
                trades.append(dict(coin=c, opened=p['opened'], closed=t, pnl=pnl, R=pnl / p['risk_eur'], reason=why))
                del pos[c]
        # 3) equity en drawdown op slotkoers
        for c, bars in data.items():
            i = idx[c].get(t)
            if i is not None: last_px[c] = bars[i][4]
        eq = cash + sum(p['qty'] * last_px[c] for c, p in pos.items())
        peak = max(peak, eq); maxdd = max(maxdd, 1 - eq / peak)
    return eq, trades, maxdd


def stats(eq, trades, maxdd):
    pnl = [x['pnl'] for x in trades]; R = [x['R'] for x in trades]
    wins = [x for x in R if x > 0]; losses = [-x for x in R if x <= 0]
    gross_w = sum(x for x in pnl if x > 0); gross_l = -sum(x for x in pnl if x < 0)
    winrate = len(wins) / len(R) if R else 0
    payoff = (sum(wins) / len(wins)) / (sum(losses) / len(losses)) if wins and losses else 0
    kelly = winrate - (1 - winrate) / payoff if payoff else 0
    return dict(trades=len(R), rendement=eq / 10 - 100, winrate=winrate * 100,
                profit_factor=gross_w / gross_l if gross_l else float('inf') if gross_w else 0,
                max_drawdown=maxdd * 100, gem_R=sum(R) / len(R) if R else 0, kelly=kelly * 100)


def run(folder, tfs, out):
    raw = {p.stem.upper(): load(p) for p in sorted(Path(folder).glob('*.csv'))}
    if not raw: raise SystemExit('Geen CSV-bestanden gevonden in ' + str(folder))
    out = Path(out); out.mkdir(parents=True, exist_ok=True); rows = []; all_trades = []
    for tf in tfs:
        step = TF[tf]; data = {c: aggregate(a, step, 60) for c, a in raw.items()}
        data = {c: b for c, b in data.items() if len(b) > WARMUP + 10}
        start = max(b[WARMUP][0] for b in data.values()); end = min(b[-1][0] for b in data.values())
        bench = sum(next(x[4] for x in reversed(b) if x[0] <= end) / next(x[1] for x in b if x[0] >= start) for b in data.values()) / len(data)
        rows.append(dict(timeframe=tf, scenario='-', strategie='Benchmark (kopen en vasthouden)', trades=0,
                         rendement=(bench - 1) * 100, winrate=0, profit_factor=0, max_drawdown=0, gem_R=0, kelly=0))
        for name in ft.NAMES:
            sigs = {c: signals(b, name) for c, b in data.items()}
            for scen, (fee, slip) in SCENARIOS.items():
                eq, trades, dd = simulate(data, sigs, fee, slip, step)
                rows.append(dict(timeframe=tf, scenario=scen, strategie=name, **stats(eq, trades, dd)))
                all_trades += [dict(timeframe=tf, scenario=scen, strategie=name, **t) for t in trades]
            print(f'{tf} {name}: klaar', flush=True)
        period = f"{datetime.fromtimestamp(start, timezone.utc):%Y-%m-%d} t/m {datetime.fromtimestamp(end, timezone.utc):%Y-%m-%d}"
        print(f'{tf}: testperiode {period}, munten {", ".join(data)}', flush=True)
    for name, data_rows in (('ft_summary.csv', rows), ('ft_trades.csv', all_trades)):
        if data_rows:
            with (out / name).open('w', newline='', encoding='utf-8-sig') as f:
                w = csv.DictWriter(f, fieldnames=list(data_rows[0])); w.writeheader(); w.writerows(data_rows)
    lines = ['| TF | Scenario | Strategie | Trades | Rendement | Winrate | PF | Max DD | Gem. R | Kelly |', '|---|---|---|---|---|---|---|---|---|---|']
    for r in rows:
        pf = '∞' if r['profit_factor'] == float('inf') else f"{r['profit_factor']:.2f}"
        lines.append(f"| {r['timeframe']} | {r['scenario']} | {r['strategie']} | {r['trades']} | {r['rendement']:+.1f}% | {r['winrate']:.0f}% | {pf} | {r['max_drawdown']:.1f}% | {r['gem_R']:+.2f} | {r['kelly']:.0f}% |")
    report = '\n'.join(lines)
    (out / 'ft_report.md').write_text(report + '\n\nKelly = theoretisch optimaal risico per trade (gebruik hooguit 1/4 tot 1/2). Negatief = geen voordeel.\n', encoding='utf-8')
    print(report)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('folder'); ap.add_argument('--timeframes', nargs='+', default=['1h', '4h'], choices=list(TF))
    ap.add_argument('--out', default='ft_results'); a = ap.parse_args(); run(a.folder, a.timeframes, a.out)
