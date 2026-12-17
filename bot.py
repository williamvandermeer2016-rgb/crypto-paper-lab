import io, contextlib, os, csv
from telegram_link import send
import orb
import tiktok_strategies as tik
import trend_live
import daily_live
import fast_live
import etf_live
import json, time, sqlite3, urllib.request, urllib.parse, argparse, math, random
from pathlib import Path
from datetime import datetime, timezone
ROOT=Path(__file__).resolve().parent
COINS=['BTC','ETH','SOL','XRP','LINK']; LEGACY_BOTS=['Trend','Breakout','MeanReversion','Grid','MultiFactor','Momentum']; FEE=.004; SLIP=.0005
# Lage-kosten-varianten (dec 2026): exact dezelfde strategie, maar met 0,1% fee per kant in plaats van 0,4%.
# De originele bots blijven ongewijzigd; zo zie je per strategie of de kosten het probleem zijn of de strategie zelf.
LOW_FEE=.001; LF=' 0,1%'
TIK_LIVE=[n for n in tik.NAMES if n not in tik.FAST and n not in tik.BACKTEST_ONLY]
LOW_FEE_LEGACY=[b+LF for b in LEGACY_BOTS]; LOW_FEE_TIK=[n+LF for n in TIK_LIVE if not tik.is_short(n)]
# BTC-filter-varianten (dec 2026): zelfde strategie en kosten, maar alleen nieuwe aankopen als BTC (1h-slot)
# boven zijn 200-uursgemiddelde staat. Daalt de markt, dan wachten ze; open posities lopen gewoon af.
BF=' +BTC'; BTC_FILTER_BOTS=['Trend','Breakout','Momentum','MultiFactor']; BTC_FILTER_LEGACY=[b+BF for b in BTC_FILTER_BOTS]
LEGACY_ALL=LEGACY_BOTS+LOW_FEE_LEGACY+BTC_FILTER_LEGACY
# Opgeruimd (17 dec 2026): de snelle 15m/5m-strategieen verloren in de jaar-backtest ook zonder kosten.
# Hun code blijft bestaan (backtests gebruiken hem), maar live draaien ze alleen nog met LIVE_INTRADAY=1.
INTRADAY_BOTS=LEGACY_BOTS+[orb.NAME]+TIK_LIVE+LOW_FEE_LEGACY+LOW_FEE_TIK+BTC_FILTER_LEGACY
INTRADAY_LIVE=os.getenv('LIVE_INTRADAY')=='1'
BOTS=(INTRADAY_BOTS if INTRADAY_LIVE else [])+daily_live.NAMES+trend_live.NAMES+etf_live.NAMES+fast_live.NAMES
def base_name(b):
    for suffix in (LF,BF):
        if b.endswith(suffix): return b[:-len(suffix)]
    return b
def btc_uptrend(h):
    """True als de laatste BTC-uurslot boven het gemiddelde van de laatste 200 uursloten ligt."""
    z=[x[4] for x in h][-200:]
    return len(z)>=200 and z[-1]>sum(z)/len(z)
def fee_for(b): return LOW_FEE if b.endswith(LF) else FEE

def ema(a,n):
    v=a[0]
    for x in a[1:]: v+=(x-v)*2/(n+1)
    return v

def rsi(a,n=14):
    d=[b-a for a,b in zip(a,a[1:])]; g=sum(max(x,0) for x in d[:n])/n; l=sum(max(-x,0) for x in d[:n])/n
    for x in d[n:]: g=(g*(n-1)+max(x,0))/n; l=(l*(n-1)+max(-x,0))/n
    return 100-100/(1+g/l) if l else (100 if g else 50)

def atr(a,n=14): return sum(max(b[2]-b[3],abs(b[2]-c[4]),abs(b[3]-c[4])) for c,b in zip(a[-n-1:-1],a[-n:]))/n

def macd(a):
    vals=[ema(a[:i],12)-ema(a[:i],26) for i in range(len(a)-35,len(a)+1)]; return vals[-1]-ema(vals,9)

def adx(a,n=14):
    tr=[]; p=[]; m=[]
    for x,y in zip(a,a[1:]):
        u=y[2]-x[2]; d=x[3]-y[3]; p.append(u if u>d and u>0 else 0); m.append(d if d>u and d>0 else 0); tr.append(max(y[2]-y[3],abs(y[2]-x[4]),abs(y[3]-x[4])))
    s=[sum(v[:n]) for v in (tr,p,m)]; dx=[]
    for i in range(n,len(tr)):
        s=[z-z/n+v[i] for z,v in zip(s,(tr,p,m))]; dx.append(100*abs(s[1]-s[2])/(s[1]+s[2]) if s[1]+s[2] else 0)
    return sum(dx[-n:])/n

def public(endpoint):
    with urllib.request.urlopen('https://api.kraken.com/0/public/'+endpoint,timeout=20) as r: data=json.load(r)
    if data['error']: raise RuntimeError(str(data['error']))
    return data['result']

PAIR_MAP={}; KEYS={}
STABLE={'USD','USDT','USDC','DAI','EUR','EURT','EURC','PYUSD','USDE','USDG','FDUSD','TUSD','GBP','CHF','AUD','CAD','JPY','XAUT','PAXG','RLUSD','USD1','USDS','USDD','USDP','GUSD','EURS'}
def universe(pairs,tickers,held=()):
    ranked=[]; mapping={}
    for key,pair in pairs.items():
        name=pair.get('wsname','').split('/')
        if len(name)!=2 or name[1]!='EUR' or pair.get('status')!='online': continue
        c='BTC' if name[0]=='XBT' else name[0]
        if not c.isalnum() or c in STABLE: continue
        mapping[c]=pair['altname']; KEYS[c]=key; t=tickers.get(key) or tickers.get(pair['altname'])
        if not t: continue
        try:
            ask,bid,last=float(t['a'][0]),float(t['b'][0]),float(t['c'][0]); turnover=float(t['v'][1])*float(t['p'][1]); spread=(ask-bid)/((ask+bid)/2)
            if last>0 and 0<=spread<=.003 and turnover>=100000: ranked.append((turnover,c))
        except (ValueError,KeyError,IndexError,ZeroDivisionError): continue
    chosen=COINS+ [c for _,c in sorted(ranked,reverse=True) if c not in COINS][:35]
    return list(dict.fromkeys(chosen+list(held))),mapping

def live_data(db):
    global PAIR_MAP
    held=[r[0] for r in db.execute('SELECT DISTINCT coin FROM positions')]
    coins,PAIR_MAP=universe(public('AssetPairs'),public('Ticker'),held)
    print(f'Marktscan: {len(coins)} EUR-paren inclusief bestaande posities',flush=True)
    data={}
    for c in coins:
        try:
            a=fetch(c,15); time.sleep(1.1); h=fetch(c,60)
            if len(a)<210 or len(h)<210: raise ValueError('te weinig historie')
            data[c]=(a,h)
        except Exception as e: print(f'{c} overgeslagen: {e}',flush=True)
        time.sleep(1.1)
    return data

def live_prices(fallback):
    """Actuele vraagprijs (ask) per munt op het moment van uitvoeren; zo telt vertraging eerlijk mee.
    fallback: {munt: slotkoers laatste candle}, gebruikt als Kraken een munt niet teruggeeft."""
    out=dict(fallback)
    try:
        t=public('Ticker')
        for c in fallback:
            k=KEYS.get(c)
            if k in t:
                try: out[c]=float(t[k]['a'][0])
                except (KeyError,ValueError,IndexError): pass
    except Exception as e: print('Actuele koersen niet opgehaald, val terug op slotkoers:',e,flush=True)
    return out

def fetch(coin,interval):
    pair=PAIR_MAP.get(coin,('XBT' if coin=='BTC' else coin)+'EUR'); url='https://api.kraken.com/0/public/OHLC?'+urllib.parse.urlencode({'pair':pair,'interval':interval})
    with urllib.request.urlopen(url,timeout=20) as r: data=json.load(r)
    if data['error']: raise RuntimeError(str(data['error']))
    rows=next(v for k,v in data['result'].items() if k!='last')
    return [[int(x[0]),float(x[1]),float(x[2]),float(x[3]),float(x[4]),float(x[6])] for x in rows[:-1]]

def signal(bot,a,h,btc_return):
    c=[x[4] for x in a]; z=[x[4] for x in h]; p=c[-1]; vol=sum(x[5] for x in a[-21:-1])/20; A=atr(a); trend=adx(h); mid=sum(c[-20:])/20; prev=sum(c[-21:-1])/20; sd=(sum((x-prev)**2 for x in c[-21:-1])/20)**.5
    stop=p-1.5*A; target=None
    if bot=='Trend': ok=ema(z,20)>ema(z,50)>ema(z,200) and trend>25 and macd(c)>0>=macd(c[:-1])
    elif bot=='Breakout': ok=p>max(x[2] for x in a[-21:-1]) and a[-1][5]>1.5*vol and z[-1]>ema(z,50)
    elif bot=='MeanReversion':
        ok=trend<25 and rsi(c[:-1])<=30<rsi(c) and c[-2]<prev-2*sd; stop=min(x[3] for x in a[-6:])-.5*A; target=mid
    elif bot=='Grid':
        lo=min(x[3] for x in h[-49:-1]); hi=max(x[2] for x in h[-49:-1]); step=(hi-lo)/4; level=lo+step
        ok=trend<20 and step>0 and c[-2]>level>=p>lo; stop=lo-.5*A; target=level+step
    elif bot=='Momentum':
        ok=vol>0 and a[-1][5]>=2*vol and p/c[-5]-1>=.015 and p>max(c[-21:-1]) and z[-1]>ema(z,50) and 55<=rsi(c)<=80
    else:
        score=sum([ema(z,20)>ema(z,50),45<=rsi(c)<=65,macd(c)>0,a[-1][5]>1.2*vol,p/c[-97]-1>btc_return]); ok=score>=4
    return (stop,target) if ok and 0<stop<p else None

def research_init(db):
    db.executescript("""CREATE TABLE IF NOT EXISTS research_signals(ts INTEGER,bot TEXT,coin TEXT,status TEXT,details TEXT,PRIMARY KEY(ts,bot,coin)); CREATE TABLE IF NOT EXISTS research_equity(ts INTEGER,bot TEXT,equity REAL,drawdown REAL,PRIMARY KEY(ts,bot)); CREATE TABLE IF NOT EXISTS research_market(ts INTEGER,coin TEXT,details TEXT,PRIMARY KEY(ts,coin));""")

def metrics(a,h,br):
    c=[x[4] for x in a]; z=[x[4] for x in h]; v=sum(x[5] for x in a[-21:-1])/20
    return dict(candle=a[-1][0],price=c[-1],rsi=rsi(c),macd=macd(c),ema20=ema(z,20),ema50=ema(z,50),ema200=ema(z,200),adx=adx(h),atr=atr(a),relative_volume=a[-1][5]/v if v else None,return_1h=c[-1]/c[-5]-1,return_24h=c[-1]/c[-97]-1,btc_return=br,high20=max(x[2] for x in a[-21:-1]),low20=min(x[3] for x in a[-21:-1]))

def log_signal(db,ts,b,c,status,details):
    db.execute('INSERT OR REPLACE INTO research_signals VALUES(?,?,?,?,?)',(ts,b,c,status,json.dumps(details)))

def init(db):
    db.executescript('''CREATE TABLE IF NOT EXISTS accounts(bot TEXT PRIMARY KEY,cash REAL,peak REAL,day TEXT,day_equity REAL); CREATE TABLE IF NOT EXISTS positions(bot TEXT,coin TEXT,qty REAL,entry REAL,cost REAL,stop REAL,target REAL,opened INTEGER,PRIMARY KEY(bot,coin)); CREATE TABLE IF NOT EXISTS trades(id INTEGER PRIMARY KEY,bot TEXT,coin TEXT,side TEXT,ts INTEGER,price REAL,qty REAL,fee REAL,pnl REAL,reason TEXT); CREATE TABLE IF NOT EXISTS state(key TEXT PRIMARY KEY,value TEXT);''')
    for b in BOTS+['Benchmark']: db.execute('INSERT OR IGNORE INTO accounts VALUES(?,1000,1000,?,1000)',(b,''))
    research_init(db)
    db.commit()

def equity(db,b,prices):
    total=db.execute('SELECT cash FROM accounts WHERE bot=?',(b,)).fetchone()[0]
    for c,q,e,cost in db.execute('SELECT coin,qty,entry,cost FROM positions WHERE bot=?',(b,)):
        px=prices.get(c,e)
        total+=q*px if q>=0 else cost+(-q)*(e-px)-cost*_fee_share(b)   # short: onderpand + winst/verlies
    return total
def _fee_share(b): F=fee_for(b); return F/(1+F)   # instapfee die al van het onderpand af is

# Short (dec 2026, alleen papier): je 'verkoopt' een munt die je niet hebt en koopt hem later terug.
# Onderpand = budget (geen hefboom). Kosten: dezelfde fee/slippage als long + financieringskosten zoals bij
# perpetual futures (FUNDING_8H per 8 uur over de positiewaarde).
FUNDING_8H=.0001
def short(db,b,c,price,budget,stop,target,ts):
    F=fee_for(b); fill=price*(1-SLIP); q=budget/(fill*(1+F)); fee=q*fill*F
    db.execute('UPDATE accounts SET cash=cash-? WHERE bot=?',(budget,b)); db.execute('INSERT INTO positions VALUES(?,?,?,?,?,?,?,?)',(b,c,-q,fill,budget,stop,target,ts)); db.execute('INSERT INTO trades(bot,coin,side,ts,price,qty,fee,pnl,reason) VALUES(?,?,?,?,?,?,?,?,?)',(b,c,'SHORT',ts,fill,q,fee,None,'signal'))

def cover(db,b,c,q,entry,cost,price,opened,ts,reason):
    q=-q; F=fee_for(b); fill=price*(1+SLIP); fee=q*fill*F; funding=q*entry*FUNDING_8H*max(0,ts-opened)/28800
    proceeds=q*entry+q*(entry-fill)-fee-funding     # onderpand na instapfee + resultaat - kosten
    db.execute('UPDATE accounts SET cash=cash+? WHERE bot=?',(proceeds,b)); db.execute('DELETE FROM positions WHERE bot=? AND coin=?',(b,c)); db.execute('INSERT INTO trades(bot,coin,side,ts,price,qty,fee,pnl,reason) VALUES(?,?,?,?,?,?,?,?,?)',(b,c,'COVER',ts,fill,q,fee+funding,proceeds-cost,reason))

def buy(db,b,c,price,budget,stop,target,ts):
    F=fee_for(b); fill=price*(1+SLIP); q=budget/(fill*(1+F)); fee=q*fill*F
    db.execute('UPDATE accounts SET cash=cash-? WHERE bot=?',(budget,b)); db.execute('INSERT INTO positions VALUES(?,?,?,?,?,?,?,?)',(b,c,q,fill,budget,stop,target,ts)); db.execute('INSERT INTO trades(bot,coin,side,ts,price,qty,fee,pnl,reason) VALUES(?,?,?,?,?,?,?,?,?)',(b,c,'BUY',ts,fill,q,fee,None,'signal'))

def sell(db,b,c,q,cost,price,ts,reason):
    fill=price*(1-SLIP); fee=q*fill*fee_for(b); proceeds=q*fill-fee
    db.execute('UPDATE accounts SET cash=cash+? WHERE bot=?',(proceeds,b)); db.execute('DELETE FROM positions WHERE bot=? AND coin=?',(b,c)); db.execute('INSERT INTO trades(bot,coin,side,ts,price,qty,fee,pnl,reason) VALUES(?,?,?,?,?,?,?,?,?)',(b,c,'SELL',ts,fill,q,fee,proceeds-cost,reason))

def cycle(db,data,ts,execution_prices=None):
    LEGACY_ALL=[b for b in globals()['LEGACY_ALL'] if b in BOTS]   # backtests zetten BOTS soms zelf korter
    data={c:([r for r in a if r[0]+900<=ts],[r for r in h if r[0]+3600<=ts]) for c,(a,h) in data.items()}; prices={c:a[-1][4] for c,(a,h) in data.items()}; day=datetime.fromtimestamp(ts,timezone.utc).date().isoformat()
    if not set(['BTC','ETH','SOL']).issubset(data): raise ValueError('Benchmarkdata ontbreekt; geen scan')
    held={c for b,c in db.execute('SELECT bot,coin FROM positions') if b in LEGACY_ALL}
    if not held.issubset(data): raise ValueError('Koersdata bestaande positie ontbreekt; geen scan')
    if any(len(a)<210 or len(h)<210 or ts-(a[-1][0]+900)>1800 for a,h in data.values()): raise ValueError('Onvoldoende of verouderde candles')
    last=db.execute("SELECT value FROM state WHERE key='last'").fetchone(); last=int(last[0]) if last else 0
    if last and ts<=last: return
    if last and any(data[c][0][0][0]>last for c in held): raise ValueError('Datagat: handmatige controle nodig')
    with db:
        for b,c,q,e,cost,stop,target,opened in [r for r in db.execute('SELECT * FROM positions') if r[0] in LEGACY_ALL]:
            for t,o,hi,lo,cl,v in data[c][0]:
                if t<opened or t+900<=last: continue
                if lo<=stop: sell(db,b,c,q,cost,min(o,stop),t+900,'stop (conservatief bij dubbele hit)'); break
                if hi>=target: sell(db,b,c,q,cost,target,t+900,'target'); break
        if not db.execute("SELECT 1 FROM state WHERE key='benchmark'").fetchone():
            for c,w in [('BTC',400),('ETH',300),('SOL',200)]: buy(db,'Benchmark',c,(execution_prices or prices)[c],w,0,0,ts)
            db.execute("INSERT INTO state VALUES('benchmark','1')")
        btc=data['BTC'][0]; br=btc[-1][4]/btc[-97][4]-1; btc_up=btc_uptrend(data['BTC'][1])
        snapshots={c:metrics(a,h,br) for c,(a,h) in data.items()}
        for c,m in snapshots.items(): db.execute('INSERT OR REPLACE INTO research_market VALUES(?,?,?)',(ts,c,json.dumps(m)))
        for b in LEGACY_ALL:
            F=fee_for(b); eq=equity(db,b,prices); cash,old_day,base=db.execute('SELECT cash,day,day_equity FROM accounts WHERE bot=?',(b,)).fetchone()
            if old_day!=day: base=eq; db.execute('UPDATE accounts SET day=?,day_equity=? WHERE bot=?',(day,base,b))
            if eq<=base*.97:
                for c in data: log_signal(db,ts,b,c,'daily_limit',snapshots[c])
                continue
            if b.endswith(BF) and not btc_up:
                for c in data: log_signal(db,ts,b,c,'btc_filter',snapshots[c])
                continue
            for c,(a,h) in data.items():
                if db.execute('SELECT COUNT(*) FROM positions WHERE bot=?',(b,)).fetchone()[0]>=3:
                    log_signal(db,ts,b,c,'position_limit',snapshots[c]); continue
                if db.execute('SELECT 1 FROM positions WHERE bot=? AND coin=?',(b,c)).fetchone():
                    log_signal(db,ts,b,c,'already_held',snapshots[c]); continue
                s=signal(base_name(b),a,h,br if c!='BTC' else 0)
                if not s: log_signal(db,ts,b,c,"no_signal",snapshots[c]); continue
                stop,target=s; p=(execution_prices or prices)[c];
                if not 0<stop<p: log_signal(db,ts,b,c,"gap_invalid_stop",snapshots[c]); continue
                unit=p*(1+SLIP)*(1+F); risk=unit-stop*(1-SLIP)*(1-F)
                if risk<=0: log_signal(db,ts,b,c,"invalid_risk",snapshots[c]); continue
                target=target or (unit+2*risk)/((1-SLIP)*(1-F))
                if target*(1-SLIP)*(1-F)-unit<2*risk-1e-8: log_signal(db,ts,b,c,"reward_too_low",dict(snapshots[c],stop=stop,target=target)); continue
                cash=db.execute('SELECT cash FROM accounts WHERE bot=?',(b,)).fetchone()[0]; budget=min(cash,eq*.01/risk*unit)
                log_signal(db,ts,b,c,'buy' if budget>=10 else 'budget_too_low',dict(snapshots[c],stop=stop,target=target,budget=budget,risk_eur=budget/unit*risk))
                if budget>=10: buy(db,b,c,p,budget,stop,target,ts)
        for b in LEGACY_ALL+['Benchmark']:
            eq=equity(db,b,prices); db.execute('UPDATE accounts SET peak=MAX(peak,?) WHERE bot=?',(eq,b)); peak=db.execute('SELECT peak FROM accounts WHERE bot=?',(b,)).fetchone()[0]; db.execute('INSERT OR REPLACE INTO research_equity VALUES(?,?,?,?)',(ts,b,eq,1-eq/peak if peak else 0))
        old_prices=db.execute("SELECT value FROM state WHERE key='prices'").fetchone(); prices={**(json.loads(old_prices[0]) if old_prices else {}),**prices}
        db.execute("INSERT OR REPLACE INTO state VALUES('last',?)",(str(ts),)); db.execute("INSERT OR REPLACE INTO state VALUES('prices',?)",(json.dumps(prices),))

REASONS={'no_signal':'geen signaal','reward_too_low':'winst < kosten','invalid_fill':'stop ongeldig','gap_invalid_stop':'stop ongeldig',
    'invalid_stop':'stop ongeldig','invalid_risk':'stop ongeldig','daily_limit':'daglimiet 3%','position_limit':'max 3 posities',
    'budget_too_low':'budget te klein','too_small':'budget te klein','spy_filter':'S&P-filter','outside_session':'buiten sessie',
    'buy':'gekocht','entered':'gekocht','checked':'gecontroleerd','btc_filter':'wacht: BTC onder gemiddelde','short':'short geopend'}
QUIET={'no_signal','already_held','checked'}          # komen altijd voor; alleen tonen als er niets anders is
def max_silence(b):
    """Hoe lang een bot zonder logregel mag zijn voordat het rapport alarm slaat (seconden)."""
    if b in etf_live.NAMES: return 4*86400            # beurs: weekend + feestdag
    if b in trend_live.NAMES+daily_live.NAMES: return 30*3600   # 1x per dag
    if b in fast_live.NAMES: return 24*3600           # alleen actief 15:00-18:00 NL
    return 2*3600

def reason(db,b,now=None):
    """Korte uitleg wat een bot de laatste 4 uur deed; waarschuwt als hij niet meer scant."""
    now=int(now or time.time())
    last=db.execute('SELECT MAX(ts) FROM research_signals WHERE bot=?',(b,)).fetchone()[0]
    if last is None: return 'nog geen scan'
    if now-last>max_silence(b): return f'LET OP: geen scan sinds {(now-last)//3600} u'
    since=last-(max_silence(b) if b in trend_live.NAMES+etf_live.NAMES+daily_live.NAMES+fast_live.NAMES else 4*3600)   # venster vanaf de laatste scan
    rows=db.execute('SELECT status,COUNT(*) FROM research_signals WHERE bot=? AND ts>=? GROUP BY status ORDER BY 2 DESC',(b,since)).fetchall()
    loud=[(st,n) for st,n in rows if st not in QUIET]
    st,n=(loud or rows or [('no_signal',0)])[0]
    label=REASONS.get(st,'wacht op setup' if b=='TradeWithPat ORB' else st)
    return f'{label} ({n}x)' if loud else label

def report(db):
    row=db.execute("SELECT value FROM state WHERE key='prices'").fetchone(); prices=json.loads(row[0]) if row else {}; print('\nBot                 Waarde EUR   Rendement    Gesloten   Netto P/L   Laatste 4 uur')
    now=db.execute('SELECT MAX(ts) FROM research_signals').fetchone()[0] or int(time.time())   # 'nu' = laatste scan (werkt ook in backtests)
    for b in sorted(BOTS+['Benchmark'],key=lambda b:equity(db,b,prices),reverse=True):
        e=equity(db,b,prices); n,p=db.execute("SELECT COUNT(*),COALESCE(SUM(pnl),0) FROM trades WHERE bot=? AND side IN ('SELL','COVER')",(b,)).fetchone()
        why='' if b=='Benchmark' else reason(db,b,now)
        print(f'{b:18} {e:10.2f} {e/10-100:10.2f}% {n:10} {p:10.2f}   {why}')

def export_research(db,folder):
    folder=Path(folder); folder.mkdir(parents=True,exist_ok=True)
    for name,query in {'trades':'SELECT * FROM trades ORDER BY id','signals':'SELECT * FROM research_signals ORDER BY ts,bot,coin','performance':'SELECT * FROM research_equity ORDER BY ts,bot','market_data':'SELECT * FROM research_market ORDER BY ts,coin','positions':'SELECT * FROM positions'}.items():
        cur=db.execute(query)
        with (folder/(name+'.csv')).open('w',newline='',encoding='utf-8-sig') as f:
            w=csv.writer(f); w.writerow([d[0] for d in cur.description]); w.writerows(cur)
    buf=io.StringIO()
    with contextlib.redirect_stdout(buf):
        report(db)
        for b in BOTS+['Benchmark']:
            pnls=[x[0] for x in db.execute("SELECT pnl FROM trades WHERE bot=? AND side IN ('SELL','COVER')",(b,))]; wins=sum(x>0 for x in pnls); losses=-sum(x for x in pnls if x<0); gross=sum(x for x in pnls if x>0); dd=db.execute('SELECT MAX(drawdown) FROM research_equity WHERE bot=?',(b,)).fetchone()[0]; fees=db.execute('SELECT COALESCE(SUM(fee),0) FROM trades WHERE bot=?',(b,)).fetchone()[0]
            print(b,'winrate',round(wins/len(pnls)*100,2) if pnls else 'n.v.t.', 'profit factor',round(gross/losses,2) if losses else 'n.v.t.', 'max drawdown vanaf V3',round(dd*100,2) if dd is not None else 'n.v.t.', 'fees',round(fees,2))
        print('Signalen sinds V3:',list(db.execute('SELECT bot,status,COUNT(*) FROM research_signals GROUP BY bot,status')))
    (folder/'daily_report.txt').write_text(buf.getvalue(),encoding='utf-8')

def synthetic(ts):
    rng=random.Random(42); out={}
    for c in COINS:
        series=[]; p=100
        for i in range(1200):
            o=p;p*=1+rng.uniform(-.012,.013); series.append([ts-1200*900+i*900,o,max(o,p)*1.002,min(o,p)*.998,p,rng.uniform(100,300)])
        h=[[g[0][0],g[0][1],max(x[2] for x in g),min(x[3] for x in g),g[-1][4],sum(x[5] for x in g)] for g in [series[i:i+4] for i in range(0,1200,4)]];out[c]=(series,h)
    return out

def refresh_prices(db):
    """Licht koersen bijwerken (2 verzoeken) voor de waarde van open posities en de benchmark,
    nu de zware 15m-scan van 40 munten niet meer draait."""
    global PAIR_MAP
    held=[r[0] for r in db.execute('SELECT DISTINCT coin FROM positions')]
    _,PAIR_MAP=universe(public('AssetPairs'),public('Ticker'))
    row=db.execute("SELECT value FROM state WHERE key='prices'").fetchone(); prices=json.loads(row[0]) if row else {}
    want=set(held)|set(COINS)
    prices.update(live_prices({c:prices.get(c,0) for c in want}))
    db.execute("INSERT OR REPLACE INTO state VALUES('prices',?)",(json.dumps({c:p for c,p in prices.items() if p}),))

def live_tick(db,ts):
    errors=[]
    if INTRADAY_LIVE:
        last=db.execute("SELECT value FROM state WHERE key='last'").fetchone()
        slot=ts//900*900
        if not last or int(last[0])<slot:
            try:
                d=live_data(db); cycle(db,d,slot,live_prices({c:a[-1][4] for c,(a,h) in d.items() if a}))
            except Exception as e: errors.append('15m: '+str(e))
        # Refresh the clock after the slower legacy scan; do not enter on an old candle.
        now=int(time.time())//300*300
        try: orb.live_scan(db,now)
        except Exception as e: errors.append('ORB: '+str(e))
    else:
        try: refresh_prices(db)
        except Exception as e: errors.append('Koersen: '+str(e))
    try: trend_live.live_scan(db,int(time.time()))
    except Exception as e: errors.append('Dagtrend: '+str(e))
    try: etf_live.live_scan(db,int(time.time()))
    except Exception as e: errors.append('ETF: '+str(e))
    try: daily_live.live_scan(db,int(time.time()))
    except Exception as e: errors.append('Dag-trend 19 munten: '+str(e))
    try: fast_live.live_scan(db,int(time.time()))
    except Exception as e: errors.append('Soup SHORT 1m: '+str(e))
    return errors

def main():
    p=argparse.ArgumentParser();p.add_argument('--demo',action='store_true');p.add_argument('--once',action='store_true');p.add_argument('--report',action='store_true'); args=p.parse_args(); db=sqlite3.connect(ROOT/('demo.sqlite' if args.demo else 'paper.sqlite'));init(db)
    if args.report: report(db); export_research(db,ROOT/'research');return
    while True:
        try:
            ts=int(time.time())//300*300
            if args.demo: cycle(db,synthetic(ts//900*900),ts//900*900)
            else:
                for error in live_tick(db,ts): print(error,flush=True)
            report(db); export_research(db,ROOT/("demo_research" if args.demo else "research"))
            if not args.demo:
                try:
                    pending=db.execute("SELECT value FROM state WHERE key='telegram_trade'").fetchone(); sent=int(pending[0]) if pending else 0
                    rows=list(db.execute('SELECT id,bot,coin,side,price,pnl FROM trades WHERE id>? ORDER BY id',(sent,)))
                    for ident,b,c,side,price,pnl in rows:
                        if not send(f'VIRTUEEL | {b} {side} {c} @ EUR {price:.6g}'+(f' | netto resultaat EUR {pnl:.2f}' if pnl is not None else '')): break
                        with db: db.execute("INSERT OR REPLACE INTO state VALUES('telegram_trade',?)",(str(ident),))
                    prev=db.execute("SELECT value FROM state WHERE key='telegram_report'").fetchone(); bucket=ts//14400
                    if not prev or int(prev[0])!=bucket:
                        buf=io.StringIO()
                        with contextlib.redirect_stdout(buf): report(db)
                        if send('PAPER TRADING | '+datetime.now(timezone.utc).isoformat()+'\n'+buf.getvalue()):
                            with db: db.execute("INSERT OR REPLACE INTO state VALUES('telegram_report',?)",(str(bucket),))
                except Exception as e: print('Telegram melding mislukt:',e,flush=True)
        except Exception as e: print('SCAN OVERGESLAGEN:',e,flush=True)
        if args.once or args.demo: break
        time.sleep(max(5,300-time.time()%300+5))
if __name__=='__main__': main()
