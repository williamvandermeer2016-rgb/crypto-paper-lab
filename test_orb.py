import unittest,sqlite3
from datetime import datetime
import bot,orb
import bot
bot.BOTS=list(dict.fromkeys(bot.INTRADAY_BOTS+bot.BOTS))   # gearchiveerde intraday-bots testen alsof ze live staan

class TestORB(unittest.TestCase):
    def setUp(self):
        self.start=int(datetime(2026,12,7,9,30,tzinfo=orb.NY).timestamp())
        self.db=sqlite3.connect(':memory:');bot.init(self.db)
    def fixture(self):
        s=self.start
        a=[[s+i*300,95,96,94,95,1] for i in range(-300,0)]
        a[-15]=[a[-15][0],95,105,94,95,1]
        a += [[s,98,100,97,99,1],[s+300,99,100,96,98,1],[s+600,98,100,97,99,1],
              [s+900,99,104,99,103,1],[s+1200,103,105,102,104,1],[s+1500,100.2,102,99.9,101.5,1]]
        return a,s+1800
    def test_setup_and_entry(self):
        a,t=self.fixture();status,details,signal=orb.setup(a,t);self.assertEqual(status,'confirmed_retest');self.assertEqual(signal[1],105)
        # Nearest resistance offers insufficient net reward: reject it.
        orb.cycle(self.db,{'BTC':a},t,{'BTC':101.5});self.assertEqual(self.db.execute('SELECT status FROM research_signals').fetchone()[0],'reward_too_low')
        # A controlled fixture with a distant breakout high produces a qualifying entry.
        a[-21][2]=120;a[-15][2]=120
        self.db=sqlite3.connect(':memory:');bot.init(self.db)
        orb.cycle(self.db,{'BTC':a},t,{'BTC':101.5})
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM positions WHERE bot=?',(orb.NAME,)).fetchone()[0],1)
        orb.cycle(self.db,{'BTC':a},t,{'BTC':101.5});self.assertEqual(self.db.execute('SELECT COUNT(*) FROM trades').fetchone()[0],1)
        a.append([t,101.5,130,90,100,1]);orb.cycle(self.db,{'BTC':a},t+300)
        self.assertEqual(self.db.execute("SELECT reason FROM trades WHERE side='SELL'").fetchone()[0],'ORB stop')
    def test_session_dst(self):
        for month,offset in [(1,14),(7,13)]:
            dt=datetime(2026,month,5,9,30,tzinfo=orb.NY);s=orb.session(int(dt.timestamp()))[0]
            self.assertEqual(datetime.fromtimestamp(s,orb.timezone.utc).hour,offset)
    def test_legacy_and_migration(self):
        self.db.execute("UPDATE accounts SET cash=777 WHERE bot='Trend'"); self.db.execute('DELETE FROM accounts WHERE bot=?',(orb.NAME,));self.db.commit();bot.init(self.db)
        self.assertEqual(self.db.execute("SELECT cash FROM accounts WHERE bot='Trend'").fetchone()[0],777)
        self.assertEqual(self.db.execute('SELECT cash FROM accounts WHERE bot=?',(orb.NAME,)).fetchone()[0],1000)
        t=self.start//900*900;bot.cycle(self.db,bot.synthetic(t),t)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM research_signals WHERE bot=?',(orb.NAME,)).fetchone()[0],0)
    def test_missing_and_no_lookahead(self):
        a,t=self.fixture(); self.assertEqual(orb.setup(a[:-1],t)[0],'missing_5m_history');self.assertEqual(orb.setup(a+[ [t,1,1000,1,999,1] ],t),orb.setup(a,t))
if __name__=='__main__': unittest.main()
