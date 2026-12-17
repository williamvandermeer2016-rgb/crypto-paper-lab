import unittest,sqlite3
import bot,tiktok_strategies as t
import bot
bot.BOTS=list(dict.fromkeys(bot.INTRADAY_BOTS+bot.BOTS))   # gearchiveerde intraday-bots testen alsof ze live staan
class Test(unittest.TestCase):
 def test_aggregate(self):
  a=[[i*60,10,12,9,11,1] for i in range(6)]
  self.assertEqual(t.aggregate(a,300),[[0,10,12,9,11,5]])
 def test_ifvg(self):
  a=[[i*60,10,11,9,10,1] for i in range(5)]
  a[2]=[120,7,8,6,7,1];a[3]=[180,7,8,6,7,1];a[4]=[240,8,11,8,10,1]
  self.assertTrue(t.bullish_ifvg(a))
 def test_accounts_and_exit(self):
  db=sqlite3.connect(':memory:');bot.init(db);name=t.NAMES[0]
  self.assertEqual(bot.equity(db,name,{}),1000)
  bot.buy(db,name,'BTC',100,100,95,120,300)
  t.cycle(db,{'BTC':[[300,100,130,90,110,1]]},600,[name]); self.assertEqual(db.execute('SELECT COUNT(*) FROM positions').fetchone()[0],0)
  self.assertLess(bot.equity(db,name,{}),1000)
 def test_missing_and_unclosed(self):
  for n in t.NAMES:self.assertIsNone(t.setup(n,[[0,10,11,9,10,1]],60))
if __name__=='__main__':unittest.main()
