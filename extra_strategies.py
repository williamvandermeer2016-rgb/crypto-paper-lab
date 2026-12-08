"""Experimental long-only approximations; all seven initially backtest-only."""
from datetime import datetime,time
from zoneinfo import ZoneInfo
NAMES=['Clarity Sweep Imbalance','Erick Range Break','Pat ORB IFVG','AMN Structure Fib','Quant NY EMA12','AMAS Fib 50-62','Virgin Sweep Zone']
NY=ZoneInfo('America/New_York')

def setup(name,a,ts,A):
    import bot
    from tiktok_strategies import aggregate,pivots,bullish_ifvg
    r=a[-1]; p=r[4]; prev=a[-2]; stop=target=None
    day=datetime.fromtimestamp(ts,NY).date(); start=int(datetime.combine(day,time(9,30),NY).timestamp())
    if name=='Quant NY EMA12':
        if ts!=start+300 or p<=bot.ema([x[4] for x in a],12):return None
        stop=r[3]-.1*A;target=p*1000000 # trailing exit, no fixed profit target
    elif name in ('Erick Range Break','Pat ORB IFVG'):
        opening=[x for x in a if start<=x[0]<start+900]
        if len(opening)!=3 or not start+900<ts<=start+10800:return None
        hi=max(x[2] for x in opening);lo=min(x[3] for x in opening);after=[x for x in a if x[0]>=start+900]
        if name=='Erick Range Break':
            if not prev[4]<=hi<p:return None
            stop=lo-.1*A;target=None
        else:
            if not any(x[4]>hi for x in after[:-1]) or not bullish_ifvg(after) or p<=hi:return None
            stop=min(x[3] for x in after[-6:])-.1*A
    elif name in ('AMN Structure Fib','AMAS Fib 50-62'):
        # Confirmed impulse endpoints, then pullback to 50–62% zone.
        for i in range(len(a)-4,max(3,len(a)-32),-1):
            if a[i][2]<=max(x[2] for x in a[i-2:i]+a[i+1:i+3]):continue
            high=a[i][2]; low=min(x[3] for x in a[i-12:i]); span=high-low
            if span<3*A:continue
            upper=high-.5*span;lower=high-.62*span
            if name=='AMN Structure Fib' and high<=max(x[2] for x in a[i-24:i-12]):continue
            if not lower-.2*A<=r[3]<=upper or p<=r[1] or p<=upper:continue
            if any(x[3]<lower-.2*A for x in a[i+1:-1]):continue
            stop=lower-.2*A;target=high;break
    elif name in ('Clarity Sweep Imbalance','Virgin Sweep Zone'):
        h=aggregate(a,900,300)
        if len(h)<12:return None
        for i in range(len(h)-2,max(5,len(h)-9),-1):
            level=min(x[3] for x in h[i-5:i]);s=h[i]
            if not s[3]<level<s[4]:continue
            if name=='Virgin Sweep Zone':
                # Approximate demand zone and equal lows before sweep.
                if sum(abs(x[3]-level)<=.4*A for x in h[i-5:i])<2:continue
                if not (r[3]<=level+.5*A and p>level and p>r[1]):continue
            else:
                # Bullish imbalance followed by retest; 15m sweep precedes 5m gap.
                recent=[x for x in a if x[0]>=s[0]+900]; gap=None
                for j in range(2,len(recent)-1):
                    if recent[j][3]>recent[j-2][2]:gap=(recent[j-2][2],recent[j][3])
                if not gap or not (r[3]<=gap[1] and r[2]>=gap[0] and p>gap[1] and p>r[1]):continue
            stop=s[3]-.1*A;target=None;break
    return (stop,target) if stop is not None and 0<stop<p and (target is None or target>p) else None
