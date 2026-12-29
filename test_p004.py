import unittest
from fx_calendar import completed_fx_day
from reliability import targets,validate
import pandas as pd


class FinalBar(unittest.TestCase):
    def test_london_boundary(self):
        for stamp, expected in [
            ('2026-12-21T16:15:00+08:00','2026-12-18'),
            ('2026-12-21T20:56:02+08:00','2026-12-18'),
            ('2026-12-22T07:59:59+08:00','2026-12-18'),
            ('2026-12-22T08:15:00+08:00','2026-12-21'),
            ('2026-06-16T16:15:00+08:00','2026-06-15'),
            ('2026-06-17T07:15:00+08:00','2026-06-16'),
            ('2027-01-04T08:15:00+08:00','2026-12-31'),
        ]:
            with self.subTest(stamp=stamp):
                self.assertEqual(completed_fx_day(stamp,max(targets(stamp).values()),{}),expected)

    def test_afternoon_reject_open_bar(self):
        from update import P,read
        data=read(P/'market_data/TWD=X.csv').loc[:'2026-12-21']
        target=dict(tw='2026-12-21',us='2026-12-18',fx='2026-12-18')
        idx=read(P/'index_history.csv')
        with self.assertRaisesRegex(ValueError,'FX cutoff mismatch'):
            validate({'TWD=X':data},idx,target)
        validate({'TWD=X':data.loc[:'2026-12-18']},idx,target)
