"""Run all new bots and ORB on common contiguous 1m CSV history, next open fills."""
import argparse, csv, math, sqlite3
from pathlib import Path
import bot, orb, tiktok_strategies as tik, storage, time as _time

def load(p):
    with p.open(encoding='utf-8-sig') as f: a=[[int(r['time']),*[float(r[k]) for k in ('open','high','low','close','volume')]] for r in csv.DictReader(f)]
    if len(a)<1200 or any(r[0]%60 or not all(math.isfinite(x) for x in r) or min(r[1:5])<=0 or r[5]<0 or r[2]<max(r[1],r[4]) or r[3]>min(r[1],r[4]) for r in a) or any(y[0]-x[0]!=60 for x,y in zip(a,a[1:])):raise ValueError('Invalid 1m CSV '+p.name)
    return a

def run(folder,out,cleanup=True,progress=None,since=None):
    data={p.stem.upper():load(p) for p in sorted(Path(folder).glob('*.csv'))};
    if not data:raise ValueError('No CSV files')
    first=max(a[0][0] for a in data.values()); last=min(a[-1][0] for a in data.values()); start=((first+3599)//3600)*3600+3600*210
    if since: start=max(start,since)   # eerdere data dient alleen als opwarmperiode (geen trades)
    if start>=last:raise ValueError('Need more than 210 hours common history for fair legacy comparison')
    offsets={c:(first-a[0][0])//60 for c,a in data.items()}; five={c:tik.aggregate(a,300) for c,a in data.items()}; fifteen={c:tik.aggregate(a,900) for c,a in data.items()}; hourly={c:tik.aggregate(a,3600) for c,a in data.items()}
    if not {'BTC','ETH','SOL'}<=data.keys():raise ValueError('BTC, ETH, SOL required for legacy benchmark')
    db=sqlite3.connect(':memory:');bot.BOTS=bot.LEGACY_BOTS+[orb.NAME]+tik.NAMES;bot.init(db)
    from bisect import bisect_left
    def window(a,t,step,n):
        i=bisect_left(a,[t-step+1]);return a[max(0,i-n):i]
    for t in range(start,last+1,60):
        i=(t-first)//60;d={c:a[max(0,offsets[c]+i-720):offsets[c]+i] for c,a in data.items()};px={c:a[offsets[c]+i][1] for c,a in data.items()}
        tik.cycle(db,d,t,[n for n in tik.NAMES if n in tik.FAST],px)
        if t%300==0:
            f={c:window(a,t,300,720) for c,a in five.items()};tik.cycle(db,f,t,[n for n in tik.NAMES if n not in tik.FAST],px);orb.cycle(db,f,t,px)
        if cleanup and t%86400==0:
            storage.retention(db,now=t,force=True)   # houdt geheugen klein; dagtellingen + max drawdown blijven bewaard
            if progress: print(f'{_time.strftime("%H:%M:%S")} gesimuleerd t/m {_time.strftime("%Y-%m-%d",_time.gmtime(t))}',file=progress,flush=True)
        if t%900==0:
            g={c:(window(a,t,900,1200),window(hourly[c],t,3600,300)) for c,a in fifteen.items()};bot.cycle(db,g,t,px)
    if cleanup: storage.retention(db,now=last,force=True)
    Path(out).mkdir(parents=True,exist_ok=True)
    bot.export_research(db,out);bot.report(db)
    with sqlite3.connect(Path(out)/'backtest.sqlite') as f: db.backup(f)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('folder');p.add_argument('--out',default='tiktok_backtest_results');p.add_argument('--progress')
    p.add_argument('--since',help='simuleer pas vanaf JJJJ-MM-DD (UTC); data daarvoor = opwarmen');p.add_argument('--fee',type=float,help='fee per kant, bv. 0.001 = 0,1%% (standaard: bot.FEE)');a=p.parse_args()
    if a.fee is not None: bot.FEE=a.fee; print(f'Fee per kant: {a.fee*100:.2f}%',flush=True)
    prog=open(a.progress,'a') if a.progress else None
    from datetime import datetime,timezone
    since=int(datetime.fromisoformat(a.since).replace(tzinfo=timezone.utc).timestamp()) if a.since else None
    run(a.folder,a.out,progress=prog,since=since)
