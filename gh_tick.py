"""Eén papertrading-scan voor GitHub Actions (geen webserver).

Database: DB_PATH (standaard state/paper.sqlite). De workflow zet die vóór de run terug uit de
Actions-cache (of de data-branch, of seed/paper_seed.sqlite) en bewaart hem daarna weer.
"""
import os, sys, sqlite3, traceback
os.environ.setdefault('DB_PATH', 'state/paper.sqlite')
import render_app as ra

try:
    print(ra.run_tick(), flush=True)
except Exception:
    traceback.print_exc(); sys.exit(1)

if os.getenv('DAILY_REPORT') == 'yes':           # dagrapport voor de data-branch
    import io, contextlib, bot
    with contextlib.closing(sqlite3.connect(os.environ['DB_PATH'])) as db:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf): bot.report(db)
    open('state/daily_report.txt', 'w').write(buf.getvalue())
