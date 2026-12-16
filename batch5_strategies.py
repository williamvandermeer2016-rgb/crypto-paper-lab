"""Batch 5 (15 dec 2026): nieuwe strategieën uit TikTok-video's 30-38.

Alleen video 38 (fitztradez, 'Best 2026 ORB trading strategies') leverde nieuwe regels op:
- Fitz 8AM ORB  : range = 15m-candle 08:00-08:15 New York. Instap bij de eerste 5m-close boven de range-high
                  tussen 08:15 en 09:30 NY. Stop onder de range-low, doel 2R netto (engine-standaard).
- Fitz 18:00 ORB: range = eerste 5m-candle na 18:00 New York (heropening futures; in de video voor goud).
                  Instap bij de eerste 5m-close boven die high tussen 18:05 en 20:00 NY. Stop onder de candle-low.

Long-only (spot) benaderingen, ALLEEN BACKTEST. Eigen aannames (niet uit de bron): stop onder de range met
0,1 ATR buffer; venster 18:05-20:00 voor de 18:00-variant; doel 2R omdat de video alleen 'target higher' noemt.
Niet overgenomen: de tijd-exit om 9:30 uit de video (de engine kent alleen stop/doel); de short-kant.

Overlap (niet toegevoegd): video 30 = Soup 8AM IFVG, 32 = SLC Structure, 35 = TJR Liquidity (+1m BOS),
36 = Pat Support Range Retest / Pat Extreme SR, 37 en de 9:30-variant van 38 = TradeWithPat ORB.
Geen strategie: video 31 (beginnersstappen), 33 (teaser), 34 ('gebruik de 4h-timeframe').
"""
from batch3_strategies import NY, ny

NAMES = ['Fitz 8AM ORB', 'Fitz 18:00 ORB']
FAST = set()   # 5m-candles


def _orb(a, ts, start, end, window_end, A):
    """Range = candles [start, end); signaal = eerste 5m-close boven range-high binnen (end, window_end]."""
    if not end < ts <= window_end: return None
    rng = [x for x in a if start <= x[0] < end]
    if len(rng) != (end - start) // 300: return None           # range niet compleet
    hi = max(x[2] for x in rng); lo = min(x[3] for x in rng)
    after = [x for x in a if end <= x[0] < ts]
    if not after: return None
    r = after[-1]
    if any(x[4] > hi for x in after[:-1]): return None           # alleen de eerste uitbraak
    if not (r[4] > hi and r[4] > r[1]): return None
    return lo - .1 * A, None


def setup(name, a, ts, A):
    if name == 'Fitz 8AM ORB':
        s = _orb(a, ts, ny(ts, 8), ny(ts, 8, 15), ny(ts, 9, 30), A)
    elif name == 'Fitz 18:00 ORB':
        s = _orb(a, ts, ny(ts, 18), ny(ts, 18, 5), ny(ts, 20), A)
    else:
        raise ValueError(name)
    if not s: return None
    stop, target = s; p = a[-1][4]
    return (stop, target) if 0 < stop < p else None
