"""CSV per coin: time (Unix UTC candle start),open,high,low,close,volume. 15m candles."""
import argparse,csv,sqlite3,math
from pathlib import Path
import bot

def load(path):
    with path.open(encoding='utf-8-sig') as f:
        rows=[[int(r['time']),*[float(r[k]) for k in ('open','high','low','close','volume')]] for r in csv.DictReader(f)]
    if len(rows)<850 or any(x[0]%900 or not all(math.isfinite(v) for v in x) or min(x[1:5])<=0 or x[5]<0 or x[2]<max(x[1],x[4]) or x[3]>min(x[1],x[4]) for x in rows) or any(y[0]-x[0]!=900 for x,y in zip(rows,rows[1:])): raise ValueError(f'Onvoldoende, ongeldige of niet-aaneengesloten candles: {path.name}')
    return rows

def run(folder,out):
    data={p.stem.upper():load(p) for p in sorted(Path(folder).glob('*.csv'))}; assert {'BTC','ETH','SOL'}<=data.keys(),'BTC.csv, ETH.csv, SOL.csv vereist'
    first=max(x[0][0] for x in data.values()); last=min(x[-1][0] for x in data.values()); data={c:{r[0]:r for r in rows} for c,rows in data.items()}; start=((first+3599)//3600)*3600+840*900
    if last<start: raise ValueError('Minimaal 210 volledige uren warming-up nodig')
    db=sqlite3.connect(':memory:'); bot.BOTS=bot.LEGACY_BOTS[:]; bot.init(db)
    for t in range(start,last+1,900):
        d={}; px={}
        for c,rows in data.items():
            a=[rows[i] for i in range(max(first,t-1200*900),t,900)]; end=t//3600*3600; begin=max((first+3599)//3600*3600,end-300*3600); h=[]
            for k in range(begin,end,3600):
                g=[rows[k+i*900] for i in range(4)]; h.append([k,g[0][1],max(x[2] for x in g),min(x[3] for x in g),g[-1][4],sum(x[5] for x in g)])
            d[c]=(a,h); px[c]=rows[t][1]
        bot.cycle(db,d,t,execution_prices=px)
    bot.export_research(db,out); bot.report(db)
    print('Backtest: vaste aangeleverde coinlijst, next-open instap, conservatieve OHLC exits. Laatste candle niet verwerkt; open posities blijven open. Geen bewijs voor live prestaties.')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('folder');p.add_argument('--out',default='backtest_results'); a=p.parse_args();run(a.folder,a.out)
