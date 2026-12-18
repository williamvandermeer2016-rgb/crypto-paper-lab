"""Single-instance experimental Render web service. PostgreSQL stores atomic SQLite snapshots."""
import os,time,threading,sqlite3,io,contextlib,hmac,html,zipfile,tempfile,shutil,gzip,signal
from pathlib import Path
from flask import Flask,request,Response,send_file,render_template_string
import json
from datetime import datetime, timezone
import psycopg
import bot, storage
from telegram_link import send
try:
    from zoneinfo import ZoneInfo; NL=ZoneInfo('Europe/Amsterdam')
except Exception: NL=timezone.utc
app=Flask(__name__); lock=threading.Lock(); status='No scan yet'; latest=''; dbpath=Path('/tmp/crypto_paper.sqlite')

DB_PATH=os.getenv('DB_PATH')          # gezet = lokale modus (eigen server); leeg = oude Render/PostgreSQL-modus
LOCAL=bool(DB_PATH)
SEED=Path(__file__).resolve().parent/'seed'/'paper_seed.sqlite'
if LOCAL: dbpath=Path(DB_PATH)

def connect(): return psycopg.connect(os.environ['DATABASE_URL'],connect_timeout=15)
def open_local():
    if not dbpath.exists():
        if SEED.exists():
            dbpath.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(SEED,dbpath)
            print('Database aangemaakt uit seed/paper_seed.sqlite (backup 8 dec 2026)',flush=True)
        elif os.getenv('ALLOW_NEW_PAPER_ACCOUNT')!='yes': raise RuntimeError('Geen database; zet seed terug of sta een nieuwe test expliciet toe.')
    db=sqlite3.connect(dbpath,timeout=30); db.execute('PRAGMA journal_mode=WAL'); db.execute('PRAGMA synchronous=NORMAL'); return db
# Render/PostgreSQL-modus (dec 2026): de database leeft als bestand in /tmp zolang de dienst draait.
# Alleen bij de start wordt hij uit PostgreSQL gelezen; terugschrijven gebeurt gecomprimeerd en hooguit
# elke PG_PUSH_SECONDS (standaard 30 min), plus bij afsluiten. Vroeger ging elke scan (elke 5 min) de
# volledige database ongecomprimeerd naar PostgreSQL; daardoor liep de gratis database (1 GB) vol en
# viel hij om. Risico nu: bij een harde crash gaat hooguit ~30 min stand verloren.
PG_PUSH_SECONDS=int(os.getenv('PG_PUSH_SECONDS','1800'))
_pg_loaded=False; _last_push=0.0
def _decode(payload):
    payload=bytes(payload)
    return gzip.decompress(payload) if payload[:2]==b'\x1f\x8b' else payload   # oude snapshots zijn ongecomprimeerd
def load():
    global _pg_loaded,_last_push
    if LOCAL: return open_local()
    if not _pg_loaded:
        with connect() as p:
            p.execute('CREATE TABLE IF NOT EXISTS paper_snapshot (id integer PRIMARY KEY, payload bytea NOT NULL)')
            row=p.execute('SELECT payload FROM paper_snapshot WHERE id=1').fetchone()
        if row: dbpath.write_bytes(_decode(row[0]))
        else:
            if os.getenv('ALLOW_NEW_PAPER_ACCOUNT')!='yes': raise RuntimeError('Geen database; importeer eerst of sta een nieuwe test expliciet toe.')
            dbpath.unlink(missing_ok=True)
        _pg_loaded=True; _last_push=time.time()
        try: compact_pg()
        except Exception as e: print('Opruimen PostgreSQL overgeslagen:',type(e).__name__,flush=True)
    return sqlite3.connect(dbpath)
def push_pg(db=None,force=False):
    """Schrijf de lokale database gecomprimeerd naar PostgreSQL (hooguit elke PG_PUSH_SECONDS, tenzij force)."""
    global _last_push
    if LOCAL or not _pg_loaded: return False
    if not force and time.time()-_last_push<PG_PUSH_SECONDS: return False
    own=db is None
    if own: db=sqlite3.connect(dbpath)
    try: payload=gzip.compress(db.serialize(),6)
    finally:
        if own: db.close()
    with connect() as p: p.execute('INSERT INTO paper_snapshot VALUES(1,%s) ON CONFLICT(id) DO UPDATE SET payload=EXCLUDED.payload',(payload,))
    _last_push=time.time()
    try:
        with psycopg.connect(os.environ['DATABASE_URL'],connect_timeout=15,autocommit=True) as p: p.execute('VACUUM paper_snapshot')
    except Exception: pass
    print(f'Stand opgeslagen in PostgreSQL ({len(payload)//1024} KB gecomprimeerd)',flush=True); return True
def compact_pg():
    """Eenmalig bij start: geef ruimte van oude snapshot-versies terug (tabel heeft maar 1 rij, dus snel)."""
    with psycopg.connect(os.environ['DATABASE_URL'],connect_timeout=15,autocommit=True) as p: p.execute('VACUUM FULL paper_snapshot')
def save(db):
    db.commit()
    if LOCAL: return                      # lokaal: alleen gewijzigde rijen worden geschreven
    try: push_pg(db)
    except Exception as e: print('Opslaan in PostgreSQL mislukt (lokale stand blijft bewaard):',type(e).__name__,flush=True)
def _shutdown(*_):
    try:
        with lock: push_pg(force=True)
    except Exception as e: print('Laatste opslag mislukt:',type(e).__name__,flush=True)
    raise SystemExit(0)
def notify(db,ts):
    row=db.execute("SELECT value FROM state WHERE key='telegram_trade'").fetchone(); sent=int(row[0]) if row else 0
    for ident,b,c,side,price,pnl in db.execute('SELECT id,bot,coin,side,price,pnl FROM trades WHERE id>? ORDER BY id',(sent,)).fetchall():
        if not send(f'VIRTUEEL | {b} {side} {c} @ EUR {price:.6g}'+(f' | netto resultaat EUR {pnl:.2f}' if pnl is not None else '')): break
        db.execute("INSERT OR REPLACE INTO state VALUES('telegram_trade',?)",(str(ident),)); save(db)
    row=db.execute("SELECT value FROM state WHERE key='telegram_report'").fetchone(); bucket=ts//14400
    if not row or int(row[0])!=bucket:
        buf=io.StringIO()
        with contextlib.redirect_stdout(buf): bot.report(db)
        if send('PAPER TRADING | '+bot.datetime.now(bot.timezone.utc).isoformat()+'\n'+buf.getvalue()):
            db.execute("INSERT OR REPLACE INTO state VALUES('telegram_report',?)",(str(bucket),)); save(db)
def alert_errors(db,errors,ts,every=6*3600):
    """Stuur een Telegram-melding bij een scanfout; per soort fout hooguit 1x per 6 uur."""
    for e in errors:
        kind=e.split(':',1)[0]; key='alert_'+kind
        row=db.execute('SELECT value FROM state WHERE key=?',(key,)).fetchone()
        if row and ts-int(row[0])<every: continue
        if send('LET OP | scanfout bij '+kind+': '+e[len(kind)+1:].strip()[:300]+' (volgende melding over deze fout hooguit over 6 uur)'):
            db.execute('INSERT OR REPLACE INTO state VALUES(?,?)',(key,str(ts))); save(db)
GAP_ALERT=20*60      # langer dan 20 min geen scan = de bot heeft stilgelegen (slapen, herstart of storing)
def check_gap(db,ts):
    """Meld via Telegram als er sinds de vorige scan te veel tijd zit. Kan pas na het wakker worden, dus achteraf."""
    row=db.execute("SELECT value FROM state WHERE key='last_tick'").fetchone()
    db.execute("INSERT OR REPLACE INTO state VALUES('last_tick',?)",(str(ts),))
    if not row or ts-int(row[0])<=GAP_ALERT: return None
    a=datetime.fromtimestamp(int(row[0]),NL); b=datetime.fromtimestamp(ts,NL); m=(ts-int(row[0]))//60
    msg=f'LET OP | bot lag stil van {a:%d-%m %H:%M} tot {b:%d-%m %H:%M} ({m//60}u{m%60:02d}m). Waarschijnlijk sliep Render (geen bezoek) of herstartte hij. Check of UptimeRobot aanstaat.'
    print(msg,flush=True)
    try: send(msg)
    except Exception: pass
    return msg
def run_tick():
    """Eén scan: data ophalen, strategieën draaien, opschonen, opslaan, Telegram. Gebruikt door worker en GitHub Actions."""
    global status,latest
    with lock:
        with contextlib.closing(load()) as db:
            bot.init(db); ts=int(time.time())//300*300; status='Scan running'; LOCAL or check_gap(db,ts); errors=bot.live_tick(db,ts); storage.retention(db,vacuum=LOCAL); save(db)
            buf=io.StringIO()
            with contextlib.redirect_stdout(buf): bot.report(db)
            latest=buf.getvalue(); status='Last scan '+datetime.now(NL).strftime('%d %b %Y, %H:%M')+' (NL)'
            if errors: status+=' · '+ '; '.join(errors)
            if errors: print('Scanfout: '+'; '.join(errors),flush=True)       # ook zichtbaar in de Render/GitHub-logs
            try: notify(db,ts); alert_errors(db,errors,ts)
            except Exception: status+=' · Telegram error (check settings)'
    return status
def daily_backup(now=None):
    """Render-modus: 1x per dag (na 03:00 NL) een gecomprimeerde kopie van de database naar Telegram.
    Lokale modus (Oracle) heeft deploy/backup.sh; GitHub Actions maakt zijn eigen backup op branch 'data'.
    Kost ~1-2 MB dataverkeer per dag en geen extra uren (draait in dezelfde scan-loop)."""
    import gzip, telegram_link
    now=now or datetime.now(NL)
    if LOCAL or now.hour<3: return False
    day=now.strftime('%Y-%m-%d')
    with lock:
        with contextlib.closing(load()) as db:
            row=db.execute("SELECT value FROM state WHERE key='telegram_backup'").fetchone()
            if row and row[0]==day: return False
            data=gzip.compress(db.serialize())
            name=f'paper_{now.strftime("%Y%m%d")}.sqlite.gz'
            if not telegram_link.send_document(name,data,f'Crypto Paper Lab backup {now.strftime("%d-%m-%Y")} ({len(data)//1024} KB). Terugzetten: zie LEESMIJ_BACKUP.txt'):
                return False
            db.execute("INSERT OR REPLACE INTO state VALUES('telegram_backup',?)",(day,)); save(db)
    print('Backup naar Telegram verstuurd:',name,flush=True); return True
def worker():
    global status
    while True:
        try: run_tick()
        except Exception as e: status='Scan did not finish: '+type(e).__name__; print(status,flush=True)
        try: daily_backup()
        except Exception as e: print('Backup mislukt:',type(e).__name__,str(e)[:200],flush=True)
        time.sleep(max(5,300-time.time()%300+5))
def authorized():
    a=request.authorization; key=os.getenv('DASHBOARD_PASSWORD',''); return bool(key and a and hmac.compare_digest(a.username or '', 'william') and hmac.compare_digest(a.password or '',key))
@app.before_request
def auth():
    if request.path=='/health': return None
    if not authorized(): return Response('Login required',401,{'WWW-Authenticate':'Basic realm="Paper Lab"'})
@app.get('/health')
def health(): return 'web service reachable (not proof of trading health)'

def dashboard_data(db,trade_limit=25):
    row=db.execute("SELECT value FROM state WHERE key='prices'").fetchone()
    prices=json.loads(row[0]) if row else {}
    accounts=[]
    for name,cash in db.execute('SELECT bot,cash FROM accounts'):
        value=bot.equity(db,name,prices)
        n,pnl,wins=db.execute("SELECT COUNT(*),COALESCE(SUM(pnl),0),COALESCE(SUM(CASE WHEN pnl>0 THEN 1 ELSE 0 END),0) FROM trades WHERE bot=? AND side IN ('SELL','COVER')",(name,)).fetchone()
        dd=storage.max_dd(db,name)
        accounts.append(dict(name=name,value=value,cash=cash,ret=(value/1000-1)*100,n=n,pnl=pnl,win=wins/n*100 if n else None,dd=dd*100 if dd is not None else None))
    accounts.sort(key=lambda a:a['value'],reverse=True)
    history={a['name']:[] for a in accounts}
    for t,b,e in db.execute('SELECT ts,bot,equity FROM research_equity WHERE ts >= (SELECT MAX(ts)-30*86400 FROM research_equity) ORDER BY ts'):
        if b in history: history[b].append([t,round(e,2)])
    positions=[]
    for b,c,q,e,cost,stop,target,opened in db.execute('SELECT * FROM positions ORDER BY bot,coin'):
        mark=prices.get(c,e); positions.append(dict(bot=b,coin=c,value=q*mark,pnl=q*mark-cost,mark_known=c in prices))
    trades=[dict(zip(('bot','coin','side','ts','price','pnl','reason'),r)) for r in db.execute('SELECT bot,coin,side,ts,price,pnl,reason FROM trades ORDER BY id DESC LIMIT ?',(trade_limit,))]
    total_trades=db.execute('SELECT COUNT(*) FROM trades').fetchone()[0]
    last=db.execute("SELECT value FROM state WHERE key='last'").fetchone()
    return dict(accounts=accounts,history=history,positions=positions,trades=trades,total_trades=total_trades,prices=prices,last=int(last[0]) if last else None,total=sum(a['value'] for a in accounts),base=1000*len(accounts),realized=sum(a['pnl'] for a in accounts),closed=sum(a['n'] for a in accounts))

def read_snapshot(**kw):
    # Read a committed snapshot independently of the trading worker; never write to it.
    # Lokaal, en op Render zodra de worker de stand heeft geladen: lees de actuele werkkopie (alleen-lezen).
    if LOCAL or (_pg_loaded and dbpath.exists()):
        if not dbpath.exists(): return None
        with contextlib.closing(sqlite3.connect(f'file:{dbpath}?mode=ro',uri=True,timeout=30)) as db: return dashboard_data(db,**kw)
    with connect() as p:
        row=p.execute('SELECT payload FROM paper_snapshot WHERE id=1').fetchone()
    if not row: return None
    with contextlib.closing(sqlite3.connect(':memory:')) as db:
        db.deserialize(_decode(row[0])); return dashboard_data(db,**kw)     # snapshot is gzip-gecomprimeerd
def read_dashboard(): return read_snapshot()

# ---------- formatting ----------
@app.template_filter('eur')
def f_eur(v):
    if v is None: return '—'
    s=f'€{abs(v):,.2f}'; return '−'+s if v<0 else s
@app.template_filter('pct')
def f_pct(v): return '—' if v is None else f'{v:+.2f}%'.replace('-','−')
@app.template_filter('cls')
def f_cls(v): return '' if not v else ('up' if v>0 else 'down')
@app.template_filter('when')
def f_when(t): return '—' if not t else datetime.fromtimestamp(int(t),NL).strftime('%d %b %Y, %H:%M')
@app.template_filter('price')
def f_price(v):
    if v is None: return '—'
    return f'€{v:,.2f}' if v>=1 else f'€{v:.6g}'

# ---------- markets ----------
TOP20=[('BTC','Bitcoin','#b5620c'),('ETH','Ethereum','#5b6ee1'),('BNB','BNB','#8a6500'),('XRP','XRP','#3a3a46'),
       ('SOL','Solana','#7b3fe4'),('TRX','TRON','#c2262e'),('DOGE','Dogecoin','#7d6420'),('ADA','Cardano','#2a55c9'),
       ('HYPE','Hyperliquid','#17705f'),('LINK','Chainlink','#2a5ada'),('BCH','Bitcoin Cash','#3c6e2e'),('XLM','Stellar','#3a3a46'),
       ('SUI','Sui','#3d7fd9'),('AVAX','Avalanche','#c8323a'),('LTC','Litecoin','#4b5d8f'),('HBAR','Hedera','#3a3a46'),
       ('ZEC','Zcash','#7a5512'),('TON','Toncoin','#1f7fc4'),('DOT','Polkadot','#c4246f'),('SHIB','Shiba Inu','#c2461f')]
ALIASES={'BTC':('XBT','XXBT'),'DOGE':('XDG',),'XLM':('XXLM',),'XRP':('XXRP',),'LTC':('XLTC',),'ETH':('XETH',),'ZEC':('XZEC',)}
QUOTES=('','EUR','ZEUR','USDT','USD','USDC')
def match_coin(key,sym):
    k=str(key).upper()
    for ch in '-/_: ': k=k.replace(ch,'')
    for name in (sym,)+ALIASES.get(sym,()):
        if k.startswith(name) and k[len(name):] in QUOTES: return True
    return False
def markets_view(prices):
    used=set(); coins=[]
    for sym,name,color in TOP20:
        key=next((k for k in prices if match_coin(k,sym)),None)
        if key is not None: used.add(key)
        coins.append(dict(sym=sym,name=name,color=color,price=prices.get(key) if key is not None else None,scanned=key is not None))
    others=sorted((k,v) for k,v in prices.items() if k not in used)
    return coins,others

# ---------- templates ----------
HEAD='''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ title }} · Crypto Paper Lab</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600&display=swap" rel="stylesheet">
<style>
:root{color-scheme:dark}*{box-sizing:border-box}
body{margin:0;background:#000;color:#f2f2f5;font:14px Inter,system-ui,sans-serif}
a{color:#c9c9d1;text-decoration:none}a:hover{color:#fff}
.wrap{max-width:1120px;margin:0 auto}
nav.top{display:flex;align-items:center;justify-content:space-between;gap:24px;padding:28px 0;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:10px;color:#fff;font-weight:500;font-size:15px}
.links{display:flex;align-items:center;gap:28px;flex-wrap:wrap;font-size:13px}.links a.on{color:#fff}
.pill{background:#fff;color:#000!important;padding:12px 22px;border-radius:999px;font-weight:500;display:inline-block}
.ghost{border:1px solid #3a3a44;color:#e9e9ee;padding:12px 22px;border-radius:999px;background:rgba(255,255,255,.03);display:inline-block}
.hero{background:radial-gradient(60% 70% at 72% 62%,#1b1b2a 0%,#08080c 55%,#000 100%);padding:0 24px}
.page{background:radial-gradient(50% 40% at 80% 0%,#1b1b2a 0%,#050507 60%,#000 100%);min-height:100vh;padding:0 24px 64px}
.eyebrow{font-size:12px;color:#b9a0ff;letter-spacing:.08em;text-transform:uppercase;font-weight:500}
h1.title{margin:0;font-weight:300;font-size:clamp(34px,5vw,48px);letter-spacing:-.03em}
.lead{margin:0;font-size:15px;color:#a3a3ae;max-width:540px;line-height:1.55}
.head{display:flex;justify-content:space-between;align-items:flex-end;gap:24px;flex-wrap:wrap;padding:40px 0 28px}
.stack{display:flex;flex-direction:column;gap:10px}.row{display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap}
.chips{display:flex;gap:10px;flex-wrap:wrap}
.chip,.card,.kpi{border:1px solid #1f1f28;border-radius:16px;background:rgba(10,10,14,.75)}
.chip{padding:12px 18px;display:flex;flex-direction:column;gap:4px;min-width:130px}
.chip small,.kpi small{font-size:12px;color:#9a9aa6}
.chip b{font-size:20px;font-weight:500;font-variant-numeric:tabular-nums}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px}
.kpi{padding:20px 22px;display:flex;flex-direction:column;gap:8px}
.kpi b{font-size:30px;font-weight:300;letter-spacing:-.02em;font-variant-numeric:tabular-nums}
.card{padding:22px;min-width:0;margin-top:12px}.card h2{font-size:15px;font-weight:500;margin:0}
.tablebox{overflow-x:auto;margin-top:14px}
table{width:100%;border-collapse:collapse;white-space:nowrap;font-variant-numeric:tabular-nums}
th,td{padding:14px 12px;text-align:right;border-top:1px solid #1a1a22}
th{border-top:0;color:#8c8c98;font-size:12px;text-transform:uppercase;letter-spacing:.06em;font-weight:500}
th:first-child,td:first-child{text-align:left}td.l,th.l{text-align:left}
.up{color:#6ee7b7}.down{color:#ff9e9e}.muted{color:#9a9aa6}
.tag{padding:4px 10px;border-radius:999px;font-size:12px;font-weight:500}
.buy{background:rgba(61,91,255,.2);color:#b3c0ff}.sell{background:rgba(226,101,47,.2);color:#ffb995}
.seg{display:flex;gap:6px;padding:4px;border:1px solid #23232c;border-radius:999px}
.seg button{border:0;cursor:pointer;padding:10px 16px;border-radius:999px;font:500 13px Inter,sans-serif;background:transparent;color:#c9c9d1}
.seg button[aria-pressed=true]{background:#fff;color:#000}
.search{display:flex;align-items:center;gap:10px;border:1px solid #23232c;border-radius:999px;padding:0 16px;height:44px;color:#9a9aa6}
.search input{background:transparent;border:0;outline:none;color:#f2f2f5;font:13px Inter,sans-serif;width:200px}
.note{font-size:12px;color:#8c8c98;margin:14px 0 0;line-height:1.5}
.status{font-size:12px;color:#9a9aa6;border:1px solid #23232c;border-radius:999px;padding:8px 14px;display:inline-block}
.grid2{display:flex;flex-wrap:wrap;gap:12px}.grid2>.card{flex:1 1 320px}.grid2>.wide{flex:2 1 560px}
.coins{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:12px}
.coin{display:flex;align-items:center;gap:14px;padding:16px 18px;border:1px solid #1f1f28;border-radius:16px;background:rgba(10,10,14,.75)}
.badge{width:40px;height:40px;flex:none;border-radius:50%;display:grid;place-items:center;font-size:11px;font-weight:600;color:#fff}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
select{background:#111118;color:#f2f2f5;border:1px solid #2a2a34;border-radius:999px;padding:10px 14px;font:13px Inter,sans-serif}
.legend{display:flex;gap:8px 14px;flex-wrap:wrap;margin-top:12px}.legend label{display:flex;gap:6px;align-items:center;font-size:12px}
#chart{width:100%;height:auto;display:block;margin-top:10px}
@keyframes cpl-wave{0%,100%{transform:translate3d(-8%,0,0) rotate(-5deg) scaleY(1)}50%{transform:translate3d(8%,-18px,0) rotate(6deg) scaleY(1.3)}}
@keyframes cpl-drift{0%,100%{transform:translate(0,0) scale(1)}50%{transform:translate(14%,-12%) scale(1.2)}}
@keyframes cpl-sheen{0%,100%{opacity:.35;transform:translateY(0)}50%{opacity:.9;transform:translateY(-22px)}}
.strip{display:grid;grid-template-columns:repeat(9,minmax(0,1fr));height:300px;border-top:1px solid #1c1c24}
.strip>div{position:relative;overflow:hidden;border-right:1px solid #15151c;background:#040408}.strip>div>div{position:absolute}
@media(max-width:760px){.strip{grid-template-columns:repeat(9,minmax(96px,1fr));overflow-x:auto}.side{display:none!important}}
@media(prefers-reduced-motion:reduce){.strip *{animation:none!important}}
</style></head><body>'''

def NAV(page_cls):
    return '''<div class="'''+page_cls+'''"><div class="wrap"><nav class="top" aria-label="Main">
<a class="brand" href="/" aria-label="Crypto Paper Lab home"><svg width="30" height="30" viewBox="0 0 30 30" aria-hidden="true"><rect width="30" height="30" rx="8" fill="#fff"/><path d="M6 19a9 9 0 0 1 18 0" fill="none" stroke="#000" stroke-width="2.2"/><path d="M15 19V11M11 19l-2-6M19 19l2-6M8 19H6M24 19h-2" stroke="#000" stroke-width="2" stroke-linecap="round"/></svg>Paper Lab</a>
<div class="links"><a href="/markets" class="{{ 'on' if active=='markets' }}">Markets</a><a href="/trades" class="{{ 'on' if active=='trades' }}">Trades</a><a href="/results" class="{{ 'on' if active=='results' }}">Results</a><a class="pill" href="/export">Download reports</a></div>
</nav>'''
FOOT='''</div></div></body></html>'''
ERR='''{% if error %}<div class="card">{{ error }}</div>{% endif %}'''

LANDING=HEAD+NAV('hero')+'''
<div class="row" style="align-items:flex-end;padding:104px 0 72px;gap:48px">
<div class="stack" style="gap:22px;max-width:640px">
<div style="display:inline-flex;align-self:flex-start;align-items:center;gap:10px;padding:4px 14px 4px 4px;border-radius:999px;border:1px solid rgba(160,120,255,.35);background:rgba(255,255,255,.03);font-size:12px;color:#d8d8e0"><span style="background:#7b3fe4;color:#fff;padding:5px 11px;border-radius:999px;font-weight:500">V3 + Strategy Lab</span><span>Paper trading · virtual money only</span></div>
<h1 style="margin:0;font-weight:300;font-size:clamp(44px,6vw,72px);line-height:1.05;letter-spacing:-.035em;color:#e9e9ee">The New Liquid<br><span style="background:linear-gradient(90deg,#8d8d99 0%,#4a4a55 70%,#2a2a33 100%);-webkit-background-clip:text;background-clip:text;color:transparent">Paper Trading</span></h1>
<p class="lead" style="max-width:440px">Trading strategies run side by side against live market prices with virtual euros. Every fill is tracked, nothing real is at risk.</p>
<div class="chips" style="padding-top:6px"><a class="pill" href="/trades">Start paper trading</a><a class="ghost" href="#how">How it works</a></div>
</div>
<div class="side" style="display:flex;align-items:center;gap:14px"><div style="display:flex">
<span aria-hidden="true" style="width:34px;height:34px;border-radius:50%;display:grid;place-items:center;background:#b5620c;color:#fff;font-weight:600;border:2px solid #000">₿</span>
<span aria-hidden="true" style="width:34px;height:34px;border-radius:50%;display:grid;place-items:center;background:#5b6ee1;color:#fff;font-weight:600;border:2px solid #000;margin-left:-10px">Ξ</span>
<span aria-hidden="true" style="width:34px;height:34px;border-radius:50%;display:grid;place-items:center;background:linear-gradient(135deg,#9945ff,#14f195);color:#000;font-weight:600;border:2px solid #000;margin-left:-10px">◎</span></div>
<p style="margin:0;font-size:12px;line-height:1.45;color:#a3a3ae">Live market prices<br>Zero real risk</p></div>
</div></div></div>
<div class="strip" aria-hidden="true">
<div><div style="left:-40%;right:-40%;top:34%;height:120px;border-radius:50%;background:linear-gradient(180deg,#e8ecff 0%,#3d5bff 22%,#101a5c 60%,transparent 100%);filter:blur(5px);animation:cpl-wave 7s ease-in-out infinite"></div></div>
<div><div style="left:-40%;right:-40%;top:44%;height:130px;border-radius:50%;background:linear-gradient(180deg,#fff 0%,#4a6bff 20%,#0e1650 62%,transparent 100%);filter:blur(5px);animation:cpl-wave 7s ease-in-out -1.2s infinite"></div></div>
<div><div style="left:-40%;right:-40%;top:56%;height:120px;border-radius:50%;background:linear-gradient(180deg,#f1e9ff 0%,#5468ff 22%,#0d1448 64%,transparent 100%);filter:blur(5px);animation:cpl-wave 7s ease-in-out -2.4s infinite"></div></div>
<div><div style="left:-40%;right:-40%;top:68%;height:110px;border-radius:50%;background:linear-gradient(180deg,#c8d2ff 0%,#3048d8 26%,#0a0f38 66%,transparent 100%);filter:blur(6px);animation:cpl-wave 7s ease-in-out -3.6s infinite"></div></div>
<div><div style="left:10%;width:80%;bottom:-30px;height:170px;border-radius:50% 50% 0 0;background:linear-gradient(180deg,#ffe6c8 0%,#6a7bff 18%,#1a1f55 55%,#040408 100%);filter:blur(4px);animation:cpl-drift 8s ease-in-out infinite"></div></div>
<div style="background:linear-gradient(180deg,#c9c2f0 0%,#7a7696 45%,#1d1b28 100%)"><div style="inset:20% -30% 30% -30%;border-radius:50%;background:radial-gradient(closest-side,#f6e8d6,#a59ab8 55%,transparent);filter:blur(10px);animation:cpl-drift 9s ease-in-out -2s infinite"></div><div style="left:-20%;right:-20%;top:58%;height:26px;background:linear-gradient(90deg,transparent,#ffd8a8,#fff,#b9a6ff,transparent);filter:blur(4px);animation:cpl-sheen 6s ease-in-out infinite"></div></div>
<div style="background:linear-gradient(180deg,#2a2834 0%,#0c0b12 100%)"><div style="inset:10% 10% 15% 10%;border-radius:45%;background:radial-gradient(closest-side,#e7e3ef,#6d6a7c 55%,transparent);filter:blur(12px);animation:cpl-drift 10s ease-in-out -4s infinite"></div></div>
<div style="background:linear-gradient(180deg,#dcd6ff 0%,#8f7cf0 40%,#3b2d78 100%)"><div style="inset:30% 5% 25% 5%;border-radius:50%;background:radial-gradient(closest-side,#120d24,#3a2b6e 60%,transparent);filter:blur(14px);animation:cpl-drift 8s ease-in-out -1s infinite"></div></div>
<div style="background:linear-gradient(160deg,#e6d4ff 0%,#a88cf5 35%,#6b4bd8 65%,#2a1a5e 100%)"><div style="left:-30%;right:-30%;top:40%;height:90px;border-radius:50%;background:linear-gradient(180deg,transparent,#ffb36b 40%,#ff7a4d 55%,transparent);filter:blur(10px);animation:cpl-wave 6s ease-in-out -2s infinite"></div></div>
</div>
<div class="page" style="min-height:0;padding-top:72px" id="how"><div class="wrap">
<div class="stack" style="padding-bottom:28px"><span class="eyebrow">How it works</span><h2 class="title" style="margin:0;font-weight:300;font-size:clamp(30px,4vw,40px);letter-spacing:-.03em">Strategies compete with virtual euros</h2></div>
<div class="kpis">
<div class="kpi"><small>01 · Scan</small><b style="font-size:18px;font-weight:500">Every 5 / 15 minutes</b><span class="muted" style="line-height:1.5">The bot pulls fresh market prices and lets each strategy decide to buy, hold or sell.</span></div>
<div class="kpi"><small>02 · Trade on paper</small><b style="font-size:18px;font-weight:500">€1,000 per strategy</b><span class="muted" style="line-height:1.5">Each strategy and the benchmark start with their own virtual balance. Fees are counted, real money never moves.</span></div>
<div class="kpi"><small>03 · Report</small><b style="font-size:18px;font-weight:500">Telegram + dashboard</b><span class="muted" style="line-height:1.5">Every trade is pushed to Telegram, with a full report every 4 hours. Results are stored after every scan.</span></div>
</div>
<p class="note"><span class="status">{{ status }}</span></p>
'''+FOOT

TRADES=HEAD+NAV('page')+'''
<div class="head"><div class="stack"><span class="eyebrow">Paper trading</span><h1 class="title">All trades</h1><p class="lead">Every virtual buy and sell the strategies have made, newest first. No real funds are used.</p></div>
{% if data %}<div class="chips"><div class="chip"><small>Open positions</small><b>{{ data.positions|length }}</b></div><div class="chip"><small>Closed trades</small><b>{{ data.closed }}</b></div><div class="chip"><small>Realised P&amp;L</small><b class="{{ data.realized|cls }}">{{ data.realized|eur }}</b></div></div>{% endif %}</div>
'''+ERR+'''{% if data %}
<div class="card" style="margin-top:0"><div class="row"><h2>Open positions</h2><span class="muted" style="font-size:12px">Marked at the last stored price</span></div>
<div class="tablebox"><table><thead><tr><th>Strategy</th><th class="l">Coin</th><th>Market value</th><th>Unrealised*</th></tr></thead><tbody>
{% for p in data.positions %}<tr><td>{{ p.bot }}</td><td class="l">{{ p.coin }}</td><td>{{ p.value|eur }}{{ '' if p.mark_known else '*' }}</td><td class="{{ p.pnl|cls }}">{{ p.pnl|eur }}</td></tr>
{% else %}<tr><td colspan="4" class="muted">No open positions</td></tr>{% endfor %}</tbody></table></div>
<p class="note">* Based on the last stored price, including buy fees but not future sell fees. Without a known price the entry price is used.</p></div>
<div class="card"><div class="row"><div class="seg" role="group" aria-label="Filter trades"><button type="button" data-f="all" aria-pressed="true">All</button><button type="button" data-f="BUY" aria-pressed="false">Buys</button><button type="button" data-f="SELL" aria-pressed="false">Sells</button></div>
<label class="search"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg><span class="sr">Search coin or strategy</span><input id="q" type="search" placeholder="Search coin or strategy"></label></div>
<div class="tablebox"><table><thead><tr><th>Time (NL)</th><th class="l">Strategy</th><th class="l">Coin</th><th class="l">Action</th><th>Price</th><th>Net P&amp;L</th><th class="l">Reason</th></tr></thead><tbody id="rows">
{% for t in data.trades %}<tr data-side="{{ t.side }}" data-q="{{ (t.coin ~ ' ' ~ t.bot)|lower }}"><td>{{ t.ts|when }}</td><td class="l">{{ t.bot }}</td><td class="l">{{ t.coin }}</td><td class="l"><span class="tag {{ 'buy' if t.side=='BUY' else 'sell' }}">{{ 'Buy' if t.side=='BUY' else 'Sell' }}</span></td><td>{{ t.price|price }}</td><td class="{{ t.pnl|cls }}">{{ t.pnl|eur }}</td><td class="l muted">{{ t.reason or '' }}</td></tr>
{% else %}<tr><td colspan="7" class="muted">No trades yet</td></tr>{% endfor %}</tbody></table></div>
<p class="note">Showing {{ data.trades|length }} of {{ data.total_trades }} trades.{% if data.total_trades > data.trades|length %} The full history is in “Download reports”.{% endif %}</p></div>
<script>
(function(){var f='all',q=document.getElementById('q'),rows=document.querySelectorAll('#rows tr[data-side]'),btns=document.querySelectorAll('.seg button');
function apply(){var s=q.value.trim().toLowerCase();rows.forEach(function(r){r.hidden=!((f==='all'||r.dataset.side===f)&&(!s||r.dataset.q.indexOf(s)>-1))})}
btns.forEach(function(b){b.addEventListener('click',function(){f=b.dataset.f;btns.forEach(function(x){x.setAttribute('aria-pressed',x===b?'true':'false')});apply()})});q.addEventListener('input',apply)})();
</script>{% endif %}
<p class="note"><span class="status">{{ status }}</span></p>
'''+FOOT

MARKETS=HEAD+NAV('page')+'''
<div class="head"><div class="stack"><span class="eyebrow">Markets</span><h1 class="title">Top 20 crypto markets</h1><p class="lead">The largest coins by market cap, stablecoins left out. Prices are the last ones the bot stored, in euros.</p></div></div>
'''+ERR+'''{% if data %}<div class="coins">
{% for c in coins %}<div class="coin"><span class="badge" aria-hidden="true" style="background:{{ c.color }}">{{ c.sym }}</span>
<div class="stack" style="gap:3px;flex:1;min-width:0"><span style="font-weight:500;font-size:15px">{{ c.name }}</span><span class="muted" style="font-size:12px">{{ c.sym }}/EUR</span></div>
<div class="stack" style="gap:3px;text-align:right">{% if c.scanned %}<span style="font-weight:500;font-variant-numeric:tabular-nums">{{ c.price|price }}</span><span class="up" style="font-size:12px">Scanned by bot</span>{% else %}<span class="muted">—</span><span class="muted" style="font-size:12px">Not scanned</span>{% endif %}</div></div>
{% endfor %}</div>
{% if others %}<div class="card"><h2>Other coins the bot scans</h2><div class="tablebox"><table><thead><tr><th>Coin</th><th>Last price</th></tr></thead><tbody>{% for k,v in others %}<tr><td>{{ k }}</td><td>{{ v|price }}</td></tr>{% endfor %}</tbody></table></div></div>{% endif %}
<p class="note">Last stored scan: {{ data.last|when }}. The top-20 ranking is a fixed list and can drift from today’s market caps.</p>{% endif %}
'''+FOOT

RESULTS=HEAD+NAV('page')+'''
<div class="head"><div class="stack"><span class="eyebrow">Results</span><h1 class="title">How the lab is doing</h1><p class="lead">All strategies plus the benchmark, combined and side by side. History starts at V3; missing earlier data is not made up.</p></div></div>
'''+ERR+'''{% if data %}{% set diff = data.total - data.base %}
<div class="kpis">
<div class="kpi"><small>Total portfolio</small><b>{{ data.total|eur }}</b><small>Including benchmark</small></div>
<div class="kpi"><small>Total return</small><b class="{{ diff|cls }}">{{ ((data.total/data.base-1)*100 if data.base else 0)|pct }}</b><small class="{{ diff|cls }}">{{ diff|eur }}</small></div>
<div class="kpi"><small>Realised P&amp;L</small><b class="{{ data.realized|cls }}">{{ data.realized|eur }}</b><small>{{ data.closed }} closed trades</small></div>
<div class="kpi"><small>Open positions</small><b>{{ data.positions|length }}</b><small>Including benchmark</small></div>
</div>
<div class="grid2" style="margin-top:12px">
<section class="card wide" style="margin-top:0"><div class="row"><h2>Portfolio value per strategy</h2><label><span class="sr">Period</span><select id="range"><option value="1">24 hours</option><option value="7" selected>7 days</option><option value="30">30 days</option></select></label></div>
<svg id="chart" viewBox="0 0 720 300" role="img" aria-label="Portfolio value per strategy over time"></svg><div id="legend" class="legend"></div></section>
<section class="card" style="margin-top:0"><h2>Return per strategy</h2><div class="tablebox"><table><tbody>
{% for a in data.accounts %}<tr><td>{{ a.name }}</td><td class="{{ a.ret|cls }}">{{ a.ret|pct }}</td></tr>{% endfor %}</tbody></table></div></section>
</div>
<section class="card"><h2>Strategy overview</h2><div class="tablebox"><table><thead><tr><th>Strategy</th><th>Value</th><th>Cash</th><th>Return</th><th>Closed</th><th>Net P&amp;L</th><th>Win rate</th><th>Max drawdown</th></tr></thead><tbody>
{% for a in data.accounts %}<tr><td>{{ a.name }}</td><td>{{ a.value|eur }}</td><td>{{ a.cash|eur }}</td><td class="{{ a.ret|cls }}">{{ a.ret|pct }}</td><td>{{ a.n }}</td><td class="{{ a.pnl|cls }}">{{ a.pnl|eur }}</td><td>{{ '—' if a.win is none else '%.2f%%'|format(a.win) }}</td><td>{{ '—' if a.dd is none else '%.2f%%'|format(a.dd) }}</td></tr>{% endfor %}
</tbody></table></div></section>
<p class="note">Last stored scan: {{ data.last|when }} · <span class="status">{{ status }}</span></p>
<script>
const H={{ data.history|tojson }};const colors=['#9fb0ff','#6ee7b7','#f8c56d','#c4a4ff','#ff9e9e','#64d8ff','#e9a1d9','#d1d56b'];const $=id=>document.getElementById(id);let enabled=new Set(Object.keys(H));
Object.keys(H).forEach((n,i)=>{let l=document.createElement('label'),c=document.createElement('input');c.type='checkbox';c.checked=true;c.style.accentColor=colors[i%colors.length];c.onchange=()=>{c.checked?enabled.add(n):enabled.delete(n);draw()};l.style.color=colors[i%colors.length];l.append(c,document.createTextNode(n));$('legend').append(l)});
function draw(){const svg=$('chart');svg.replaceChildren();let all=Object.values(H).flat();let end=all.length?Math.max(...all.map(p=>p[0])):0;let start=end-Number($('range').value)*86400;let series=Object.entries(H).map(([n,p],i)=>({n,p:p.filter(v=>v[0]>=start),color:colors[i%colors.length]})).filter(s=>enabled.has(s.n));let points=series.flatMap(s=>s.p);
function el(tag,attrs,txt){let e=document.createElementNS('http://www.w3.org/2000/svg',tag);for(let k in attrs)e.setAttribute(k,attrs[k]);if(txt!==undefined)e.textContent=txt;svg.append(e);return e}
if(!points.length){el('text',{x:360,y:150,'text-anchor':'middle',fill:'#9a9aa6'},'No history yet for this selection');return}
let lo=Math.min(1000,...points.map(p=>p[1])),hi=Math.max(1000,...points.map(p=>p[1]));let pad=Math.max(1,(hi-lo)*.1);lo-=pad;hi+=pad;let first=Math.min(...points.map(p=>p[0]));let x=t=>65+(t-first)/Math.max(900,end-first)*630,y=v=>260-(v-lo)/(hi-lo)*230;
for(let i=0;i<5;i++){let v=lo+(hi-lo)*i/4,yy=y(v);el('line',{x1:65,x2:695,y1:yy,y2:yy,stroke:'#1f1f28'});el('text',{x:56,y:yy+4,'text-anchor':'end',fill:'#9a9aa6','font-size':11},'€'+v.toFixed(0))}
el('line',{x1:65,x2:695,y1:y(1000),y2:y(1000),stroke:'#5a5a66','stroke-dasharray':'4 5'});
for(let i=0;i<(end===first?1:4);i++){let t=first+(end-first)*i/3;el('text',{x:x(t),y:283,'text-anchor':i===0?'start':i===3?'end':'middle',fill:'#9a9aa6','font-size':11},new Date(t*1000).toLocaleString('en-GB',{timeZone:'Europe/Amsterdam',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'}))}
for(const s of series){let seg=[];function flush(){if(seg.length>1)el('polyline',{points:seg.map(p=>`${x(p[0])},${y(p[1])}`).join(' '),fill:'none',stroke:s.color,'stroke-width':2});else if(seg.length)el('circle',{cx:x(seg[0][0]),cy:y(seg[0][1]),r:3,fill:s.color});seg=[]}for(const p of s.p){if(seg.length&&p[0]-seg[seg.length-1][0]>900)flush();seg.push(p)}flush()}}
$('range').onchange=draw;draw();
</script>{% endif %}
'''+FOOT

def snapshot(**kw):
    try: data=read_snapshot(**kw); return data,(None if data else 'No stored portfolio yet.')
    except Exception: return None,'Stored data is temporarily unavailable.'

@app.get('/')
def index(): return render_template_string(LANDING,title='Home',active='',status=status)
@app.get('/trades')
def trades_page():
    data,error=snapshot(trade_limit=1000)
    return render_template_string(TRADES,title='Trades',active='trades',data=data,error=error,status=status)
@app.get('/markets')
def markets_page():
    data,error=snapshot(); coins,others=markets_view(data['prices']) if data else ([],[])
    return render_template_string(MARKETS,title='Markets',active='markets',data=data,error=error,coins=coins,others=others,status=status)
@app.get('/results')
def results_page():
    data,error=snapshot()
    return render_template_string(RESULTS,title='Results',active='results',data=data,error=error,status=status)

@app.get('/export')
def export():
    if not lock.acquire(timeout=30): return 'Scan running, try again shortly',503
    try:
        with contextlib.closing(load()) as db, tempfile.TemporaryDirectory() as tmp:
            bot.init(db); bot.export_research(db,tmp); buf=io.BytesIO()
            with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
                for p in Path(tmp).glob('*'): z.write(p,p.name)
                z.writestr('paper.sqlite',db.serialize())
            buf.seek(0); return send_file(buf,mimetype='application/zip',as_attachment=True,download_name='paper_research.zip')
    finally: lock.release()
if __name__=='__main__':
    for key in ('DASHBOARD_PASSWORD',)+(() if LOCAL else ('DATABASE_URL',)):
        if not os.getenv(key): raise SystemExit('Ontbrekende omgevingsvariabele: '+key)
    print('Modus:', 'lokale database '+str(dbpath) if LOCAL else 'PostgreSQL-snapshot (Render)',flush=True)
    if os.getenv('PAUSE_SCANNER')=='yes': status='Scanner gepauzeerd (PAUSE_SCANNER=yes) - alleen dashboard/export'; print(status,flush=True)
    else: threading.Thread(target=worker,daemon=True).start()
    if not LOCAL: signal.signal(signal.SIGTERM,_shutdown)   # Render stuurt SIGTERM bij herstart/deploy
    host,port=os.getenv('HOST','0.0.0.0'),int(os.getenv('PORT','10000'))
    try:
        from waitress import serve; serve(app,host=host,port=port,threads=4)
    except ImportError: app.run(host=host,port=port,debug=False,use_reloader=False)
