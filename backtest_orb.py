"""Standalone ORB backtest: contiguous 5m EUR CSVs, next-open execution, costs as live."""
import argparse,csv,math,sqlite3
from pathlib import Path
import bot,orb

def load(p):
    with p.open(encoding='utf-8-sig') as f:
        rows=[[int(r['time']),*[float(r[k]) for k in ('open','high','low','close','volume')]] for r in csv.DictReader(f)]
    if len(rows)<720 or any(x[0]%300 or not all(math.isfinite(v) for v in x) or min(x[1:5])<=0 or x[5]<0 or x[2]<max(x[1],x[4]) or x[3]>min(x[1],x[4]) for x in rows) or any(y[0]-x[0]!=300 for x,y in zip(rows,rows[1:])):
        raise ValueError('Ongeldige of onvoldoende 5m candles: '+p.name)
    return rows

def run(folder,out):
    data={p.stem.upper():load(p) for p in sorted(Path(folder).glob('*.csv'))}
    if not data: raise ValueError('Geen CSV-bestanden')
    first=max(r[0][0] for r in data.values()); last=min(r[-1][0] for r in data.values()); start=first+719*300
    if last<start: raise ValueError('Onvoldoende gemeenschappelijke historie')
    offsets={c:(first-r[0][0])//300 for c,r in data.items()}
    db=sqlite3.connect(':memory:'); bot.init(db)
    for ts in range(start,last+1,300):
        i=(ts-first)//300
        d={c:r[max(0,offsets[c]+i-719):offsets[c]+i] for c,r in data.items()}
        px={c:r[offsets[c]+i][1] for c,r in data.items()}
        orb.cycle(db,d,ts,execution_prices=px)
    out=Path(out); out.mkdir(parents=True,exist_ok=True)
    for name,q in {'trades':'SELECT * FROM trades','signals':'SELECT * FROM research_signals','performance':'SELECT * FROM research_equity','positions':'SELECT * FROM positions'}.items():
        cur=db.execute(q)
        with (out/(name+'.csv')).open('w',newline='',encoding='utf-8-sig') as f:
            w=csv.writer(f);w.writerow([d[0] for d in cur.description]);w.writerows(cur)
    import json
    prices=json.loads(db.execute("SELECT value FROM state WHERE key='prices'").fetchone()[0]); eq=bot.equity(db,orb.NAME,prices)
    pnls=[r[0] for r in db.execute("SELECT pnl FROM trades WHERE side='SELL'")]; losses=-sum(x for x in pnls if x<0); gross=sum(x for x in pnls if x>0)
    dd=db.execute('SELECT MAX(drawdown) FROM research_equity').fetchone()[0]
    result=f'ORB equity EUR {eq:.2f}; gesloten {len(pnls)}; winrate {sum(x>0 for x in pnls)/len(pnls):.2%}' if pnls else f'ORB equity EUR {eq:.2f}; geen gesloten trades'
    result+=f'; profit factor {gross/losses:.2f}' if losses else '; profit factor n.v.t.'
    result+=f'; max drawdown {dd:.2%}. Open posities blijven open. Geen bewijs voor live prestaties.'
    (out/'report.txt').write_text(result,encoding='utf-8');print(result)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('folder');p.add_argument('--out',default='orb_backtest_results');a=p.parse_args();run(a.folder,a.out)
