"""Download historische 1m-candles van data.binance.vision en schrijf CSV's voor backtest_tiktok.py.

Gebruik: python fetch_history.py --coins BTC ETH SOL XRP LINK --start 2025-12 --end 2026-11 --out data_1m
- Bron: Binance spot <COIN>USDT, maandarchieven (openbaar, gratis).
- Tijdstempels worden genormaliseerd naar Unix-seconden (Binance gebruikt sinds 2025 microseconden).
- Ontbrekende minuten worden opgevuld met een vlakke candle (prijs = vorige close, volume 0)
  zodat de reeks aaneengesloten is; het aantal opgevulde minuten wordt gerapporteerd.
"""
import argparse, csv, io, urllib.request, urllib.error, zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

URL = 'https://data.binance.vision/data/spot/monthly/klines/{s}/{i}/{s}-{i}-{m}.zip'
STEP = {'1m': 60, '5m': 300, '15m': 900, '1h': 3600, '4h': 14400, '1d': 86400}
INTERVAL = '1m'


def months(start, end):
    y, m = map(int, start.split('-')); ey, em = map(int, end.split('-'))
    while (y, m) <= (ey, em):
        yield f'{y:04d}-{m:02d}'; m += 1
        if m == 13: y, m = y + 1, 1


def get(sym, month, cache):
    p = cache / f'{sym}-{INTERVAL}-{month}.zip'
    if not p.exists():
        try:
            with urllib.request.urlopen(URL.format(s=sym, m=month, i=INTERVAL), timeout=120) as r: p.write_bytes(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 404: return []          # munt bestond toen nog niet (of maand ontbreekt)
            raise
    rows = []
    with zipfile.ZipFile(p) as z:
        for line in io.TextIOWrapper(z.open(z.namelist()[0]), encoding='utf-8'):
            f = line.split(',')
            if not f[0][:1].isdigit(): continue          # eventuele header
            t = int(f[0])
            t = t // 1_000_000 if t > 10**14 else t // 1000   # micro- of milliseconden -> seconden
            rows.append((t, *map(float, f[1:6])))
    return rows


def build(coin, ms, cache, out):
    sym = coin + 'USDT'
    rows = sorted({r[0]: r for m in ms for r in get(sym, m, cache)}.values())
    full, filled = [], 0; step = STEP[INTERVAL]
    if not rows: print(f'{coin}: geen data gevonden', flush=True); return coin, 1, 0
    for r in rows:
        while full and r[0] - full[-1][0] > step:
            c = full[-1][4]; full.append((full[-1][0] + step, c, c, c, c, 0.0)); filled += 1
        if not full or r[0] - full[-1][0] == step: full.append(r)
    with (out / f'{coin}.csv').open('w', newline='') as f:
        w = csv.writer(f); w.writerow(['time', 'open', 'high', 'low', 'close', 'volume'])
        for t, o, h, l, c, v in full: w.writerow([t, o, max(h, o, c), min(l, o, c), c, v])
    return coin, len(full), filled


if __name__ == '__main__':
    a = argparse.ArgumentParser()
    a.add_argument('--coins', nargs='+', default=['BTC', 'ETH', 'SOL', 'XRP', 'LINK'])
    a.add_argument('--start', default='2025-12'); a.add_argument('--end', default='2026-11')
    a.add_argument('--out', default='data_1m'); a.add_argument('--cache', default='data_cache')
    a.add_argument('--interval', default='1m', choices=list(STEP), help='candlegrootte (standaard 1m)')
    x = a.parse_args(); INTERVAL = x.interval; out, cache = Path(x.out), Path(x.cache); out.mkdir(exist_ok=True); cache.mkdir(exist_ok=True)
    ms = list(months(x.start, x.end))
    with ThreadPoolExecutor(8) as ex:   # eerst alle zips parallel downloaden
        list(ex.map(lambda j: get(j[0] + 'USDT', j[1], cache), [(c, m) for c in x.coins for m in ms]))
    for coin, n, filled in map(lambda c: build(c, ms, cache, out), x.coins):
        print(f'{coin}: {n} candles ({INTERVAL}), {filled} opgevuld ({filled / n:.3%})')
