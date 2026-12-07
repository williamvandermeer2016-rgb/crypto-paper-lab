"""Single-instance experimental Render web service. PostgreSQL stores atomic SQLite snapshots."""
import os,time,threading,sqlite3,io,contextlib,hmac,html,zipfile,tempfile
from pathlib import Path
from flask import Flask,request,Response,send_file,render_template_string
import json
from datetime import datetime, timezone
import psycopg
import bot
from telegram_link import send
app=Flask(__name__); lock=threading.Lock(); status='Nog geen scan'; latest=''; dbpath=Path('/tmp/crypto_paper.sqlite')

def connect(): return psycopg.connect(os.environ['DATABASE_URL'],connect_timeout=15)
def load():
    with connect() as p:
        p.execute('CREATE TABLE IF NOT EXISTS paper_snapshot (id integer PRIMARY KEY, payload bytea NOT NULL)')
        row=p.execute('SELECT payload FROM paper_snapshot WHERE id=1').fetchone()
    if row: dbpath.write_bytes(bytes(row[0]))
    else:
        if os.getenv('ALLOW_NEW_PAPER_ACCOUNT')!='yes': raise RuntimeError('Geen database; importeer eerst of sta een nieuwe test expliciet toe.')
        dbpath.unlink(missing_ok=True)
    return sqlite3.connect(dbpath)
def save(db):
    db.commit(); payload=db.serialize()
    with connect() as p: p.execute('INSERT INTO paper_snapshot VALUES(1,%s) ON CONFLICT(id) DO UPDATE SET payload=EXCLUDED.payload',(payload,))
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
def worker():
    global status,latest
    while True:
        try:
            with lock:
                with contextlib.closing(load()) as db:
                    bot.init(db); ts=int(time.time())//900*900; status='Scan bezig'; data=bot.live_data(db); bot.cycle(db,data,ts); save(db)
                    buf=io.StringIO()
                    with contextlib.redirect_stdout(buf): bot.report(db)
                    latest=buf.getvalue(); status='Laatste scan UTC '+bot.datetime.now(bot.timezone.utc).isoformat()
                    try: notify(db,ts)
                    except Exception: status+=' | Telegram-fout (controleer instellingen)'
        except Exception as e: status='Scan niet voltooid: '+type(e).__name__; print(status,flush=True)
        time.sleep(max(5,900-time.time()%900+5))
def authorized():
    a=request.authorization; key=os.getenv('DASHBOARD_PASSWORD',''); return bool(key and a and hmac.compare_digest(a.username or '', 'william') and hmac.compare_digest(a.password or '',key))
@app.before_request
def auth():
    if request.path=='/health': return None
    if not authorized(): return Response('Login vereist',401,{'WWW-Authenticate':'Basic realm="Paper Lab"'})
@app.get('/health')
def health(): return 'web service reachable (not proof of trading health)'
def dashboard_data(db):
    row=db.execute("SELECT value FROM state WHERE key='prices'").fetchone()
    prices=json.loads(row[0]) if row else {}
    accounts=[]
    for name,cash in db.execute('SELECT bot,cash FROM accounts'):
        value=bot.equity(db,name,prices)
        n,pnl,wins=db.execute("SELECT COUNT(*),COALESCE(SUM(pnl),0),COALESCE(SUM(CASE WHEN pnl>0 THEN 1 ELSE 0 END),0) FROM trades WHERE bot=? AND side='SELL'",(name,)).fetchone()
        dd=db.execute('SELECT MAX(drawdown) FROM research_equity WHERE bot=?',(name,)).fetchone()[0]
        accounts.append(dict(name=name,value=value,cash=cash,ret=(value/1000-1)*100,n=n,pnl=pnl,win=wins/n*100 if n else None,dd=dd*100 if dd is not None else None))
    accounts.sort(key=lambda a:a['value'],reverse=True)
    history={a['name']:[] for a in accounts}
    for t,b,e in db.execute('SELECT ts,bot,equity FROM research_equity WHERE ts >= (SELECT MAX(ts)-30*86400 FROM research_equity) ORDER BY ts'):
        if b in history: history[b].append([t,round(e,2)])
    positions=[]
    for b,c,q,e,cost,stop,target,opened in db.execute('SELECT * FROM positions ORDER BY bot,coin'):
        mark=prices.get(c,e); positions.append(dict(bot=b,coin=c,value=q*mark,pnl=q*mark-cost,mark_known=c in prices))
    trades=[dict(zip(('bot','coin','side','ts','price','pnl','reason'),r)) for r in db.execute('SELECT bot,coin,side,ts,price,pnl,reason FROM trades ORDER BY id DESC LIMIT 25')]
    last=db.execute("SELECT value FROM state WHERE key='last'").fetchone()
    return dict(accounts=accounts,history=history,positions=positions,trades=trades,last=int(last[0]) if last else None,total=sum(a['value'] for a in accounts),base=1000*len(accounts),realized=sum(a['pnl'] for a in accounts),closed=sum(a['n'] for a in accounts))

def read_dashboard():
    # Read a committed snapshot independently of the trading worker; never write to it.
    with connect() as p:
        row=p.execute('SELECT payload FROM paper_snapshot WHERE id=1').fetchone()
    if not row: return None
    with contextlib.closing(sqlite3.connect(':memory:')) as db:
        db.deserialize(bytes(row[0])); return dashboard_data(db)

@app.get('/')
def index():
    try: data=read_dashboard(); error=None if data else 'Nog geen opgeslagen portefeuille.'
    except Exception: data=None; error='Opgeslagen gegevens tijdelijk niet beschikbaar.'
    return render_template_string(DASHBOARD,data=data,error=error,status=status)

DASHBOARD = '<!doctype html><html lang="nl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Crypto Paper Lab | Dashboard</title><style>\n:root{color-scheme:dark;--bg:#0b1220;--panel:#131e30;--line:#25354b;--muted:#9aacc3;--green:#4adea8;--red:#fb8290;--text:#edf4ff}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:14px system-ui,sans-serif}main{max-width:1280px;margin:auto;padding:28px}header,.row{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}h1{font-size:27px;margin:6px 0}h2{font-size:17px;margin:0 0 16px}.muted,small{color:var(--muted)}.tag{color:#8cd9ff;font-size:11px;letter-spacing:1.6px;font-weight:700}.panel,.kpi{background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:20px;min-width:0}.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px;margin:20px 0}.kpi strong{display:block;font-size:27px;margin:9px 0 3px;font-variant-numeric:tabular-nums}.up{color:var(--green)}.down{color:var(--red)}.layout{display:grid;grid-template-columns:1.65fr 1fr;gap:14px;margin-bottom:14px}.panel{margin-bottom:14px}.layout .panel{margin:0}a,button,select{background:#20324a;color:var(--text);border:1px solid #38516f;border-radius:9px;padding:10px 13px;text-decoration:none;font:inherit;cursor:pointer}a.primary{background:#46cfa1;color:#08291e;border-color:transparent;font-weight:700}.notice{border-left:3px solid #6fa7ec;padding:10px 14px;background:#15243a;margin:16px 0;color:#c5d5e9}.scroll{overflow:auto}table{width:100%;border-collapse:collapse;white-space:nowrap;font-variant-numeric:tabular-nums}th,td{text-align:right;padding:12px 10px;border-bottom:1px solid var(--line)}th{font-size:11px;color:var(--muted);text-transform:uppercase;letter-spacing:.5px}th:first-child,td:first-child{text-align:left}#chart{width:100%;height:auto;display:block}.legend{display:flex;gap:8px 14px;flex-wrap:wrap;margin-top:12px}.legend label{display:flex;gap:5px;align-items:center;font-size:12px}.barrow{display:grid;grid-template-columns:110px 1fr 65px;align-items:center;gap:8px;margin:17px 0;font-size:12px}.track{position:relative;background:#202d41;height:12px;border-radius:4px}.track:after{content:\'\';position:absolute;left:50%;height:100%;border-left:1px solid #a2b3c9}.fill{position:absolute;height:100%;border-radius:3px}.num{text-align:right}footer{color:var(--muted);font-size:12px;margin:20px 0}@media(max-width:850px){.grid{grid-template-columns:repeat(2,minmax(0,1fr))}.layout{grid-template-columns:1fr}}@media(max-width:480px){main{padding:14px}.panel,.kpi{padding:13px}.kpi strong{font-size:20px}.barrow{grid-template-columns:95px 1fr 54px}}\n</style></head><body><main><header><div><div class="tag">PAPER TRADING / RESEARCH</div><h1>Crypto Paper Lab</h1><div class="muted">V3 · Zes strategieën + benchmark · Alleen virtueel geld</div></div><div class="row"><a href="/">Vernieuwen</a><a class="primary" href="/export">↓ Onderzoeksrapporten</a></div></header><div class="notice">{{ status }} · Gratis Render kan slapen. Bereikbaarheid is geen bewijs van een geslaagde scan.</div>{% if error %}<div class="panel">{{error}}</div>{% endif %}{% if data %}\n<div class="grid"><div class="kpi"><small>Totale portefeuille</small><strong id="total"></strong><small>Inclusief benchmark</small></div><div class="kpi"><small>Totaal rendement</small><strong id="ret"></strong><small id="diff"></small></div><div class="kpi"><small>Gerealiseerd resultaat</small><strong id="realized"></strong><small>{{data.closed}} gesloten trades</small></div><div class="kpi"><small>Open posities</small><strong>{{data.positions|length}}</strong><small>Inclusief benchmark</small></div></div>\n<div class="layout"><section class="panel"><div class="row"><h2>Portefeuillewaarde per strategie</h2><select id="range" aria-label="Periode"><option value="1">24 uur</option><option value="7" selected>7 dagen</option><option value="30">30 dagen</option></select></div><div class="muted" id="chartnote">Opgeslagen scanmomenten · EUR</div><svg id="chart" viewBox="0 0 720 300" role="img" aria-label="Historische portefeuillewaarden per strategie"></svg><div id="legend" class="legend"></div></section><section class="panel"><h2>Rendement per strategie</h2><div id="bars"></div></section></div>\n<section class="panel"><h2>Strategieoverzicht</h2><div class="scroll"><table><thead><tr><th>Strategie</th><th>Waarde</th><th>Cash</th><th>Rendement</th><th>Gesloten</th><th>Netto P/L</th><th>Winrate</th><th>Max. drawdown V3</th></tr></thead><tbody id="accounts"></tbody></table></div></section>\n<section class="panel"><h2>Open posities</h2><div class="scroll"><table><thead><tr><th>Strategie</th><th>Coin</th><th>Marktwaarde</th><th>Ongerealiseerd*</th></tr></thead><tbody id="positions"></tbody></table></div><small>* Op basis van laatste opgeslagen koers, inclusief aankoopkosten maar exclusief toekomstige verkoopkosten. Bij ontbrekende koers wordt de instapkoers gebruikt.</small></section>\n<section class="panel"><h2>Laatste transacties</h2><div class="scroll"><table><thead><tr><th>Tijd (NL)</th><th>Strategie</th><th>Coin</th><th>Actie</th><th>Prijs</th><th>Netto P/L</th><th>Reden</th></tr></thead><tbody id="trades"></tbody></table></div></section><footer>Laatste opgeslagen scancyclus: <span id="last"></span>. Historie begint bij V3; ontbrekende eerdere gegevens worden niet verzonnen.</footer>\n<script>\nconst d={{data|tojson}};const eur=new Intl.NumberFormat(\'nl-NL\',{style:\'currency\',currency:\'EUR\'}), pct=x=>x.toLocaleString(\'nl-NL\',{minimumFractionDigits:2,maximumFractionDigits:2})+\'%\', cl=x=>x>0?\'up\':x<0?\'down\':\'\',date=t=>new Date(t*1000).toLocaleString(\'nl-NL\',{timeZone:\'Europe/Amsterdam\'}), $=id=>document.getElementById(id);function put(id,v,n){$(id).textContent=v;if(n!==undefined)$(id).className=cl(n)};put(\'total\',eur.format(d.total));put(\'ret\',pct(d.base?(d.total/d.base-1)*100:0),d.total-d.base);put(\'diff\',eur.format(d.total-d.base));put(\'realized\',eur.format(d.realized),d.realized);put(\'last\',d.last?date(d.last):\'onbekend\');\nfunction tr(id,items){let r=document.createElement(\'tr\');for(const item of items){let c=document.createElement(\'td\');c.textContent=Array.isArray(item)?item[0]:item;if(Array.isArray(item))c.className=item[1];r.append(c)}$(id).append(r)}\nfor(const a of d.accounts)tr(\'accounts\',[a.name,eur.format(a.value),eur.format(a.cash),[pct(a.ret),cl(a.ret)],a.n,[eur.format(a.pnl),cl(a.pnl)],a.win===null?\'—\':pct(a.win),a.dd===null?\'—\':pct(a.dd)]);for(const p of d.positions)tr(\'positions\',[p.bot,p.coin,eur.format(p.value)+(p.mark_known?\'\':\'*\'),[eur.format(p.pnl),cl(p.pnl)]]);if(!d.positions.length)tr(\'positions\',[\'Geen open posities\']);for(const t of d.trades)tr(\'trades\',[date(t.ts),t.bot,t.coin,t.side===\'BUY\'?\'KOOP\':\'VERKOOP\',t.price.toLocaleString(\'nl-NL\',{maximumSignificantDigits:8}),t.pnl===null?\'—\':[eur.format(t.pnl),cl(t.pnl)],t.reason]);if(!d.trades.length)tr(\'trades\',[\'Geen transacties\']);\nconst max=Math.max(1,...d.accounts.map(a=>Math.abs(a.ret)));for(const a of d.accounts){let r=document.createElement(\'div\');r.className=\'barrow\';let label=document.createElement(\'span\');label.textContent=a.name;let track=document.createElement(\'div\');track.className=\'track\';let f=document.createElement(\'div\');f.className=\'fill\';const w=Math.abs(a.ret)/max*49;f.style.width=w+\'%\';f.style.left=(a.ret<0?50-w:50)+\'%\';f.style.background=a.ret<0?\'#fb8290\':\'#4adea8\';track.append(f);let v=document.createElement(\'span\');v.className=\'num \'+cl(a.ret);v.textContent=pct(a.ret);r.append(label,track,v);$(\'bars\').append(r)}\nconst colors=[\'#64d8ff\',\'#4adea8\',\'#f8c56d\',\'#c4a4ff\',\'#fb8290\',\'#8ca5ff\',\'#e9a1d9\'];let enabled=new Set(Object.keys(d.history));Object.keys(d.history).forEach((n,i)=>{let l=document.createElement(\'label\'),c=document.createElement(\'input\');c.type=\'checkbox\';c.checked=true;c.style.accentColor=colors[i%colors.length];c.onchange=()=>{c.checked?enabled.add(n):enabled.delete(n);draw()};l.style.color=colors[i%colors.length];l.append(c,document.createTextNode(n));$(\'legend\').append(l)});\nfunction draw(){const svg=$(\'chart\');svg.replaceChildren();let all=Object.values(d.history).flat();let end=all.length?Math.max(...all.map(p=>p[0])):0;let start=end-Number($(\'range\').value)*86400;let series=Object.entries(d.history).map(([n,p],i)=>({n,p:p.filter(v=>v[0]>=start),color:colors[i%colors.length]})).filter(s=>enabled.has(s.n));let points=series.flatMap(s=>s.p);function el(tag,attrs,txt){let e=document.createElementNS(\'http://www.w3.org/2000/svg\',tag);for(let k in attrs)e.setAttribute(k,attrs[k]);if(txt!==undefined)e.textContent=txt;svg.append(e);return e}if(!points.length){el(\'text\',{x:360,y:150,\'text-anchor\':\'middle\',fill:\'#9aacc3\'},\'Nog geen historische punten voor deze selectie\');return}let lo=Math.min(1000,...points.map(p=>p[1])),hi=Math.max(1000,...points.map(p=>p[1]));let pad=Math.max(1,(hi-lo)*.1);lo-=pad;hi+=pad;let first=Math.min(...points.map(p=>p[0]));let x=t=>65+(t-first)/Math.max(900,end-first)*630,y=v=>260-(v-lo)/(hi-lo)*230;for(let i=0;i<5;i++){let v=lo+(hi-lo)*i/4,yy=y(v);el(\'line\',{x1:65,x2:695,y1:yy,y2:yy,stroke:\'#304058\'});el(\'text\',{x:56,y:yy+4,\'text-anchor\':\'end\',fill:\'#9aacc3\',\'font-size\':11},v.toFixed(0))}el(\'line\',{x1:65,x2:695,y1:y(1000),y2:y(1000),stroke:\'#9aacc3\',\'stroke-dasharray\':\'4 5\'});for(let i=0;i<(end===first?1:4);i++){let t=first+(end-first)*i/3;el(\'text\',{x:x(t),y:283,\'text-anchor\':i===0?\'start\':i===3?\'end\':\'middle\',fill:\'#9aacc3\',\'font-size\':11},new Date(t*1000).toLocaleString(\'nl-NL\',{timeZone:\'Europe/Amsterdam\',month:\'short\',day:\'numeric\',hour:\'2-digit\',minute:\'2-digit\'}))}for(const s of series){let seg=[];function flush(){if(seg.length>1)el(\'polyline\',{points:seg.map(p=>`${x(p[0])},${y(p[1])}`).join(\' \'),fill:\'none\',stroke:s.color,\'stroke-width\':2});else if(seg.length)el(\'circle\',{cx:x(seg[0][0]),cy:y(seg[0][1]),r:3,fill:s.color});seg=[]}for(const p of s.p){if(seg.length&&p[0]-seg[seg.length-1][0]>900)flush();seg.push(p)}flush()}}$(\'range\').onchange=draw;draw();\n</script>{% endif %}</main></body></html>\n'

@app.get('/export')
def export():
    if not lock.acquire(timeout=1): return 'Scan bezig, probeer straks opnieuw',503
    try:
        with contextlib.closing(load()) as db, tempfile.TemporaryDirectory() as tmp:
            bot.init(db); bot.export_research(db,tmp); buf=io.BytesIO()
            with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
                for p in Path(tmp).glob('*'): z.write(p,p.name)
                z.writestr('paper.sqlite',db.serialize())
            buf.seek(0); return send_file(buf,mimetype='application/zip',as_attachment=True,download_name='paper_research.zip')
    finally: lock.release()
if __name__=='__main__':
    for key in ('DATABASE_URL','DASHBOARD_PASSWORD'):
        if not os.getenv(key): raise SystemExit('Ontbrekende omgevingsvariabele: '+key)
    threading.Thread(target=worker,daemon=True).start(); app.run(host='0.0.0.0',port=int(os.getenv('PORT','10000')),debug=False,use_reloader=False)
