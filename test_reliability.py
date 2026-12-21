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
