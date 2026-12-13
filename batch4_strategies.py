"""Batch 4 (11 dec 2026): nieuwe strategieën uit drie YouTube-transcripten.

- Percoco CHoCH FVG  : Craig Percoco 'scalping in 5 stappen' (15m POI + 1m change of character + 1m FVG in discount,
                       instap op het midden van de gap (CE), stop onder sweep, doel 1:4).
- TJR NY Open        : TJR 'updated strategy' = bestaande 'TJR Liquidity' + de nieuwe regels uit deze video:
                       alleen 9:30-11:00 New York en doel = eerstvolgende uur-high (draw on liquidity) i.p.v. vaste 2R.
- RSI Bullish Divergence : uit '22 strategieën' (hoofdstuk divergentie): lagere low in prijs, hogere low in RSI.

Long-only (spot) benaderingen, ALLEEN BACKTEST. Niet overgenomen: ES/NQ-correlatiefilter van TJR (vraagt twee
markten tegelijk), trailing-methodes die de bron niet uitlegt.
"""
from batch3_strategies import NY, ny, goal, bull_gaps, pivot_lows

NAMES = ['Percoco CHoCH FVG', 'TJR NY Open', 'RSI Bullish Divergence']
FAST = {'Percoco CHoCH FVG', 'TJR NY Open'}   # deze krijgen 1m-candles


def rsi_series(c, n=14):
    out = [50.0] * len(c)
    if len(c) <= n: return out
    d = [b - a for a, b in zip(c, c[1:])]
    g = sum(max(x, 0) for x in d[:n]) / n; l = sum(max(-x, 0) for x in d[:n]) / n
    for i in range(n, len(d)):
        g = (g * (n - 1) + max(d[i], 0)) / n; l = (l * (n - 1) + max(-d[i], 0)) / n
        out[i + 1] = 100 - 100 / (1 + g / l) if l else 100.0
    return out


def setup(name, a, ts, A):
    from tiktok_strategies import aggregate
    import tiktok_strategies as tik
    r = a[-1]; p = r[4]
    stop = target = None

    if name == 'Percoco CHoCH FVG':
        if not ny(ts, 3) <= ts <= ny(ts, 12): return None          # Londen + NY-ochtend (volume)
        q = aggregate(a, 900, 60)
        if len(q) < 20: return None
        # 1) 15m punt van interesse: een bullish 15m FVG waar prijs de laatste 30 minuten in tikte
        recent_low = min(x[3] for x in a[-30:])
        poi = [g for g in bull_gaps(q, len(q) - 16) if g[0] - .1 * A <= recent_low <= g[1]]
        if not poi: return None
        # 2) 1m sweep-low en change of character (close boven de laatste lagere high vóór die low)
        w = a[-45:]
        li = min(range(len(w) - 3), key=lambda i: w[i][3]); L = w[li][3]
        before = w[max(0, li - 20):li]
        if len(before) < 5: return None
        lower_high = max(x[2] for x in before[-8:])
        after = w[li + 1:-1]
        if not any(x[4] > lower_high for x in after): return None
        H = max(x[2] for x in w[li:])
        # 3) 1m bullish FVG in de opwaartse poot, midden (CE) in discount (<=50% van L..H)
        gaps = [g for g in bull_gaps(w, li + 2) if (g[0] + g[1]) / 2 <= L + .5 * (H - L)]
        if not gaps: return None
        lo, hi, j = gaps[-1]; ce = (lo + hi) / 2
        if any(x[4] < ce for x in w[j + 1:-1]): return None          # gap al ongeldig
        # 4) instap: prijs tikt het CE-niveau en sluit erboven
        if not (r[3] <= ce < p and p > r[1]): return None
        stop = L - .1 * A
        target = p + 4 * (p - stop)                                 # bron: vaste 1:4

    elif name == 'TJR NY Open':
        if not ny(ts, 9, 30) < ts <= ny(ts, 11): return None
        s = tik.setup('TJR Liquidity', a, ts)
        if not s: return None
        stop = s[0]
        highs = [x[2] for x in aggregate(a, 3600, 60)[-12:]] + [x[2] for x in aggregate(a, 900, 60)[-16:]]
        target = goal(highs, p, stop)                               # draw on liquidity, anders 2R

    elif name == 'RSI Bullish Divergence':
        w = a[-80:]; c = [x[4] for x in a]; rs = rsi_series(c)[-80:]
        pl = pivot_lows(w[:-1], 3)
        if len(pl) < 2: return None
        i1, i2 = pl[-2], pl[-1]
        if not (len(w) - 1 - i2 <= 10 and i2 - i1 >= 5): return None
        if not (w[i2][3] < w[i1][3] and rs[i2] > rs[i1] + 2 and rs[i1] < 35): return None
        if not (p > w[i2][2] and p > r[1] and all(x[4] <= w[i2][2] for x in w[i2 + 1:-1])): return None
        stop = w[i2][3] - .2 * A
        target = goal([max(x[2] for x in w[i1:i2 + 1])] + [x[2] for x in w[i2:]], p, stop)

    else:
        raise ValueError(name)
    return (stop, target) if stop is not None and 0 < stop < p and (target is None or target > p) else None
