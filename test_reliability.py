import unittest
from reliability import targets,validate,decorate
import pandas as pd
import exchange_calendars as xc
class Reliability(unittest.TestCase):
 def test_morning(self):
  self.assertEqual(targets('2026-12-21T08:15:00+08:00'),{'tw':'2026-12-18','us':'2026-12-18'})
 def test_afternoon(self):
  self.assertEqual(targets('2026-12-21T16:15:00+08:00'),{'tw':'2026-12-21','us':'2026-12-18'})
 def test_missing(self):
  t={'tw':'2026-01-05','us':'2026-01-05'}; dates=xc.get_calendar('XTAI').sessions_in_range('2025-12-31',t['tw']); d=pd.DataFrame({'Close':1.},index=dates); idx=pd.DataFrame({'TAIEX_Total_Return':1.},index=dates)
  validate({'2330.TW':d},idx,t)
  with self.assertRaises(ValueError): validate({'2330.TW':d.iloc[:-1]},idx,t)
 def test_display(self):
  m={'tw':'2026-12-21','us':'2026-12-18','updated_at':'2026-12-21 16:20:00'}; s=decorate('<p id="status"></p>',m); self.assertEqual(decorate(s,m),s)
 def test_year_end(self):
  self.assertEqual(targets('2027-01-04T16:15:00+08:00'),{'tw':'2026-12-31','us':'2026-12-31'})

 def test_typhoon(self):
  from reliability import sessions
  for day,prior in [('2026-07-10','2026-07-09'),('2026-10-23','2026-10-22')]:
   self.assertEqual(targets(day+'T16:15:00+08:00')['tw'],prior)
   dates=sessions('tw',day); self.assertNotIn(pd.Timestamp(day),dates)
   d=pd.DataFrame({'Close':1.},index=dates); idx=pd.DataFrame({'TAIEX_Total_Return':1.},index=dates)
   validate({'0050.TW':d},idx,{'tw':prior,'us':prior})
   with self.assertRaises(ValueError): validate({'0050.TW':d.iloc[:-1]},idx,{'tw':prior,'us':prior})
 def test_full_history(self):
  from pathlib import Path
  root=Path(__file__).resolve().parent
  raw={p.stem:pd.read_csv(p,parse_dates=['Date']).set_index('Date') for p in (root/'market_data').glob('*.csv')}
  idx=pd.read_csv(root/'index_history.csv',parse_dates=['Date']).set_index('Date')
  if not raw: self.skipTest('no market files')
  target={'tw':idx.index.max().strftime('%Y-%m-%d'),'us':raw['VOO'].index.max().strftime('%Y-%m-%d')}
  validate(raw,idx,target)
