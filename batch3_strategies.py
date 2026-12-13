"""Batch 3 (11 dec 2026): nieuwe strategieën uit video's 22–29, artikelen en YouTube-transcripten.

Allemaal long-only (spot) benaderingen op 5m-candles en voorlopig ALLEEN BACKTEST.
Shortvoorbeelden uit de bron zijn gespiegeld naar longlogica (eigen aanpassing, geen exacte kopie).
Doelen: het structurele doel uit de bron als dat minstens ±2R oplevert, anders None (= de engine
gebruikt dan 2R netto). Zie docs/Claude_overdracht_Crypto_Paper_Lab.md (batch 3) voor bronnen/aannames.
"""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

NAMES = ['QB VWAP Bounce', 'ICT Judas Swing', 'ICT Silver Bullet', 'Double Bottom',
         'Order Block Retest', 'Hammer Reversal', 'Pat Support Range Retest',
         'Daily Open Sweep FVG', 'Fib Golden Zone FVG', 'Daily Pivot Bounce', 'Pat ORB FVG Fib']
NY = ZoneInfo('America/New_York')


def ny(ts, h, m=0, days=0):
    d = datetime.fromtimestamp(ts, NY).date() + timedelta(days=days)
    return int(datetime.combine(d, time(h, m), NY).timestamp())


def goal(levels, p, stop, k=2.2):
    """Eerste structurele doel boven p dat minstens ~2R oplevert (ruimte voor kosten); anders None = 2R."""
    r = p - stop
    ok = sorted(x for x in levels if x and x >= p + k * r)
    return ok[0] if ok else None


def bull_gaps(a, start=2):
    """Bullish fair value gaps: low van candle j boven high van candle j-2. Geeft (onder, boven, j)."""
    return [(a[j - 2][2], a[j][3], j) for j in range(max(2, start), len(a)) if a[j][3] > a[j - 2][2]]


def pivot_lows(a, k=3):
    # links mag gelijk zijn (gedeelde wick), rechts moet hoger zijn
    return [i for i in range(k, len(a) - k)
            if all(a[i][3] <= a[j][3] for j in range(i - k, i)) and all(a[i][3] < a[j][3] for j in range(i + 1, i + k + 1))]


def pivot_highs(a, k=2):
    return [i for i in range(k, len(a) - k)
            if all(a[i][2] > a[j][2] for j in range(i - k, i + k + 1) if j != i)]


def setup(name, a, ts, A):
    from tiktok_strategies import aggregate
    import bot
    r = a[-1]; p = r[4]; prev = a[-2]; bull = p > r[1]
    stop = target = None

    if name == 'QB VWAP Bounce':
        # QuantBuilder tierlist (video 24, B-tier): pullback naar sessie-VWAP in een opwaartse sessie.
        s = ny(ts, 9, 30)
        if not s + 1800 < ts <= s + 6 * 3600 + 1800: return None
        sess = [x for x in a if x[0] >= s]
        vol = sum(x[5] for x in sess)
        if len(sess) < 7 or vol <= 0: return None
        vw = sum((x[2] + x[3] + x[4]) / 3 * x[5] for x in sess) / vol
        trend = sum(x[4] > vw for x in sess[-7:-1]) >= 4 and bot.ema([x[4] for x in a], 20) > bot.ema([x[4] for x in a[:-6]], 20)
        if not (trend and r[3] <= vw + .1 * A and p > vw and bull): return None
        stop = min(r[3], vw) - .2 * A

    elif name == 'ICT Judas Swing':
        # Valse beweging onder de Aziatische range in de Londen-open (02–05 NY), daarna terug boven midnight open.
        mid = ny(ts, 0, 0)
        if not mid + 2 * 3600 < ts <= mid + 5 * 3600: return None
        asia = [x for x in a if mid - 4 * 3600 <= x[0] < mid]
        today = [x for x in a if x[0] >= mid]
        if len(asia) != 48 or not today: return None
        lo = min(x[3] for x in asia); hi = max(x[2] for x in asia); mopen = today[0][1]
        london = [x for x in a if x[0] >= mid + 2 * 3600]
        if not any(x[3] < lo for x in london): return None
        level = max(lo, mopen)
        if not (prev[4] <= level < p and bull): return None
        stop = min(x[3] for x in london) - .1 * A
        target = goal([hi], p, stop)

    elif name == 'ICT Silver Bullet':
        # 10:00–11:00 NY: sweep van het low van het voorgaande uur, daarna bullish FVG en instap bij terugtest.
        s = ny(ts, 10, 0)
        if not s + 900 < ts <= s + 3600: return None
        before = [x for x in a if s - 3600 <= x[0] < s]
        win = [x for x in a if x[0] >= s]
        if len(before) != 12 or len(win) < 4: return None
        liq = min(x[3] for x in before)
        sw = [i for i, x in enumerate(win) if x[3] < liq]
        if not sw: return None
        k = sw[0]; low = min(x[3] for x in win[k:])
        gaps = [g for g in bull_gaps(win, k + 2) if g[2] < len(win) - 1]
        if not gaps: return None
        g0, g1, _ = gaps[-1]
        if not (r[3] <= g1 and p >= g0 and bull and p > liq): return None
        stop = low - .1 * A
        target = goal([max(x[2] for x in a if ny(ts, 9, 30) - 3600 <= x[0] < ts)], p, stop)

    elif name == 'Double Bottom':
        # Gespiegelde Double Top (tierlist C-tier): twee gelijke lows, close boven de neklijn.
        w = a[-60:]
        lows = pivot_lows(w[:-1], 3)
        for j in range(len(lows) - 1, 0, -1):
            i2 = lows[j]; i1 = lows[j - 1]
            if len(w) - 1 - i2 > 30 or i2 - i1 < 6: continue
            l1, l2 = w[i1][3], w[i2][3]
            if abs(l1 - l2) > .3 * A: continue
            neck = max(x[2] for x in w[i1:i2 + 1]); bottom = min(l1, l2)
            if neck - bottom < 1.5 * A or any(x[3] < bottom - .1 * A for x in w[i2 + 1:-1]): continue
            if not prev[4] <= neck < p: continue
            stop = bottom - .1 * A
            target = goal([neck + (neck - bottom)], p, stop)
            break

    elif name == 'Order Block Retest':
        # Tierlist F-tier: laatste bearish candle vóór een impuls die structuur breekt; instap bij terugkeer.
        n = len(a)
        for j in range(n - 2, max(25, n - 40), -1):
            if a[j][4] <= max(x[2] for x in a[j - 20:j]): continue           # BOS: close boven swing high
            obs = [i for i in range(j - 1, j - 6, -1) if a[i][4] < a[i][1]]
            if not obs: continue
            ob = a[obs[0]]
            if a[j][4] - ob[3] < 2 * A: continue                               # echte impuls
            after = a[j + 1:-1]
            if any(x[4] < ob[3] for x in after): break
            if not (r[3] <= ob[2] and p > ob[2] and bull): break
            stop = ob[3] - .1 * A
            target = goal([max(x[2] for x in a[j:-1])], p, stop)
            break

    elif name == 'Hammer Reversal':
        # Video 26 (hanging man) gespiegeld: hamer na duidelijke daling, volgende candle sluit boven de hamer.
        h = prev; body = abs(h[4] - h[1]); lower = min(h[1], h[4]) - h[3]; upper = h[2] - max(h[1], h[4])
        rng = h[2] - h[3]
        decline = a[-10][4] - a[-3][4] >= 2 * A and h[3] <= min(x[3] for x in a[-22:-2])
        hammer = rng > 0 and lower >= 2 * max(body, .05 * rng) and upper <= .35 * rng
        if not (decline and hammer and p > h[2] and bull): return None
        stop = h[3] - .1 * A
        target = goal([max(x[2] for x in a[-22:-2])], p, stop)

    elif name == 'Pat Support Range Retest':
        # Video 27: daling in steun, 15m-candle op de steun = range; breakout boven range-high, retest, long.
        f = aggregate(a, 900, 300)
        if len(f) < 60: return None
        for k in range(len(f) - 2, len(f) - 14, -1):
            c = f[k]
            if c[3] > min(x[3] for x in f[k - 48:k]) or f[k - 8][4] - c[4] < 2 * A: continue
            hi, lo = c[2], c[3]
            after = [x for x in a if x[0] >= c[0] + 900]
            if len(after) < 3 or any(x[4] < lo for x in after): break
            br = [i for i, x in enumerate(after[:-1]) if x[4] > hi]
            if not br: break
            if not (r[3] <= hi + .15 * A and p > hi and bull): break
            stop = lo - .1 * A
            target = goal([max(x[2] for x in f[k - 48:k])], p, stop)
            break

    elif name == 'Daily Open Sweep FVG':
        # YouTube 'top 3' #2: gisteren groene dagcandle; vandaag sweep onder de dagopen (UTC), 30m-BOS met
        # body-close, bullish FVG, instap bij terugtest; doel high van gisteren.
        d0 = ts // 86400 * 86400
        y = [x for x in a if d0 - 86400 <= x[0] < d0]; today = [x for x in a if x[0] >= d0]
        if len(y) != 288 or len(today) < 12 or y[-1][4] <= y[0][1]: return None
        dopen = today[0][1]
        sw = [i for i, x in enumerate(today) if x[3] < dopen]
        if not sw: return None
        k = min(range(len(today)), key=lambda i: today[i][3])            # laagste punt van de sweep
        if today[k][3] >= dopen: return None
        t30 = aggregate([x for x in today if x[0] >= today[k][0] // 1800 * 1800], 1800, 300)
        ref = max(x[2] for x in today[max(0, k - 12):k + 1])            # laatste high vóór/rond de sweep
        if not any(x[4] > ref for x in t30): return None                 # 30m body sluit boven het high
        gaps = [g for g in bull_gaps(today, k + 2) if g[2] < len(today) - 1]
        if not gaps: return None
        g0, g1, _ = gaps[-1]
        if not (r[3] <= g1 and p >= g0 and bull): return None
        stop = today[k][3] - .1 * A
        target = goal([max(x[2] for x in y)], p, stop)

    elif name == 'Fib Golden Zone FVG':
        # YouTube 'top 3' #3: impuls low→high, golden zone 0,618–0,79, bullish FVG in die zone.
        for i in range(len(a) - 4, max(26, len(a) - 32), -1):
            if a[i][2] <= max(x[2] for x in a[i - 2:i] + a[i + 1:i + 3]): continue
            seg = a[i - 24:i + 1]; li = min(range(len(seg)), key=lambda q: seg[q][3])
            high = a[i][2]; low = seg[li][3]; span = high - low
            if span < 3 * A: continue
            upper = high - .618 * span; lower = high - .79 * span
            gaps = [g for g in bull_gaps(seg, li + 2) if g[0] < upper and g[1] > lower]
            if not gaps: continue
            g0, g1, _ = gaps[-1]
            if any(x[4] < lower - .2 * A for x in a[i + 1:-1]): continue
            if not (r[3] <= min(upper, g1) and r[3] >= lower - .2 * A and p > max(r[1], lower) and p >= g0): continue
            stop = lower - .2 * A
            target = goal([high], p, stop)
            break

    elif name == 'Daily Pivot Bounce':
        # DEGIRO 'daily pivot': klassieke pivots van gisteren (UTC); afwijzing van S1 of P, doel volgende niveau.
        d0 = ts // 86400 * 86400
        y = [x for x in a if d0 - 86400 <= x[0] < d0]
        if len(y) != 288: return None
        H = max(x[2] for x in y); L = min(x[3] for x in y); C = y[-1][4]
        P = (H + L + C) / 3; S1 = 2 * P - H; R1 = 2 * P - L; R2 = P + (H - L)
        for lvl in (S1, P):
            if prev[4] > lvl and r[3] <= lvl + .1 * A and p > lvl and bull:
                stop = min(r[3], lvl) - .3 * A
                target = goal([P, R1, R2], p, stop)
                break

    elif name == 'Pat ORB FVG Fib':
        # Video 28: 9:30-range (15m), breakout, FVG in de breakoutpoot, terugval naar 'discount' (≤50%).
        s = ny(ts, 9, 30)
        if not s + 1800 < ts <= s + 3 * 3600: return None
        opening = [x for x in a if s <= x[0] < s + 900]
        after = [x for x in a if x[0] >= s + 900]
        if len(opening) != 3 or len(after) < 4: return None
        hi = max(x[2] for x in opening); lo = min(x[3] for x in opening)
        br = [i for i, x in enumerate(after) if x[4] > hi]
        if not br or br[0] >= len(after) - 2: return None
        top_i = max(range(br[0], len(after) - 1), key=lambda i: after[i][2])
        leg_hi = after[top_i][2]; mid = (leg_hi + lo) / 2
        seq = opening + after[:top_i + 1]
        gaps = [g for g in bull_gaps(seq) if g[1] > hi - (hi - lo)]
        if not gaps or any(x[4] < lo for x in after[:-1]): return None
        g0, g1, _ = gaps[-1]
        if not (r[3] <= min(mid, g1) and p > max(lo, g0) and bull and r[0] > after[top_i][0]): return None
        stop = lo - .1 * A
        target = goal([leg_hi], p, stop)
    else:
        raise ValueError(name)
    return (stop, target) if stop is not None and 0 < stop < p and (target is None or target > p) else None
