"""Trendvolgers op hogere timeframes, gevonden op GitHub (dec 2026). Alleen voor backtest_ft.py.

- RevXL Dagtrend       github.com/johnmives/revxl-trend-bot (MIT): dagkoers > EMA50, EMA20 > EMA50,
                       koers > SMA20. Uit bij slot onder EMA20 of slot 15% onder instap.
- Supertrend 4h + EMA50 dag   idee van github.com/byttrade-org/free-crypto-trading-bot (st4h_ema50_1d):
                       Supertrend(10,3) op 4h draait naar omhoog én de laatste dagslot ligt boven EMA50 (dag).
                       Uit: stop 2x ATR, doel 10x ATR, trailing stop 5x ATR (zoals BYTtrade). Hier alleen long.
                       Eigen implementatie van de beschrijving; geen code overgenomen.
- Turtle Donchian Dag  klassieke Turtle System 1 (ook in jesse-ai/example-strategies): slot boven hoogste high
                       van 20 dagen. Stop 2x ATR(20). Uit bij slot onder laagste low van 10 dagen.

Elke strategie: tf (vaste timeframe), entry(window, ctx) -> stopprijs of None,
exit(window, pos) -> True om op de open van de volgende candle te verkopen, target_atr en trail_atr optioneel.
Afwijking: de -15% stop van RevXL werkt hier ook als intraday-stop (origineel: alleen op slotkoers);
de 25%-killswitch van RevXL is niet nagebouwd.
"""
import bisect


def ema_series(v, n):
    k = 2 / (n + 1); out = [v[0]]
    for x in v[1:]: out.append(out[-1] + (x - out[-1]) * k)
    return out


def atr_series(a, n):
    tr = [a[0][2] - a[0][3]] + [max(a[i][2] - a[i][3], abs(a[i][2] - a[i - 1][4]), abs(a[i][3] - a[i - 1][4])) for i in range(1, len(a))]
    out = [sum(tr[:n]) / n] * n
    for x in tr[n:]: out.append((out[-1] * (n - 1) + x) / n)
    return out


def supertrend_dirs(a, n=10, mult=3):
    """Richting per candle: 1 = omhoog, -1 = omlaag (standaard Supertrend met Wilder-ATR)."""
    atr = atr_series(a, n); up_band = dn_band = None; d = 1; dirs = []
    for i, r in enumerate(a):
        hl2 = (r[2] + r[3]) / 2; ub = hl2 + mult * atr[i]; lb = hl2 - mult * atr[i]
        if i:
            prev_c = a[i - 1][4]
            ub = ub if ub < up_band or prev_c > up_band else up_band
            lb = lb if lb > dn_band or prev_c < dn_band else dn_band
            if d == -1 and r[4] > up_band: d = 1
            elif d == 1 and r[4] < dn_band: d = -1
        up_band, dn_band = ub, lb; dirs.append(d)
    return dirs


# ---------- RevXL ----------
def revxl_entry(a, ctx):
    c = [x[4] for x in a]; e20 = ema_series(c, 20); e50 = ema_series(c, 50); p = c[-1]
    if p > e50[-1] and e20[-1] > e50[-1] and p > sum(c[-20:]) / 20: return p * .85
    return None


def revxl_exit(a, pos):
    c = [x[4] for x in a]
    return c[-1] < ema_series(c, 20)[-1] or c[-1] <= pos['entry'] * .85


# ---------- Supertrend 4h + EMA50 dag ----------
def st_entry(a, ctx):
    dirs = supertrend_dirs(a)
    if not (dirs[-2] == -1 and dirs[-1] == 1): return None
    daily = ctx['daily']; close_t = a[-1][0] + ctx['step']
    k = bisect.bisect_right(ctx['daily_ends'], close_t)        # dagen die al gesloten zijn
    if k < 60: return None
    dc = [x[4] for x in daily[max(0, k - 200):k]]
    if dc[-1] <= ema_series(dc, 50)[-1]: return None
    return a[-1][4] - 2 * atr_series(a, 14)[-1]


# ---------- Turtle ----------
def turtle_entry(a, ctx):
    if a[-1][4] > max(x[2] for x in a[-21:-1]): return a[-1][4] - 2 * atr_series(a, 20)[-1]
    return None


def turtle_exit(a, pos):
    return a[-1][4] < min(x[3] for x in a[-11:-1])


STRATEGIES = {
    'RevXL Dagtrend': dict(tf='1d', entry=revxl_entry, exit=revxl_exit),
    'Supertrend 4h + EMA50 dag': dict(tf='4h', entry=st_entry, target_atr=10, trail_atr=5),
    'Turtle Donchian Dag': dict(tf='1d', entry=turtle_entry, exit=turtle_exit),
}
