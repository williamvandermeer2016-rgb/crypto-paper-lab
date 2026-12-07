"""Single-instance experimental Render web service. PostgreSQL stores atomic SQLite snapshots."""
import os,time,threading,sqlite3,io,contextlib,hmac,html,zipfile,tempfile
from pathlib import Path
from flask import Flask,request,Response,send_file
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
@app.get('/')
def index(): return '<meta name="viewport" content="width=device-width, initial-scale=1"><style>body{font-family:system-ui;margin:1.5rem}pre{overflow:auto;background:#eee;padding:1rem}</style><h1>Crypto Paper Lab V3</h1><p>Alleen nepgeld. Gratis Render kan slapen.</p><p>'+html.escape(status)+'</p><pre>'+html.escape(latest)+'</pre><a href="/export">Download onderzoeksrapporten</a>'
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
