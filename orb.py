"""Trade with Pat inspired ORB, long-only paper trading. All timestamps UTC seconds."""
from datetime import datetime, time as clock, timezone
from zoneinfo import ZoneInfo
import json, time

NAME = 'TradeWithPat ORB'
NY = ZoneInfo('America/New_York')
STEP = 300

def session(ts):
    day = datetime.fromtimestamp(ts, NY).date()
    start = int(datetime.combine(day, clock(9,30), NY).timestamp())
    return start, start+900, start+3*3600, day.isoformat()

def valid_rows(rows, ts):
    return (len(rows)>=201 and rows[-1][0]==ts-STEP and
            all(b[0]-a[0]==STEP for a,b in zip(rows,rows[1:])))

def setup(rows, ts):
    """Only closed candles; returns status, details, (stop,target) or None."""
    import bot
    rows=[r for r in rows if r[0]+STEP<=ts]
    start,end,cutoff,day=session(ts)
    if not end<ts<=cutoff: return 'outside_session',{},None
    if not valid_rows(rows,ts): return 'missing_5m_history',{},None
    opening=[r for r in rows if start<=r[0]<end]
    if len(opening)!=3: return 'missing_opening_range',{},None
    hi=max(r[2] for r in opening); lo=min(r[3] for r in opening)
    zone_width=.15*(hi-lo)
    if zone_width<=0: return 'invalid_range',{},None
    # Replay session signals deterministically; a close back inside invalidates breakout.
    active=None; result=None; status='waiting_breakout'; detail={'range_high':hi,'range_low':lo}
    for i,r in enumerate(rows):
        if r[0]<end or i<199: continue
        p=r[4]; e=bot.ema([x[4] for x in rows[:i+1]],200)
        detail={'range_high':hi,'range_low':lo,'ema200':e,'candle':r[0]}
        result=None
        if p<=hi or p<=e:
            active=None; status='inside_range_or_below_ema'; continue
        if active is None:
            if rows[i-1][4]<=hi:
                # Confirmed local highs near OR high, known before breakout; fallback OR high.
                pivots=[rows[j][2] for j in range(max(2,i-48),i-2)
                        if rows[j][2]>=max(rows[k][2] for k in (j-2,j-1,j+1,j+2))
                        and abs(rows[j][2]-hi)<=zone_width]
                level=min(pivots,key=lambda x:abs(x-hi)) if pivots else hi
                active=(i,level); status='breakout_wait_retest'
            else: status='waiting_fresh_breakout'
            continue
        j,level=active; lower=level-zone_width; upper=level+zone_width
        detail.update(zone_low=lower,zone_high=upper,breakout=rows[j][0])
        if i-j>12:
            active=None; status='retest_expired'; continue
        if r[3]<lower:
            active=None; status='zone_invalidated'; continue
        if r[3]<=upper and r[2]>=lower and p>upper and p>r[1]:
            # Nearest already confirmed swing high (up to 24h), excluding signal candle.
            highs=[rows[k][2] for k in range(max(2,i-288),i-2)
                   if rows[k][2]>p and rows[k][2]>=max(rows[m][2] for m in (k-2,k-1,k+1,k+2))]
            stop=lower-.05*(hi-lo)
            if not highs: status='no_known_resistance'
            elif stop<=0: status='invalid_stop'
            else: status='confirmed_retest'; result=(stop,min(highs))
            active=None  # only one attempt per breakout
        else: status='waiting_retest'
    return status,detail,result

def cycle(db,data,ts,execution_prices=None):
    import bot
    lastrow=db.execute("SELECT value FROM state WHERE key='orb_last'").fetchone()
    last=int(lastrow[0]) if lastrow else 0
    if ts<=last: return
    held=list(db.execute('SELECT * FROM positions WHERE bot=?',(NAME,)))
    data={c:[r for r in rows if r[0]+STEP<=ts] for c,rows in data.items()}
    # Missing exit history must not be silently skipped.
    for _,c,q,e,cost,stop,target,opened in held:
        needed=max(opened,last)
        rows=data.get(c,[])
        if not rows or rows[-1][0]!=ts-STEP or rows[0][0]>needed or any(y[0]-x[0]!=STEP for x,y in zip(rows,rows[1:])):
            raise ValueError('ORB datagat voor open positie '+c)
    row=db.execute("SELECT value FROM state WHERE key='prices'").fetchone()
    prices=json.loads(row[0]) if row else {}
    prices.update({c:r[-1][4] for c,r in data.items() if r and r[-1][0]==ts-STEP})
    with db:
        for _,c,q,e,cost,stop,target,opened in held:
            for t,o,hi,lo,cl,v in data[c]:
                if t<opened or t+STEP<=last: continue
                if lo<=stop: bot.sell(db,NAME,c,q,cost,min(o,stop),t+STEP,'ORB stop'); break
                if hi>=target: bot.sell(db,NAME,c,q,cost,target,t+STEP,'ORB target'); break
        _,_,_,day=session(ts)
        eq=bot.equity(db,NAME,prices)
        cash,old,base=db.execute('SELECT cash,day,day_equity FROM accounts WHERE bot=?',(NAME,)).fetchone()
        if old!=day:
            base=eq; db.execute('UPDATE accounts SET day=?,day_equity=? WHERE bot=?',(day,base,NAME))
        for c,rows in data.items():
            status,details,s=setup(rows,ts)
            if eq<=base*.97: status,s='daily_limit',None
            elif db.execute('SELECT COUNT(*) FROM positions WHERE bot=?',(NAME,)).fetchone()[0]>=3: status,s='position_limit',None
            elif db.execute('SELECT 1 FROM positions WHERE bot=? AND coin=?',(NAME,c)).fetchone(): status,s='already_held',None
            if s:
                stop,target=s; p=execution_prices[c] if execution_prices is not None else rows[-1][4]
                unit=p*(1+bot.SLIP)*(1+bot.FEE); risk=unit-stop*(1-bot.SLIP)*(1-bot.FEE)
                reward=target*(1-bot.SLIP)*(1-bot.FEE)-unit
                details.update(stop=stop,target=target,price=p,risk_per_unit=risk,reward_per_unit=reward)
                if not 0<stop<p<target or risk<=0: status='gap_invalid_stop_or_target'
                elif reward<2*risk-1e-8: status='reward_too_low'
                else:
                    cash=db.execute('SELECT cash FROM accounts WHERE bot=?',(NAME,)).fetchone()[0]
                    budget=min(cash,eq*.01/risk*unit)
                    details.update(budget=budget,risk_eur=budget/unit*risk)
                    status='buy' if budget>=10 else 'budget_too_low'
                    if budget>=10: bot.buy(db,NAME,c,p,budget,stop,target,ts)
            bot.log_signal(db,ts,NAME,c,status,details)
        eq=bot.equity(db,NAME,prices)
        db.execute('UPDATE accounts SET peak=MAX(peak,?) WHERE bot=?',(eq,NAME))
        peak=db.execute('SELECT peak FROM accounts WHERE bot=?',(NAME,)).fetchone()[0]
        db.execute('INSERT OR REPLACE INTO research_equity VALUES(?,?,?,?)',(ts,NAME,eq,1-eq/peak if peak else 0))
        db.execute("INSERT OR REPLACE INTO state VALUES('orb_last',?)",(str(ts),))
        db.execute("INSERT OR REPLACE INTO state VALUES('prices',?)",(json.dumps(prices),))

def live_scan(db,ts):
    import bot
    import tiktok_strategies as tik
    names=[n for n in tik.NAMES if n not in tik.FAST and n not in tik.BACKTEST_ONLY]
    _,end,cutoff,_=session(ts)
    held=[r[0] for r in db.execute('SELECT DISTINCT coin FROM positions')]
    coins,bot.PAIR_MAP=bot.universe(bot.public('AssetPairs'),bot.public('Ticker'),held)
    data={}
    for c in coins:
        try: data[c]=bot.fetch(c,5)
        except Exception as e: print('5m',c,'overgeslagen:',e,flush=True)
        time.sleep(1.1)
    # Verse klok na het ophalen; instap tegen de actuele koers (niet de oude slotkoers), dus vertraging telt eerlijk mee.
    ts=int(time.time())//STEP*STEP
    px=bot.live_prices({c:rows[-1][4] for c,rows in data.items() if rows})
    # Each engine keeps its own last processed timestamp and accounts.
    try: cycle(db,data,ts,px)
    finally: tik.cycle(db,data,ts,names,px)
