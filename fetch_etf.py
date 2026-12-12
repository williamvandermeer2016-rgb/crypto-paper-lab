"""Download dagkoersen van ETF's (aandelen, obligaties, grondstoffen) voor grid_backtest.py.

Gebruik: python fetch_etf.py --start 2005-01-01 --out data_etf
Bron: Yahoo Finance via het pakket yfinance (gecorrigeerd voor dividend en splitsingen),
met Stooq als reserve. Uitvoer: één CSV per ETF met time (unix, 00:00 UTC), open, high, low, close, volume.
Alleen voor backtests; de papertradingbot handelt live alleen crypto via Kraken.
"""
import argparse, csv, io, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path

ETFS = {
    # aandelen
    'SPY': 'S&P 500 (VS)', 'QQQ': 'Nasdaq 100', 'IWM': 'Russell 2000 (kleine bedrijven VS)', 'DIA': 'Dow Jones',
    'EFA': 'Ontwikkelde markten buiten VS', 'VGK': 'Europa', 'EWJ': 'Japan', 'EEM': 'Opkomende markten', 'FXI': 'China',
    'XLK': 'Sector tech', 'XLF': 'Sector financieel', 'XLE': 'Sector energie', 'XLV': 'Sector zorg', 'XLY': 'Sector consument (luxe)',
    'XLP': 'Sector consument (basis)', 'XLI': 'Sector industrie', 'XLU': 'Sector nutsbedrijven', 'XLB': 'Sector materialen', 'VNQ': 'Vastgoed VS',
    # obligaties
    'SHY': 'Staatsobligaties VS 1-3 jaar', 'IEF': 'Staatsobligaties VS 7-10 jaar', 'TLT': 'Staatsobligaties VS 20+ jaar',
    'TIP': 'Inflatiegekoppelde obligaties VS', 'LQD': 'Bedrijfsobligaties (investment grade)', 'HYG': 'Bedrijfsobligaties (high yield)',
    # grondstoffen
    'GLD': 'Goud', 'SLV': 'Zilver', 'DBC': 'Grondstoffenmand', 'USO': 'Olie',
}


def via_yfinance(sym, start):
    import yfinance as yf
    df = yf.Ticker(sym).history(start=start, auto_adjust=True, actions=False)
    if df is None or df.empty: raise RuntimeError('leeg')
    return [(int(datetime(i.year, i.month, i.day, tzinfo=timezone.utc).timestamp()), float(r.Open), float(r.High), float(r.Low), float(r.Close), float(r.Volume))
            for i, r in df.iterrows() if r.Open > 0 and r.Close > 0]


def via_stooq(sym, start):
    url = f'https://stooq.com/q/d/l/?s={sym.lower()}.us&i=d'
    with urllib.request.urlopen(url, timeout=60) as r: text = r.read().decode()
    rows = []
    for x in csv.DictReader(io.StringIO(text)):
        if x.get('Date', '') < start: continue
        d = datetime.strptime(x['Date'], '%Y-%m-%d').replace(tzinfo=timezone.utc)
        rows.append((int(d.timestamp()), float(x['Open']), float(x['High']), float(x['Low']), float(x['Close']), float(x.get('Volume') or 0)))
    if not rows: raise RuntimeError('leeg (mogelijk API-sleutel nodig)')
    return rows


if __name__ == '__main__':
    a = argparse.ArgumentParser(); a.add_argument('--start', default='2005-01-01'); a.add_argument('--out', default='data_etf')
    a.add_argument('--symbols', nargs='*', default=list(ETFS)); x = a.parse_args()
    out = Path(x.out); out.mkdir(exist_ok=True); ok = 0
    for s in x.symbols:
        rows = None
        for name, f in (('yfinance', via_yfinance), ('stooq', via_stooq)):
            try: rows = f(s, x.start); break
            except Exception as e: print(f'{s}: {name} mislukt ({e})', flush=True)
        if not rows: continue
        with (out / f'{s}.csv').open('w', newline='') as fh:
            w = csv.writer(fh); w.writerow(['time', 'open', 'high', 'low', 'close', 'volume'])
            for t, o, h, l, c, v in sorted(set(rows)): w.writerow([t, o, max(h, o, c), min(l, o, c), c, v])
        ok += 1; print(f'{s}: {len(rows)} dagen ({ETFS.get(s, "")})', flush=True); time.sleep(.5)
    if ok < 5: raise SystemExit(f'Te weinig ETF-data opgehaald ({ok}); controleer de bronnen.')
