"""Strategiefabriek: ~150 basisvarianten uit 19 families x 2 stops x 2 trendfilters = ~600 per timeframe.

Families komen uit open-source verzamelingen op GitHub (dec 2026), o.a.:
freqtrade/freqtrade-strategies, jesse-ai/example-strategies (Turtle, Donchian, RSI2, MACD, SMA-cross),
je-suis-tm/quant-trading (Awesome Oscillator, Heikin-Ashi, Parabolic SAR, MACD, Bollinger, RSI),
whchien/ai-trader (ROC, RSI, Bollinger, Turtle, momentum, triple RSI), Alorse/pinescript-strategies
(Supertrend, DMI, Aroon, KDJ/Stochastic, Williams Vix Fix, 3-EMA, Bollinger), johnmives/revxl-trend-bot
(slot boven MA), byttrade-org/free-crypto-trading-bot (Supertrend, Keltner). Alles eigen implementatie, long-only.

Elke variant: instapsignaal (bool per candle), verkoopsignaal (bool per candle), stop = slot - k x ATR(14),
optioneel trendfilter (slot > EMA200). Alles wordt per munt één keer als hele reeks berekend (snel).
"""
import math
from trend_strategies import supertrend_dirs


class Ind:
    """Indicatorreeksen voor één munt/timeframe, met cache."""
    def __init__(self, bars):
        self.b = bars; self.n = len(bars); self.c = [x[4] for x in bars]; self.h = [x[2] for x in bars]; self.l = [x[3] for x in bars]
        self.o = [x[1] for x in bars]; self._m = {}

    def m(self, key, f):
        if key not in self._m: self._m[key] = f()
        return self._m[key]

    # --- basis ---
    def sma(self, n, src=None):
        def f():
            v = src or self.c; out = [None] * len(v); s = 0.0
            for i, x in enumerate(v):
                s += x
                if i >= n: s -= v[i - n]
                if i >= n - 1: out[i] = s / n
            return out
        return f() if src else self.m(('sma', n), f)

    def ema(self, n, src=None):
        def f():
            v = src or self.c; k = 2 / (n + 1); out = [v[0]]
            for x in v[1:]: out.append(out[-1] + (x - out[-1]) * k)
            return out
        return f() if src else self.m(('ema', n), f)

    def ma(self, kind, n): return self.ema(n) if kind == 'EMA' else self.sma(n)

    def atr(self, n=14):
        def f():
            tr = [self.h[0] - self.l[0]] + [max(self.h[i] - self.l[i], abs(self.h[i] - self.c[i - 1]), abs(self.l[i] - self.c[i - 1])) for i in range(1, self.n)]
            out = [None] * self.n; a = sum(tr[:n]) / n; out[n - 1] = a
            for i in range(n, self.n): a = (a * (n - 1) + tr[i]) / n; out[i] = a
            return out
        return self.m(('atr', n), f)

    def rsi(self, n):
        def f():
            out = [None] * self.n; g = l = 0.0
            for i in range(1, self.n):
                d = self.c[i] - self.c[i - 1]; up, dn = max(d, 0), max(-d, 0)
                if i <= n: g += up / n; l += dn / n
                else: g = (g * (n - 1) + up) / n; l = (l * (n - 1) + dn) / n
                if i >= n: out[i] = 100 if l == 0 else 100 - 100 / (1 + g / l)
            return out
        return self.m(('rsi', n), f)

    def std(self, n):
        def f():
            out = [None] * self.n; m = self.sma(n)
            for i in range(n - 1, self.n):
                w = self.c[i - n + 1:i + 1]; out[i] = math.sqrt(sum((x - m[i]) ** 2 for x in w) / n)
            return out
        return self.m(('std', n), f)

    def bb(self, n, k):
        def f():
            m, s = self.sma(n), self.std(n)
            return ([None if a is None else a - k * b for a, b in zip(m, s)], [None if a is None else a + k * b for a, b in zip(m, s)])
        return self.m(('bb', n, k), f)

    def hh(self, n):  # hoogste high van de VORIGE n candles
        def f(): return [None if i < n else max(self.h[i - n:i]) for i in range(self.n)]
        return self.m(('hh', n), f)

    def ll(self, n):
        def f(): return [None if i < n else min(self.l[i - n:i]) for i in range(self.n)]
        return self.m(('ll', n), f)

    def macd(self, a, b, s):
        def f():
            line = [x - y for x, y in zip(self.ema(a), self.ema(b))]; sig = self.ema(s, line)
            return line, sig
        return self.m(('macd', a, b, s), f)

    def dmi(self, n):
        def f():
            pdm = [0.0]; mdm = [0.0]
            for i in range(1, self.n):
                up = self.h[i] - self.h[i - 1]; dn = self.l[i - 1] - self.l[i]
                pdm.append(up if up > dn and up > 0 else 0.0); mdm.append(dn if dn > up and dn > 0 else 0.0)
            atr = self.atr(n); sp = self.ema(2 * n - 1, pdm); sm = self.ema(2 * n - 1, mdm)   # Wilder ~ EMA(2n-1)
            pdi = [100 * p / a if a else None for p, a in zip(sp, atr)]; mdi = [100 * m / a if a else None for m, a in zip(sm, atr)]
            dx = [100 * abs(p - m) / (p + m) if p is not None and m is not None and p + m else 0.0 for p, m in zip(pdi, mdi)]
            return pdi, mdi, self.ema(2 * n - 1, dx)
        return self.m(('dmi', n), f)

    def ha_green(self):
        def f():
            ho = (self.o[0] + self.c[0]) / 2; hc = (self.o[0] + self.h[0] + self.l[0] + self.c[0]) / 4; out = []
            for i in range(self.n):
                if i: ho = (ho + hc) / 2; hc = (self.o[i] + self.h[i] + self.l[i] + self.c[i]) / 4
                out.append(hc > ho)
            return out
        return self.m('ha', f)

    def psar_up(self, step, mx=.2):
        def f():
            up = True; af = step; ep = self.h[0]; sar = self.l[0]; out = [True]
            for i in range(1, self.n):
                sar = sar + af * (ep - sar)
                if up:
                    sar = min(sar, self.l[i - 1], self.l[i - 2] if i > 1 else self.l[i - 1])
                    if self.l[i] < sar: up = False; sar = ep; ep = self.l[i]; af = step
                    elif self.h[i] > ep: ep = self.h[i]; af = min(af + step, mx)
                else:
                    sar = max(sar, self.h[i - 1], self.h[i - 2] if i > 1 else self.h[i - 1])
                    if self.h[i] > sar: up = True; sar = ep; ep = self.h[i]; af = step
                    elif self.l[i] < ep: ep = self.l[i]; af = min(af + step, mx)
                out.append(up)
            return out
        return self.m(('psar', step), f)

    def ao(self, a, b):
        def f():
            hl2 = [(x + y) / 2 for x, y in zip(self.h, self.l)]
            fa, fb = self.sma(a, hl2), self.sma(b, hl2)
            return [None if x is None or y is None else x - y for x, y in zip(fa, fb)]
        return self.m(('ao', a, b), f)

    def aroon(self, n):
        def f():
            up = [None] * self.n; dn = [None] * self.n
            for i in range(n, self.n):
                wh = self.h[i - n:i + 1]; wl = self.l[i - n:i + 1]
                up[i] = 100 * wh.index(max(wh)) / n        # 100 = high op de laatste candle
                dn[i] = 100 * (wl.index(min(wl))) / n
            return up, dn
        return self.m(('aroon', n), f)

    def stoch(self, n):
        def f():
            out = [None] * self.n
            for i in range(n - 1, self.n):
                hh = max(self.h[i - n + 1:i + 1]); ll = min(self.l[i - n + 1:i + 1])
                out[i] = 100 * (self.c[i] - ll) / (hh - ll) if hh > ll else 50
            return self.sma(3, [x if x is not None else 50 for x in out])
        return self.m(('stoch', n), f)

    def wvf(self, n=22):
        def f():
            out = [0.0] * self.n
            for i in range(n - 1, self.n):
                hc = max(self.c[i - n + 1:i + 1]); out[i] = 100 * (hc - self.l[i]) / hc
            return out
        return self.m(('wvf', n), f)

    def roc(self, n):
        def f(): return [None if i < n else self.c[i] / self.c[i - n] - 1 for i in range(self.n)]
        return self.m(('roc', n), f)

    def st(self, n, mult):
        return self.m(('st', n, mult), lambda: [d == 1 for d in supertrend_dirs(self.b, n, mult)])


def xup(a, b, i):
    """a kruist boven b op candle i (b mag een getal zijn)."""
    bi, bp = (b, b) if not isinstance(b, list) else (b[i], b[i - 1])
    return None not in (a[i], a[i - 1], bi, bp) and a[i - 1] <= bp and a[i] > bi


def xdn(a, b, i):
    bi, bp = (b, b) if not isinstance(b, list) else (b[i], b[i - 1])
    return None not in (a[i], a[i - 1], bi, bp) and a[i - 1] >= bp and a[i] < bi


def turn_on(s, i): return s[i] and not s[i - 1]


def turn_off(s, i): return s[i - 1] and not s[i]


# ---------- families: (naam, parameters, functie(I) -> (entry(i), exit(i))) ----------
def families():
    F = []
    pairs = [(5, 20), (5, 50), (5, 100), (5, 200), (10, 20), (10, 50), (10, 100), (10, 200), (20, 50), (20, 100), (20, 200), (50, 100), (50, 200)]
    for kind in ('SMA', 'EMA'):
        for f, s in pairs:
            F.append((f'{kind}-cross {f}/{s}', lambda I, k=kind, f=f, s=s: (lambda i: xup(I.ma(k, f), I.ma(k, s), i), lambda i: xdn(I.ma(k, f), I.ma(k, s), i))))
        for n in (20, 50, 100, 200):
            F.append((f'Slot boven {kind}{n}', lambda I, k=kind, n=n: (lambda i: xup(I.c, I.ma(k, n), i), lambda i: xdn(I.c, I.ma(k, n), i))))
    for n, m in [(10, 5), (20, 5), (20, 10), (20, 15), (30, 10), (30, 15), (30, 20), (55, 10), (55, 20), (55, 30), (100, 20), (100, 30), (100, 50)]:
        F.append((f'Donchian {n}/{m}', lambda I, n=n, m=m: (lambda i: I.hh(n)[i] is not None and I.c[i] > I.hh(n)[i] and I.c[i - 1] <= I.hh(n)[i - 1], lambda i: I.ll(m)[i] is not None and I.c[i] < I.ll(m)[i])))
    for n in (2, 7, 14):
        for lo in (10, 20, 30):
            for hi in (50, 70):
                F.append((f'RSI{n} < {lo}, uit > {hi}', lambda I, n=n, lo=lo, hi=hi: (lambda i: xdn(I.rsi(n), lo, i), lambda i: I.rsi(n)[i] is not None and I.rsi(n)[i] > hi)))
    for up in (50, 55, 60):
        for dn in (40, 50):
            F.append((f'RSI14 momentum > {up}, uit < {dn}', lambda I, up=up, dn=dn: (lambda i: xup(I.rsi(14), up, i), lambda i: xdn(I.rsi(14), dn, i))))
    for n in (10, 20, 50):
        for k in (1.5, 2, 2.5):
            F.append((f'Bollinger {n}/{k} terugkeer', lambda I, n=n, k=k: (lambda i: xdn(I.c, I.bb(n, k)[0], i), lambda i: I.sma(n)[i] is not None and I.c[i] > I.sma(n)[i])))
            F.append((f'Bollinger {n}/{k} uitbraak', lambda I, n=n, k=k: (lambda i: xup(I.c, I.bb(n, k)[1], i), lambda i: xdn(I.c, I.sma(n), i))))
    for a, b, s in [(12, 26, 9), (8, 17, 9), (5, 35, 5)]:
        for zero in (False, True):
            F.append((f'MACD {a}/{b}/{s}' + (' boven 0' if zero else ''), lambda I, a=a, b=b, s=s, zero=zero: (
                lambda i: xup(I.macd(a, b, s)[0], I.macd(a, b, s)[1], i) and (not zero or I.macd(a, b, s)[0][i] > 0),
                lambda i: xdn(I.macd(a, b, s)[0], I.macd(a, b, s)[1], i))))
    for n in (7, 10, 14):
        for mult in (2, 3, 4):
            F.append((f'Supertrend {n}/{mult}', lambda I, n=n, mult=mult: (lambda i: turn_on(I.st(n, mult), i), lambda i: turn_off(I.st(n, mult), i))))
    for n in (20, 50):
        for mult in (1.5, 2, 2.5):
            F.append((f'Keltner {n}/{mult} uitbraak', lambda I, n=n, mult=mult: (
                lambda i: I.atr(14)[i] is not None and I.c[i] > I.ema(n)[i] + mult * I.atr(14)[i] and I.c[i - 1] <= I.ema(n)[i - 1] + mult * (I.atr(14)[i - 1] or 0),
                lambda i: xdn(I.c, I.ema(n), i))))
    for n in (10, 20, 50, 90):
        for thr in (0, .05, .1):
            F.append((f'Momentum ROC{n} > {thr:.0%}', lambda I, n=n, thr=thr: (lambda i: xup(I.roc(n), thr, i), lambda i: xdn(I.roc(n), 0, i))))
    for n in (14, 20):
        for thr in (20, 25, 30):
            F.append((f'DMI{n} +DI kruist, ADX > {thr}', lambda I, n=n, thr=thr: (
                lambda i: xup(I.dmi(n)[0], I.dmi(n)[1], i) and I.dmi(n)[2][i] > thr, lambda i: xdn(I.dmi(n)[0], I.dmi(n)[1], i))))
    for k in (1, 2, 3):
        F.append((f'Heikin-Ashi {k}x groen', lambda I, k=k: (lambda i: i >= k and all(I.ha_green()[i - j] for j in range(k)) and not I.ha_green()[i - k], lambda i: turn_off(I.ha_green(), i))))
    for step in (.01, .02, .03):
        F.append((f'Parabolic SAR {step}', lambda I, step=step: (lambda i: turn_on(I.psar_up(step), i), lambda i: turn_off(I.psar_up(step), i))))
    for a, b in [(5, 34), (3, 21), (10, 50)]:
        F.append((f'Awesome Oscillator {a}/{b}', lambda I, a=a, b=b: (lambda i: xup(I.ao(a, b), 0, i), lambda i: xdn(I.ao(a, b), 0, i))))
    for n in (14, 25, 50):
        F.append((f'Aroon {n}', lambda I, n=n: (lambda i: xup(I.aroon(n)[0], I.aroon(n)[1], i), lambda i: xdn(I.aroon(n)[0], I.aroon(n)[1], i))))
    for n in (5, 14):
        for lo in (20, 30):
            F.append((f'Stochastic {n} < {lo}', lambda I, n=n, lo=lo: (lambda i: xup(I.stoch(n), lo, i), lambda i: I.stoch(n)[i] is not None and I.stoch(n)[i] > 80)))
    for k in (2, 2.5):
        def wv(I, k=k):
            w = I.wvf(); m = I.sma(20, w); s = [None] * len(w)
            for i in range(19, len(w)):
                seg = w[i - 19:i + 1]; mu = m[i]; s[i] = mu + k * math.sqrt(sum((x - mu) ** 2 for x in seg) / 20)
            return w, s
        F.append((f'Williams Vix Fix {k}', lambda I, wv=wv, k=k: (lambda W: (lambda i: xdn(W[0], W[1], i), lambda i: xdn(I.c, I.ema(20), i)))(I.m(('wvf_bb', k), lambda: wv(I)))))
    for a, b, c in [(5, 20, 50), (10, 30, 100), (20, 50, 200)]:
        def al(I, a=a, b=b, c=c): return [x > y > z for x, y, z in zip(I.ema(a), I.ema(b), I.ema(c))]
        F.append((f'3 EMA {a}/{b}/{c} op rij', lambda I, al=al, key=(a, b, c): (lambda S: (lambda i: turn_on(S, i), lambda i: turn_off(S, i)))(I.m(('align', key), lambda: al(I)))))
    return F


def variants():
    """Alle combinaties: familie x stop (2 of 3 ATR) x trendfilter (geen / slot > EMA200)."""
    out = []
    for name, maker in families():
        for k in (2, 3):
            for filt in (False, True):
                out.append(dict(name=f'{name} · stop {k}xATR' + (' · filter EMA200' if filt else ''), base=name, maker=maker, k=k, filt=filt))
    return out


def signals(I, v, warmup=210):
    """Geeft ({i: stop}, set(exit-indices)) voor variant v op indicatorset I."""
    entry, exit_ = v['maker'](I); atr = I.atr(14); e200 = I.ema(200) if v['filt'] else None
    ent = {}; ex = set(); prev = False
    for i in range(max(warmup, 2), I.n - 1):
        try:
            cur = bool(exit_(i))
            if cur and not prev: ex.add(i)          # alleen het moment waarop het verkoopsignaal aangaat (scheelt geheugen)
            prev = cur
            if entry(i) and atr[i] and (not e200 or I.c[i] > e200[i]):
                s = I.c[i] - v['k'] * atr[i]
                if s > 0: ent[i] = s
        except (TypeError, IndexError):
            continue
    return ent, ex
