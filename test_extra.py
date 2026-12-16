import unittest,sqlite3
from datetime import datetime
import bot,extra_strategies as ex,tiktok_strategies as tik,orb
class TestExtra(unittest.TestCase):
 def test_registry(self):
  self.assertEqual(len(set(bot.LEGACY_BOTS+[orb.NAME]+tik.NAMES)),46)   # 38 + batch 5 (2) + 6 SHORT-varianten
  self.assertTrue(set(ex.NAMES).isdisjoint(bot.BOTS))
 def test_quant_entry_and_closed(self):
  t=int(datetime(2026,12,8,9,35,tzinfo=ex.NY).timestamp())
  a=[[t-(130-i)*300,100+i*.2,100.5+i*.2,99.5+i*.2,100.3+i*.2,1] for i in range(130)]
  self.assertIsNotNone(tik.setup('Quant NY EMA12',a,t))
  self.assertIsNone(tik.setup('Quant NY EMA12',a,t-300))
 def test_trailing_stop(self):
  old=bot.BOTS;name='Quant NY EMA12';bot.BOTS=old+[name]
  try:
   db=sqlite3.connect(':memory:');bot.init(db);bot.buy(db,name,'BTC',100,100,90,1e8,3600)
   a=[[i*300,100,105,99,104,1] for i in range(13)]
   tik.cycle(db,{'BTC':a},3900,[name]);stop=db.execute('SELECT stop FROM positions').fetchone()[0];self.assertGreater(stop,90)
   tik.cycle(db,{'BTC':a+[[3900,100,101,95,96,1]]},4200,[name]);self.assertEqual(db.execute('SELECT COUNT(*) FROM positions').fetchone()[0],0)
  finally:bot.BOTS=old
if __name__=='__main__':unittest.main()
