"""Voeg de trades van meerdere backtest-databases (bv. per kwartaal) samen tot een database voor analyze_trades.py.

Gebruik: python merge_backtests.py samen.sqlite deel1/backtest.sqlite deel2/backtest.sqlite ...
De delen moeten elk een eigen, niet-overlappende periode beslaan (zie --since in backtest_tiktok.py).
Posities die aan het eind van een deel nog open stonden, hebben geen sluiting en tellen niet mee.
"""
import sqlite3, sys
from pathlib import Path


def main(out, parts):
    Path(out).unlink(missing_ok=True)
    db = sqlite3.connect(out)
    db.execute('CREATE TABLE trades(id INTEGER PRIMARY KEY,bot TEXT,coin TEXT,side TEXT,ts INTEGER,price REAL,qty REAL,fee REAL,pnl REAL,reason TEXT)')
    parts = sorted(parts, key=lambda p: sqlite3.connect(p).execute('SELECT COALESCE(MIN(ts),0) FROM trades').fetchone()[0])
    for p in parts:
        src = sqlite3.connect(p)
        rows = src.execute('SELECT bot,coin,side,ts,price,qty,fee,pnl,reason FROM trades ORDER BY id').fetchall()
        db.executemany('INSERT INTO trades(bot,coin,side,ts,price,qty,fee,pnl,reason) VALUES(?,?,?,?,?,?,?,?,?)', rows)
        print(f'{p}: {len(rows)} trades')
    db.commit()


if __name__ == '__main__':
    if len(sys.argv) < 3: sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2:])
