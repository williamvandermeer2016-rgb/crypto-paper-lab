"""Wanneer werkt een strategie wel en wanneer niet? Analyse van alle trades uit grid_backtest.py.

Gebruik: python regime_analysis.py grid_results/grid_trades.csv data_1m --split 2025-01-01 --out grid_results

Per trade wordt vastgelegd:
- uur      : tijdblok van de instap in Nederlandse tijd (alleen 1h/4h; blokken van 4 uur)
- weekdag  : maandag t/m zondag (NL)
- trend    : BTC-dagslot boven of onder SMA200 (stijgende / dalende markt)
- volatiliteit: BTC 30-daagse beweeglijkheid hoog of laag (t.o.v. mediaan van het jaar ervoor)
- munttrend: de munt zelf boven of onder zijn eigen SMA200 (dag)
Telkens gemeten op de laatst GESLOTEN dag vóór de instap (geen kijken in de toekomst).

Eerlijkheid: met zoveel uitsplitsingen vind je altijd wel iets door toeval. Daarom telt een
omstandigheid alleen als 'robuust' als ze in de TRAINING én de TEST beter is dan de familie gemiddeld,
positief is, en genoeg trades heeft. Gebruik de uitkomst als idee voor een nieuwe strategie,
die daarna zelf opnieuw getest moet worden.
"""
import argparse, bisect, csv, math, statistics
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from backtest_ft import load
from tiktok_strategies import aggregate
from grid_backtest import base_step

NL = ZoneInfo('Europe/Amsterdam')
DAGEN = ['ma', 'di', 'wo', 'do', 'vr', 'za', 'zo']
MIN_TRAIN, MIN_TEST = 60, 30


def daily_features(bars):
    """{dagstart: (boven_sma200, vol30)} op basis van gesloten dagcandles."""
    c = [b[4] for b in bars]; out = {}
    rets = [0] + [math.log(c[i] / c[i - 1]) for i in range(1, len(c))]
    for i in range(200, len(c)):
        sma = sum(c[i - 199:i + 1]) / 200; vol = statistics.pstdev(rets[i - 29:i + 1]) * math.sqrt(365)
        out[bars[i][0]] = (c[i] > sma, vol)
    return out


def run(trades_csv, folder, split, out, anchor='BTC'):
    split_ts = int(datetime.fromisoformat(split).replace(tzinfo=timezone.utc).timestamp())
    daily = {}
    for p in sorted(Path(folder).glob('*.csv')):
        a = load(p); daily[p.stem.upper()] = aggregate(a, 86400, base_step(a))
    feats = {c: daily_features(b) for c, b in daily.items()}
    btc = feats[anchor]; days = sorted(btc)
    vol_regime = {}
    for i, d in enumerate(days):                                   # hoog/laag t.o.v. mediaan vorig jaar
        hist = [btc[x][1] for x in days[max(0, i - 365):i]] or [btc[d][1]]
        vol_regime[d] = 'hoog' if btc[d][1] > statistics.median(hist) else 'laag'

    def feat(coin, ts, tf):
        k = bisect.bisect_left(days, ts // 86400 * 86400); d = days[k - 1] if k else None   # laatst gesloten dag vóór instap
        f = {}
        if d in btc: f['trend'] = f'{anchor} stijgend (>SMA200)' if btc[d][0] else f'{anchor} dalend (<SMA200)'; f['volatiliteit'] = 'volatiliteit ' + vol_regime[d]
        if coin in feats and d is not None and d in feats[coin]: f['munttrend'] = 'munt >SMA200' if feats[coin][d][0] else 'munt <SMA200'
        t = datetime.fromtimestamp(ts, NL); f['weekdag'] = DAGEN[t.weekday()]
        if tf in ('1h', '4h'): f['uur'] = f'{t.hour // 4 * 4:02d}-{t.hour // 4 * 4 + 4:02d}u'
        return f

    # agg[(tf, familie)][(kenmerk, waarde)][periode] = [som R, n]
    agg = defaultdict(lambda: defaultdict(lambda: {'train': [0.0, 0, 0.0], 'test': [0.0, 0, 0.0]}))
    total = defaultdict(lambda: {'train': [0.0, 0, 0.0], 'test': [0.0, 0, 0.0]})
    glob = defaultdict(lambda: {'train': [0.0, 0, 0.0], 'test': [0.0, 0, 0.0]})
    with open(trades_csv, encoding='utf-8') as f:
        for r in csv.DictReader(f):
            ts = int(r['opened']); R = float(r['R']); per = 'train' if ts < split_ts else 'test'; key = (r['timeframe'], r['familie'])
            total[key][per][0] += R; total[key][per][1] += 1; total[key][per][2] += R * R
            for k, v in feat(r['munt'], ts, r['timeframe']).items():
                a = agg[key][(k, v)][per]; a[0] += R; a[1] += 1; a[2] += R * R
                g = glob[(r['timeframe'], k, v)][per]; g[0] += R; g[1] += 1; g[2] += R * R

    avg = lambda x: x[0] / x[1] if x[1] else 0

    def tval(x, overlap=4):
        """t-waarde; n gedeeld door 4 omdat de 4 varianten per familie (2 stops x 2 filters) grotendeels dezelfde trades doen."""
        n = x[1] / overlap
        if x[1] < 2 or n < 2: return 0
        m = x[0] / x[1]; var = max(x[2] / x[1] - m * m, 1e-12)
        return m / (var ** .5 / n ** .5)
    L = ['# Wanneer werkt het wel en niet?', '', f'Training vóór {split}, test vanaf {split}. Gem. R per trade, met kosten.', '',
         '## Algemeen beeld (alle strategieën samen)', '', '| TF | Kenmerk | Waarde | Train gem. R (n) | Test gem. R (n) |', '|---|---|---|---|---|']
    for (tf, k, v), p in sorted(glob.items()):
        L.append(f"| {tf} | {k} | {v} | {avg(p['train']):+.3f} ({p['train'][1]}) | {avg(p['test']):+.3f} ({p['test'][1]}) |")
    rob = []; rows = []
    for key, buckets in agg.items():
        base_tr, base_te = avg(total[key]['train']), avg(total[key]['test'])
        for (k, v), p in buckets.items():
            tr, te = avg(p['train']), avg(p['test'])
            rows.append(dict(timeframe=key[0], familie=key[1], kenmerk=k, waarde=v, train_gemR=round(tr, 4), train_n=p['train'][1], train_t=round(tval(p['train']), 2),
                             test_gemR=round(te, 4), test_n=p['test'][1], test_t=round(tval(p['test']), 2), familie_train=round(base_tr, 4), familie_test=round(base_te, 4)))
            if p['train'][1] >= MIN_TRAIN and p['test'][1] >= MIN_TEST and tval(p['train']) >= 2 and tval(p['test']) >= 2 and tr > base_tr and te > base_te:
                rob.append((min(tr, te), key, k, v, tr, te, p, base_tr, base_te))
    L += ['', f'## Robuuste combinaties (t ≥ 2 én beter dan de familie, in training én test; ≥{MIN_TRAIN}/{MIN_TEST} trades)', '',
          f'{len(rob)} van {len(rows)} combinaties voldoen.', '',
          '| TF | Familie | Alleen als… | Train gem. R (n) | Test gem. R (n) | Familie zonder filter (train/test) |', '|---|---|---|---|---|---|']
    for _, key, k, v, tr, te, p, btr, bte in sorted(rob, reverse=True)[:40]:
        L.append(f"| {key[0]} | {key[1]} | {v} | {tr:+.2f} ({p['train'][1]}) | {te:+.2f} ({p['test'][1]}) | {btr:+.2f} / {bte:+.2f} |")
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    with (out / 'regime_summary.csv').open('w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    text = '\n'.join(L) + '\n\nLet op: aantallen tellen trades van alle varianten binnen een familie (overlap). Een robuuste combinatie is een IDEE voor een nieuwe strategie, geen bewijs.\n'
    (out / 'regime_report.md').write_text(text, encoding='utf-8'); print(text)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('trades'); ap.add_argument('folder')
    ap.add_argument('--split', default='2025-01-01'); ap.add_argument('--out', default='grid_results')
    ap.add_argument('--anchor', default='BTC', help='marktgraadmeter voor trend/volatiliteit (BTC of SPY)')
    a = ap.parse_args(); run(a.trades, a.folder, a.split, a.out, a.anchor)
