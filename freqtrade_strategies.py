"""Vijf strategieën uit github.com/freqtrade/freqtrade-strategies, omgezet naar long-only instapsignalen.

Alleen voor de historische backtest (BACKTEST_ONLY), net als extra_strategies.py.

Wat is overgenomen: de INSTAPREGELS (indicatoren, drempels, timeframe) met de standaardparameters
uit de originele bestanden.
Wat is NIET overgenomen: de freqtrade ROI-tabel, vaste stoploss (-10% t/m -34%) en exit-signalen.
Die passen niet in de labregels (max 1% risico, minimaal 2R na kosten). Exits volgen daarom de
gezamenlijke regels: stop onder ATR/recente low, doel = 2R (berekend in tiktok_strategies.cycle).
Indicatoren zijn in puur Python nagebouwd (geen TA-Lib); kleine afwijkingen t.o.v. TA-Lib zijn mogelijk,
vooral bij de hamer-candle (benadering) en de opwarming van EMA's.
"""
NAMES = ['FT Strategy001', 'FT Strategy002', 'FT Strategy003', 'FT HLHB', 'FT Bandtastic']
SOURCE = {
    'FT Strategy001': 'Strategy001.py (5m): EMA20 kruist boven EMA50 + groene Heikin-Ashi boven EMA20',
    'FT Strategy002': 'Strategy002.py (5m): RSI<30, Stoch slowK<20, close onder Bollinger 2σ, hamer-candle',
    'FT Strategy003': 'Strategy003.py (5m): RSI<28, MFI<16, onder SMA40, EMA-trend of EMA5/10-kruising, fastD>fastK',
    'FT HLHB': 'hlhb.py (origineel 4h, hier 1h): RSI(10, hl2) en EMA5/EMA10 kruisen omhoog, ADX>25',
    'FT Bandtastic': 'Bandtastic.py (15m, standaardparameters): close onder Bollinger 1σ op typical price',
}


# ---------- indicatoren (puur Python) ----------
def ema_series(v, n):
    k = 2 / (n + 1); out = [v[0]]
    for x in v[1:]: out.append(out[-1] + (x - out[-1]) * k)
    return out


def crossed_above(a, b):
    """a en b zijn reeksen; True als a op de laatste candle van onder naar boven b kruist."""
    return a[-2] <= b[-2] and a[-1] > b[-1]


def heikin_ashi_last(a):
    ho = (a[0][1] + a[0][4]) / 2; hc = sum(a[0][1:5]) / 4
    for r in a[1:]:
        ho = (ho + hc) / 2; hc = (r[1] + r[2] + r[3] + r[4]) / 4
    return ho, hc


def _fastk(a, n=5):
    w = a[-n:]; hh = max(x[2] for x in w); ll = min(x[3] for x in w)
    return 100 * (a[-1][4] - ll) / (hh - ll) if hh > ll else 50


def stoch_slowk(a, k=5, smooth=3):
    """TA-Lib STOCH standaard (5,3,3): slowK = SMA3 van fastK."""
    return sum(_fastk(a[:len(a) - i], k) for i in range(smooth)) / smooth


def stoch_fast(a, k=5, d=3):
    """TA-Lib STOCHF standaard (5,3): fastK en fastD = SMA3 van fastK."""
    ks = [_fastk(a[:len(a) - i], k) for i in range(d)]
    return ks[0], sum(ks) / d


def mfi(a, n=14):
    tp = [(x[2] + x[3] + x[4]) / 3 for x in a[-n - 1:]]
    pos = neg = 0.0
    for i in range(1, len(tp)):
        flow = tp[i] * a[-n - 1 + i][5]
        if tp[i] > tp[i - 1]: pos += flow
        elif tp[i] < tp[i - 1]: neg += flow
    return 100 - 100 / (1 + pos / neg) if neg else (100 if pos else 50)


def bb_lower(values, n=20, stds=2):
    """qtpylib.bollinger_bands: rolling mean en pandas std (ddof=1)."""
    w = values[-n:]; m = sum(w) / n; sd = (sum((x - m) ** 2 for x in w) / (n - 1)) ** .5
    return m - stds * sd


def hammer(r):
    """Benadering van TA-Lib CDLHAMMER: kleine body bovenin, lange onderschaduw, nauwelijks bovenschaduw."""
    o, h, l, c = r[1:5]; rng = h - l; body = abs(c - o)
    if rng <= 0: return False
    lower = min(o, c) - l; upper = h - max(o, c)
    return body <= .35 * rng and lower >= 2 * max(body, 1e-12) and upper <= .1 * rng


# ---------- signalen ----------
def signal(name, a):
    """Instapsignaal op de LAATSTE gesloten candle van a, op elke timeframe. Geeft stopprijs of None.
    HLHB en Bandtastic worden hier op de timeframe van a zelf berekend (gebruikt door backtest_ft.py)."""
    import bot
    if len(a) < 110: return None
    A = bot.atr(a); r = a[-1]; p = r[4]; c = [x[4] for x in a]
    if A <= 0: return None
    swing_stop = min(x[3] for x in a[-6:]) - .5 * A
    stop = None
    if name == 'FT Strategy001':
        e20 = ema_series(c, 20); e50 = ema_series(c, 50); ho, hc = heikin_ashi_last(a)
        if crossed_above(e20, e50) and hc > e20[-1] and ho < hc: stop = p - 1.5 * A
    elif name == 'FT Strategy002':
        tp = [(x[2] + x[3] + x[4]) / 3 for x in a]
        if bot.rsi(c) < 30 and stoch_slowk(a) < 20 and p < bb_lower(tp, 20, 2) and hammer(r): stop = swing_stop
    elif name == 'FT Strategy003':
        rs = bot.rsi(c); e5 = ema_series(c, 5); e10 = ema_series(c, 10); fastk, fastd = stoch_fast(a)
        trend = bot.ema(c, 50) > bot.ema(c, 100) or crossed_above(e5, e10)
        if 0 < rs < 28 and p < sum(c[-40:]) / 40 and mfi(a) < 16 and trend and fastd > fastk and fastd > 0: stop = swing_stop
    elif name == 'FT HLHB':
        hl2 = [(x[2] + x[3]) / 2 for x in a]; e5 = ema_series(c, 5); e10 = ema_series(c, 10)
        if bot.rsi(hl2[:-1], 10) <= 50 < bot.rsi(hl2, 10) and crossed_above(e5, e10) and bot.adx(a) > 25 and r[5] > 0:
            stop = p - 1.5 * A
    elif name == 'FT Bandtastic':
        tp = [(x[2] + x[3] + x[4]) / 3 for x in a]
        if p < bb_lower(tp, 20, 1) and r[5] > 0: stop = min(x[3] for x in a[-4:]) - .5 * A
    else:
        raise ValueError(name)
    return stop if stop is not None and 0 < stop < p else None


def setup(name, a, ts, A):
    """a: gesloten 5m-candles [t,o,h,l,c,v]; A: ATR(14) op 5m. Geeft (stop, target) of None."""
    import bot
    from tiktok_strategies import aggregate
    r = a[-1]; p = r[4]; c = [x[4] for x in a]
    swing_stop = min(x[3] for x in a[-6:]) - .5 * A          # voor bounce-strategieën
    stop = None

    if name == 'FT Strategy001':
        e20 = ema_series(c, 20); e50 = ema_series(c, 50); ho, hc = heikin_ashi_last(a)
        if crossed_above(e20, e50) and hc > e20[-1] and ho < hc:
            stop = p - 1.5 * A

    elif name == 'FT Strategy002':
        tp = [(x[2] + x[3] + x[4]) / 3 for x in a]
        if bot.rsi(c) < 30 and stoch_slowk(a) < 20 and p < bb_lower(tp, 20, 2) and hammer(r):
            stop = swing_stop

    elif name == 'FT Strategy003':
        rs = bot.rsi(c); e5 = ema_series(c, 5); e10 = ema_series(c, 10)
        fastk, fastd = stoch_fast(a)
        trend = bot.ema(c, 50) > bot.ema(c, 100) or crossed_above(e5, e10)
        fisher = __import__('math').tanh(.1 * (rs - 50))
        if 0 < rs < 28 and p < sum(c[-40:]) / 40 and fisher < -.94 and mfi(a) < 16 and trend and fastd > fastk and fastd > 0:
            stop = swing_stop

    elif name == 'FT HLHB':
        h = aggregate(a, 3600, 300)
        if len(h) < 40 or h[-1][0] != ts - 3600: return None   # alleen direct na een gesloten uur-candle
        hl2 = [(x[2] + x[3]) / 2 for x in h]; hc = [x[4] for x in h]
        e5 = ema_series(hc, 5); e10 = ema_series(hc, 10)
        rsi_up = bot.rsi(hl2[:-1], 10) <= 50 < bot.rsi(hl2, 10)
        if rsi_up and crossed_above(e5, e10) and bot.adx(h) > 25 and h[-1][5] > 0:
            stop = p - 1.5 * bot.atr(h)

    elif name == 'FT Bandtastic':
        q = aggregate(a, 900, 300)
        if len(q) < 30 or q[-1][0] != ts - 900: return None    # alleen direct na een gesloten 15m-candle
        tp = [(x[2] + x[3] + x[4]) / 3 for x in q]
        if q[-1][4] < bb_lower(tp, 20, 1) and q[-1][5] > 0:
            stop = min(x[3] for x in q[-4:]) - .5 * bot.atr(q)

    else:
        raise ValueError(name)
    return (stop, None) if stop is not None and 0 < stop < p else None
