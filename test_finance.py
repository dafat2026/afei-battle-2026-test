import unittest,pandas as pd
from finance import holding
class Tests(unittest.TestCase):
 def test_dividend_split(self):
  cal=pd.date_range('2025-12-31',periods=3); d=pd.DataFrame({'Close':[50,50,50],'Dividends':[0,1,0],'Stock Splits':[0,0,2]},index=cal)
  v,l=holding(d,cal,1000000,pd.Series(1,index=cal)); self.assertEqual(l['shares'],[10000,10200,20400]); self.assertEqual(v.tolist(),[1000000,1020000,1020000])
 def test_fx(self):
  cal=pd.date_range('2025-12-31',periods=2); d=pd.DataFrame({'Close':[100,100],'Dividends':[0,0],'Stock Splits':[0,0]},index=cal); v,l=holding(d,cal,1000000,pd.Series([30,33],index=cal),True); self.assertAlmostEqual(v.iloc[-1],1100000)
if __name__=='__main__': unittest.main()
