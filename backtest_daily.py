"""Backtest van LANGZAME strategieen op dagkoersen, over meerdere jaren en veel munten (dec 2026).

Waarom: de backtest van dec 2026 liet zien dat de snelle (1m/5m) TikTok-strategieen ook zonder kosten verliezen.
Voor trendvolgen op dag/week-basis bestaat meer onderzoek en wegen kosten veel minder (weinig trades).

Strategieen (bewust weinig en eenvoudig, met vaste standaardinstellingen uit de literatuur, niet getuned):
- Kopen en vasthouden          : alle munten gelijk verdeeld, 1x per maand herverdeeld (benchmark)
- BTC vasthouden               : alleen BTC (benchmark)
- SMA-filter N                 : per munt in bezit als dagslot > gemiddelde van N dagen, anders cash (N=50,100,200)
- Momentum N                   : per munt in bezit als het rendement over N dagen > 0 (N=30,90)
- Top-K momentum + BTC-filter  : 1x per week de K munten met het hoogste 30-dagenrendement, alleen als BTC > SMA200
- Turtle 20/10                 : instap bij slot boven hoogste slot van 20 dagen, uit bij slot onder laagste van 10

Uitvoering: signaal op de dagslot, handelen op de opening van de volgende dag, kosten per kant + 0,05% slippage.
Portefeuille: gelijk gewicht per munt die meedoet; alleen gehandeld als er munten bij komen of af gaan (munten die later zijn genoteerd doen mee vanaf dag 200).
Zoek-/controleperiode: rapport per periode en per jaar, zodat je ziet of iets blijft werken.

Munten die van de beurs verdwijnen (zoals LUNA) gelden als verkocht tegen hun laatste slot.

Gebruik: python backtest_daily.py data_1d --fee 0.001 --split 2023-01-01
"""
import argparse, csv, math
from datetime import datetime, timezone
from pathlib import Path

SLIP = .0005


def load(folder):
    data = {}
    for p in sorted(Path(folder).glob('*.csv')):
        rows = []
        with p.open(encoding='utf-8-sig') as f:
            for r in csv.DictReader(f): rows.append((int(r['time']) // 86400 * 86400, float(r['open']), float(r['close'])))
        if len(rows) > 250: data[p.stem] = {t: (o, c) for t, o, c in rows}
    days = sorted({t for d in data.values() for t in d})
    return data, days


def sma(v, n): return sum(v[-n:]) / n if len(v) >= n else None


# ---- signalen: geven per dag {munt: gewicht} terug (som <= 1); None = huidige houden ----
def eligible(hist, n=200): return [c for c, h in hist.items() if len(h) >= n and c not in ENDED]


ENDED = set()   # munten zonder data meer op de huidige dag (gevuld door simulate)


def s_hold(hist, day_i, state):
    if day_i % 30: return None
    cs = eligible(hist); return {c: 1 / len(cs) for c in cs} if cs else {}


def s_btc(hist, day_i, state): return {'BTC': 1.0} if 'BTC' in hist and len(hist['BTC']) >= 200 else {}


def make_sma(n):
    def f(hist, day_i, state):
        cs = eligible(hist)
        if not cs: return {}
        return {c: 1 / len(cs) for c in cs if hist[c][-1] > sma(hist[c], n)}
    return f


def make_mom(n):
    def f(hist, day_i, state):
        cs = eligible(hist)
        if not cs: return {}
        return {c: 1 / len(cs) for c in cs if hist[c][-1] > hist[c][-1 - n]}
    return f


def make_topk(k, look=30):
    def f(hist, day_i, state):
        if day_i % 7: return None
        if 'BTC' not in hist or len(hist['BTC']) < 200 or hist['BTC'][-1] <= sma(hist['BTC'], 200): return {}
        cs = sorted(eligible(hist), key=lambda c: hist[c][-1] / hist[c][-1 - look], reverse=True)[:k]
        cs = [c for c in cs if hist[c][-1] > hist[c][-1 - look]]
        return {c: 1 / k for c in cs}
    return f


def make_turtle(n_in=20, n_out=10):
    def f(hist, day_i, state):
        cs = eligible(hist); held = state.setdefault('held', set())
        for c in cs:
            h = hist[c]
            if c not in held and h[-1] > max(h[-1 - n_in:-1]): held.add(c)
            elif c in held and h[-1] < min(h[-1 - n_out:-1]): held.discard(c)
        held &= set(cs)
        return {c: 1 / len(cs) for c in held} if cs else {}
    return f


s_turtle = make_turtle(20, 10)


STRATEGIES = {
    'Kopen en vasthouden': s_hold, 'BTC vasthouden': s_btc,
    'SMA-filter 50': make_sma(50), 'SMA-filter 100': make_sma(100), 'SMA-filter 200': make_sma(200),
    'Momentum 30d': make_mom(30), 'Momentum 90d': make_mom(90),
    'Top-3 momentum + BTC-filter': make_topk(3), 'Top-5 momentum + BTC-filter': make_topk(5),
    'Turtle 20/10': s_turtle, 'Turtle 30/15': make_turtle(30, 15), 'Turtle 55/20': make_turtle(55, 20),
}


def simulate(data, days, strat, fee):
    """Dagelijkse simulatie; geeft lijst (dag, waarde) en aantal transacties terug."""
    hist = {}; weights = {}; value = 1.0; curve = []; trades = 0; state = {}; pending = None; turnover_cost = 0
    last_day = {c: max(s) for c, s in data.items()}
    for i, d in enumerate(days):
        # 1) open: voer het gisteren besloten gewicht uit (tegen opening, met kosten)
        if pending is not None and set(pending) == set(weights): pending = None   # zelfde munten: niet bijsturen
        if pending is not None:
            changed = sum(abs(pending.get(c, 0) - weights.get(c, 0)) for c in set(pending) | set(weights))
            if changed > 1e-9:
                cost = changed * (fee + SLIP); value *= (1 - cost); turnover_cost += cost
                trades += len(set(pending) ^ set(weights))   # gekochte + verkochte munten
                weights = dict(pending)
            pending = None
        # munt verdwenen van de beurs (geen data meer): positie geldt als verkocht tegen de laatste slot
        gone = [c for c in weights if d not in data[c] and d > last_day[c]]
        for c in gone: weights.pop(c); trades += 1
        # 2) open -> slot rendement van de dag op de posities (vanaf opening, want we kochten op de opening)
        ret = 0.0
        for c, w in weights.items():
            oc = data[c].get(d)
            if oc: ret += w * (oc[1] / oc[0] - 1)
        value *= 1 + ret
        # gewichten drijven mee met de koers
        if weights and 1 + ret > 0:
            weights = {c: w * (data[c][d][1] / data[c][d][0] if d in data[c] else 1) / (1 + ret) for c, w in weights.items()}
        # 3) historie bijwerken en nieuw signaal op de slot
        ENDED.clear(); ENDED.update(c for c in hist if d > last_day[c])
        for c, s in data.items():
            if d in s: hist.setdefault(c, []).append(s[d][1])
        new = strat(hist, i, state)
        if new is not None: pending = new
        # overnachting: rendement van slot naar volgende opening hoort ook bij de posities
        if i + 1 < len(days):
            nd = days[i + 1]; gap = 0.0
            for c, w in weights.items():
                if d in data[c] and nd in data[c]: gap += w * (data[c][nd][0] / data[c][d][1] - 1)
            value *= 1 + gap
        curve.append((d, value))
    return curve, trades


def stats(curve, a, b):
    seg = [(d, v) for d, v in curve if a <= d < b]
    if len(seg) < 30: return None
    v0, v1 = seg[0][1], seg[-1][1]; years = (seg[-1][0] - seg[0][0]) / 86400 / 365.25
    peak = 0; mdd = 0
    for _, v in seg: peak = max(peak, v); mdd = max(mdd, 1 - v / peak)
    rets = [seg[i][1] / seg[i - 1][1] - 1 for i in range(1, len(seg))]
    mu = sum(rets) / len(rets); sd = (sum((r - mu) ** 2 for r in rets) / len(rets)) ** .5
    return dict(total=v1 / v0 - 1, cagr=(v1 / v0) ** (1 / years) - 1 if years > 0 else 0, mdd=mdd,
                sharpe=mu / sd * math.sqrt(365) if sd else 0)


def utc(t): return datetime.fromtimestamp(t, timezone.utc)


def ts(s): return int(datetime.fromisoformat(s).replace(tzinfo=timezone.utc).timestamp())


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('folder'); ap.add_argument('--fee', type=float, default=.001)
    ap.add_argument('--split', default='2023-01-01'); a = ap.parse_args()
    data, days = load(a.folder); split = ts(a.split)
    print(f'Munten: {len(data)} ({", ".join(sorted(data))})'); print(f'Periode: {utc(days[0]):%Y-%m-%d} t/m {utc(days[-1]):%Y-%m-%d}, kosten per kant {a.fee*100:.2f}% + slippage {SLIP*100:.2f}%')
    years = sorted({utc(d).year for d in days})
    res = {}
    for name, f in STRATEGIES.items(): res[name] = simulate(data, days, f, a.fee)
    def pct(x): return f'{x*100:+.0f}%' if x is not None else '-'
    print(f'\n=== GEHEEL / ZOEK (< {a.split}) / CONTROLE (>= {a.split}) ===')
    print(f'{"Strategie":30} {"trans.":>6} | {"jaarrend.":>9} {"max daling":>10} {"sharpe":>6} | {"zoek/jr":>8} {"ctrl/jr":>8} {"ctrl daling":>11}')
    for name, (curve, n) in res.items():
        g = stats(curve, 0, 10**12); z = stats(curve, 0, split); c = stats(curve, split, 10**12)
        print(f'{name:30} {n:6} | {pct(g["cagr"]):>9} {pct(-g["mdd"]):>10} {g["sharpe"]:6.2f} | '
              f'{pct(z and z["cagr"]):>8} {pct(c and c["cagr"]):>8} {pct(c and -c["mdd"]):>11}')
    print('\n=== RENDEMENT PER JAAR ===')
    print(f'{"Strategie":30} ' + ' '.join(f'{y:>7}' for y in years))
    for name, (curve, n) in res.items():
        row = []
        for y in years:
            s = stats(curve, ts(f'{y}-01-01'), ts(f'{y+1}-01-01')); row.append(pct(s and s['total']))
        print(f'{name:30} ' + ' '.join(f'{x:>7}' for x in row))


if __name__ == '__main__': main()
