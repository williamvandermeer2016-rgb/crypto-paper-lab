"""Experimental long-only reconstructions from video frames; not exact creator rules."""
from datetime import datetime, time as clock
from zoneinfo import ZoneInfo
import json, time
from bisect import bisect_left
NAMES=['Pat Extreme SR','Soup 8AM IFVG','SLC Structure','TJR Liquidity','Pat EMA100']
import extra_strategies as extra
import freqtrade_strategies as ft
import batch3_strategies as batch3
import batch4_strategies as batch4
import batch5_strategies as batch5
NAMES += extra.NAMES + ft.NAMES + batch3.NAMES + batch4.NAMES + batch5.NAMES
BACKTEST_ONLY=set(extra.NAMES)|set(ft.NAMES)|set(batch3.NAMES)|set(batch4.NAMES)|set(batch5.NAMES)
FAST={'Soup 8AM IFVG','TJR Liquidity'}|batch4.FAST
# SHORT-varianten (dec 2026): gespiegelde versie van strategieën waarvan de bron zelf een verkoopkant laat zien.
# Werkwijze: de candles worden omgekeerd (prijs x -> K/x, hoog<->laag), de bestaande long-regels draaien op die
# spiegelbeeldgrafiek, en stop/doel worden terugvertaald. Een uitbraak omhoog in het spiegelbeeld is een uitbraak
# omlaag in het echt. Status (live/backtest, 1m/5m) volgt de long-versie.
SH=' SHORT'
SHORT_BASES=['TradeWithPat ORB','Soup 8AM IFVG','TJR Liquidity','TJR NY Open','Fitz 8AM ORB','Fitz 18:00 ORB']
SHORT_NAMES=[n+SH for n in SHORT_BASES]
NAMES += SHORT_NAMES
FAST |= {n+SH for n in SHORT_BASES if n in FAST}
BACKTEST_ONLY |= {n+SH for n in SHORT_BASES if n in BACKTEST_ONLY or n in FAST}
def is_short(name): return name.endswith(SH)
def _mirror(rows,K):
    return [[r[0],K/r[1],K/r[3],K/r[2],K/r[4],r[5]] for r in rows]
NY=ZoneInfo('America/New_York')

_CACHE={}
def _memo(kind,rows,*args):
    # Candles in een venster liggen vast (gesloten candles), dus dezelfde berekening op hetzelfde venster
    # mag hergebruikt worden. Sleutel: eerste/laatste tijdstempel, lengte en parameters.
    if not rows: return None,None
    key=(kind,rows[0][0],rows[-1][0],len(rows),rows[-1][4],args)
    if len(_CACHE)>20000: _CACHE.clear()
    return key,_CACHE.get(key)

def closed(rows,ts,step):
    # Alleen candles die op tijdstip ts gesloten zijn (r[0]+step<=ts). Candles staan chronologisch.
    if rows and rows[-1][0]+step<=ts: return list(rows)
    return rows[:bisect_left(rows,[ts-step+1])]

def aggregate(rows,step,source=60):
    key,hit=_memo('agg',rows,step,source)
    if hit is not None: return [list(r) for r in hit]
    out=[]; need=step//source; i=0; n=len(rows)
    while i<n:
        t=rows[i][0]//step*step; j=i+1
        while j<n and rows[j][0]//step*step==t: j+=1
        g=rows[i:j]
        if j-i==need and g[0][0]==t:
            ok=True; hi=g[0][2]; lo=g[0][3]
            for x,y in zip(g,g[1:]):
                if y[0]-x[0]!=source: ok=False; break
                if y[2]>hi: hi=y[2]
                if y[3]<lo: lo=y[3]
            if ok: out.append([t,g[0][1],hi,lo,g[-1][4],sum(x[5] for x in g)])
        i=j
    if key: _CACHE[key]=tuple(tuple(r) for r in out)
    return out

def pivots(a,k=2):
    key,hit=_memo('piv',a,k)
    if hit is not None: return list(hit[0]),list(hit[1])
    H=[x[2] for x in a]; L=[x[3] for x in a]; n=len(a); hs=[]; ls=[]
    for i in range(k,n-k):
        h=H[i]; l=L[i]; hok=lok=True
        for j in range(i-k,i+k+1):
            if j==i: continue
            if H[j]>=h: hok=False
            if L[j]<=l: lok=False
        if hok: hs.append(h)
        if lok: ls.append(l)
    if key: _CACHE[key]=(tuple(hs),tuple(ls))
    return hs,ls

def bullish_ifvg(a):
    # Bearish three-candle gap inverted by a later close through upper edge.
    if len(a)<5:return False
    for i in range(max(2,len(a)-12),len(a)-1):
        upper=a[i-2][3]; lower=a[i][2]
        if lower<upper and a[-2][4]<=upper<a[-1][4] and all(x[4]<=upper for x in a[i:-1]):return True
    return False

def setup(name,rows,ts):
    import bot
    if is_short(name):
        base=name[:-len(SH)]
        live=closed(rows,ts,60 if base in FAST else 300)
        if not live or live[-1][4]<=0: return None
        K=2*live[-1][4]**2          # factor 2: spiegelprijzen botsen niet met de cache van de echte candles
        s=setup(base,_mirror(live,K),ts)
        if not s: return None
        stop,target=s; p=live[-1][4]
        stop=K/stop if stop>0 else 0; target=K/target if target else None
        return (stop,target) if stop>p and (target is None or 0<target<p) else None
    if name=='TradeWithPat ORB':     # alleen gebruikt voor de SHORT-variant; de long-ORB heeft een eigen engine
        import orb
        return orb.setup(rows,ts)[2]
    step=60 if name in FAST else 300
    a=closed(rows,ts,step)
    if len(a)<120 or a[-1][0]!=ts-step or any(y[0]-x[0]!=step for x,y in zip(a,a[1:])):return None
    r=a[-1]; prev=a[-2]; p=r[4]; A=bot.atr(a); bullish=p>r[1]; c=[x[4] for x in a]; highs,lows=pivots(a[:-1]); target=None
    if A<=0:return None
    if name in extra.NAMES:return extra.setup(name,a,ts,A)
    if name in ft.NAMES:return ft.setup(name,a,ts,A)
    if name in batch3.NAMES:return batch3.setup(name,a,ts,A)
    if name in batch4.NAMES:return batch4.setup(name,a,ts,A)
    if name in batch5.NAMES:return batch5.setup(name,a,ts,A)
    if name=='Pat Extreme SR':
        prior=a[-50:-2]; lo=min(x[3] for x in prior); hi=max(x[2] for x in prior)
        ok=prev[3]<=lo+.35*A and abs(prev[4]-prev[1])<=.5*A and bullish and p>prev[2] and p-r[1]>=.7*A
        stop=min(lo,prev[3],r[3])-.15*A;target=hi
    elif name=='Pat EMA100':
        e=bot.ema(c,100); old=bot.ema(c[:-1],100)
        near=[x for x in lows if abs(x-e)<=A]
        ok=bool(near) and p>e and e>old and r[3]<=e+.25*A and bullish and p>prev[4]
        stop=min(r[3],max(near) if near else r[3])-.2*A
        target=min([x for x in highs if x>p],default=0)
    elif name=='SLC Structure':
        h=aggregate(a,900,300); hh,ll=pivots(h[:-1]);
        if len(hh)<2 or len(ll)<2:return None
        level=ll[-1]; ok=hh[-1]>hh[-2] and ll[-1]>ll[-2] and r[3]<=level+.5*A and r[3]>=level-.5*A and bullish and p>prev[2]
        stop=min(r[3],level)-.2*A;target=hh[-1]
    elif name=='Soup 8AM IFVG':
        day=datetime.fromtimestamp(ts,NY).date(); start=int(datetime.combine(day,clock(8),NY).timestamp()); end=start+3600
        opening=[x for x in a if start<=x[0]<end]
        if len(opening)!=60 or not end<ts<=end+3*3600:return None
        lo=min(x[3] for x in opening);target=max(x[2] for x in opening)
        after=[x for x in a if end<=x[0]]; sweep=[x for x in after[-30:] if x[3]<lo]
        ok=bool(sweep) and p>lo and bullish_ifvg(after)
        stop=min(x[3] for x in sweep)-.1*A if sweep else 0
    elif name=='TJR Liquidity':
        f=aggregate(a,300); h=aggregate(a,3600); four=aggregate(a,14400)
        if len(f)<25 or len(h)<2:return None
        levels=[x[3] for x in h[-4:-1]+four[-2:-1]]
        # Prior NY session low, only if complete within input window.
        day=datetime.fromtimestamp(ts,NY).date(); start=int(datetime.combine(day,clock(9,30),NY).timestamp())
        session=[x for x in a if start<=x[0]<start+3600]
        if len(session)==60 and h[-1][0]>=start+3600:levels.append(min(x[3] for x in session))
        ok=False;stop=0
        for i in range(max(6,len(f)-12),len(f)-1):
            b=f[i]; swing=max(x[2] for x in f[i-5:i]); sweeps=[x for x in f[i-5:i] if any(x[3]<l<x[4] for l in levels if x[0]>=h[-1][0])]
            if not sweeps or not (b[4]>swing or bullish_ifvg(f[:i+1])):continue
            low=min(x[3] for x in sweeps); mid=(low+b[2])/2
            gap=(f[i-2][2],b[3]) if b[3]>f[i-2][2] else None
            retest=any(x[3]<=mid<=x[2] or (gap and x[3]<=gap[1] and x[2]>=gap[0]) for x in f[i+1:])
            if retest and (p>max(x[2] for x in a[-6:-1]) or bullish_ifvg(a)) and p>low:
                ok=True;stop=low-.1*A;break
    else:raise ValueError(name)
    return (stop,target) if ok and 0<stop<p and (target is None or target>p) else None

def cycle(db,data,ts,names,execution_prices=None):
    import bot
    for name in names:
        strat=bot.base_name(name); F=bot.fee_for(name)   # lage-kosten-variant: zelfde strategie, eigen fee
        step=60 if strat in FAST else 300
        key='last_'+name; row=db.execute('SELECT value FROM state WHERE key=?',(key,)).fetchone(); last=int(row[0]) if row else 0
        if ts<=last:continue
        d={c:closed(a,ts,step) for c,a in data.items()}
        d={c:a for c,a in d.items() if a and a[-1][0]==ts-step and all(y[0]-x[0]==step for x,y in zip(a,a[1:]))}
        held=list(db.execute('SELECT * FROM positions WHERE bot=?',(name,)))
        if any(c not in d or d[c][0][0]>max(opened,last) for _,c,q,e,cost,stop,target,opened in held):continue
        if not d:continue
        row=db.execute("SELECT value FROM state WHERE key='prices'").fetchone(); prices=json.loads(row[0]) if row else {};prices.update({c:a[-1][4] for c,a in d.items()})
        with db:
            for _,c,q,e,cost,stop,target,opened in held:
                for t,o,hi,lo,cl,v in d[c]:
                    if t<opened or t+step<=last:continue
                    if q<0:   # short: stop ligt boven, doel onder
                        if hi>=stop:bot.cover(db,name,c,q,e,cost,max(o,stop),opened,t+step,'stop');break
                        if lo<=target:bot.cover(db,name,c,q,e,cost,target,opened,t+step,'target');break
                        continue
                    if lo<=stop:bot.sell(db,name,c,q,cost,min(o,stop),t+step,'stop');break
                    if hi>=target:bot.sell(db,name,c,q,cost,target,t+step,'target');break
                    if strat=='Quant NY EMA12':
                        history=[x[4] for x in d[c] if x[0]<=t]
                        if len(history)>=12:
                            stop=max(stop,min(cl,bot.ema(history,12)))
                            db.execute('UPDATE positions SET stop=? WHERE bot=? AND coin=?',(stop,name,c))
            eq=bot.equity(db,name,prices); day=datetime.fromtimestamp(ts,NY).date().isoformat(); cash,old,base=db.execute('SELECT cash,day,day_equity FROM accounts WHERE bot=?',(name,)).fetchone()
            if old!=day:base=eq;db.execute('UPDATE accounts SET day=?,day_equity=? WHERE bot=?',(day,base,name))
            for c,a in d.items():
                s=setup(strat,a,ts); status='no_signal'; details={}
                if eq<=base*.97:status='daily_limit'
                elif db.execute('SELECT COUNT(*) FROM positions WHERE bot=?',(name,)).fetchone()[0]>=3:status='position_limit'
                elif db.execute('SELECT 1 FROM positions WHERE bot=? AND coin=?',(name,c)).fetchone():status='already_held'
                elif s and is_short(name):
                    stop,target=s;p=execution_prices[c] if execution_prices is not None else a[-1][4]
                    unit=p*(1-bot.SLIP)*(1-F); risk=stop*(1+bot.SLIP)*(1+F)-unit; multiple=2
                    target=target or (unit-multiple*risk)/((1+bot.SLIP)*(1+F)); details=dict(stop=stop,target=target,price=p,side='short')
                    if not 0<target<p<stop or risk<=0:status='invalid_fill'
                    elif unit-target*(1+bot.SLIP)*(1+F)<multiple*risk-1e-8:status='reward_too_low'
                    else:
                        cash=db.execute('SELECT cash FROM accounts WHERE bot=?',(name,)).fetchone()[0];budget=min(cash,eq*.01/risk*unit);status='short' if budget>=10 else 'budget_too_low'
                        if budget>=10:bot.short(db,name,c,p,budget,stop,target,ts)
                elif s:
                    stop,target=s;p=execution_prices[c] if execution_prices is not None else a[-1][4];unit=p*(1+bot.SLIP)*(1+F); risk=unit-stop*(1-bot.SLIP)*(1-F);multiple=1 if strat=='Erick Range Break' else 2;target=target or (unit+multiple*risk)/((1-bot.SLIP)*(1-F));details=dict(stop=stop,target=target,price=p)
                    if not 0<stop<p<target or risk<=0:status='invalid_fill'
                    elif target*(1-bot.SLIP)*(1-F)-unit<multiple*risk-1e-8:status='reward_too_low'
                    else:
                        cash=db.execute('SELECT cash FROM accounts WHERE bot=?',(name,)).fetchone()[0];budget=min(cash,eq*.01/risk*unit);status='buy' if budget>=10 else 'budget_too_low'
                        if budget>=10:bot.buy(db,name,c,p,budget,stop,target,ts)
                bot.log_signal(db,ts,name,c,status,details)
            eq=bot.equity(db,name,prices);db.execute('UPDATE accounts SET peak=MAX(peak,?) WHERE bot=?',(eq,name));peak=db.execute('SELECT peak FROM accounts WHERE bot=?',(name,)).fetchone()[0];db.execute('INSERT OR REPLACE INTO research_equity VALUES(?,?,?,?)',(ts,name,eq,1-eq/peak));db.execute('INSERT OR REPLACE INTO state VALUES(?,?)',(key,str(ts)));db.execute("INSERT OR REPLACE INTO state VALUES('prices',?)",(json.dumps(prices),))
