import unittest

import pandas as pd

from approvals import corrected
from engine2026 import fx_check, fx_warnings
from fx_calendar import fx_sessions


class ReleasePolicy(unittest.TestCase):
    def test_preserve_and_warn(self):
        rows = pd.DataFrame(
            {
                "Close": [33.01570129394531, 33.07789993286133, 32.98500061035156],
                "Low": [33.01580047607422, 33.034000396728516, 32.99300003051758],
            },
            index=pd.to_datetime(["2026-12-22", "2026-12-23", "2026-12-28"]),
        )
        original = rows.copy()
        warnings = list(fx_warnings(rows))
        self.assertEqual([x[1] for x in warnings], ["2026-12-22", "2026-12-28"])
        for ticker, day, code, close, low in warnings:
            self.assertEqual((ticker, code), ("TWD=X", "FX_CLOSE_BELOW_LOW"))
            self.assertEqual([close, low], original.loc[day].tolist())
        pd.testing.assert_frame_equal(original, rows, check_exact=True)

    def test_only_one_missing_day(self):
        start, end = pd.Timestamp("2026-12-24"), pd.Timestamp("2026-12-28")
        gap = pd.Timestamp("2026-12-25")
        locks = {("TWD=X", gap, "NoFixing"): 1}
        rows = pd.DataFrame(
            {"Close": [33.0536994934082, 32.98500061035156]}, index=[start, end]
        )
        with self.assertRaises(ValueError):
            fx_check(rows, start, end)
        fx_check(rows, start, end, locks)
        self.assertEqual(list(fx_sessions(start, end, locks)), [start, end])
        self.assertNotIn(gap, rows.index)
        with self.assertRaises(ValueError):
            fx_check(rows.iloc[:1], start, end, locks)

    def test_exact_correction_values_in_memory(self):
        day = pd.Timestamp("2026-12-21")
        data = {
            "00713.TW": pd.DataFrame({"Dividends": [0.0]}, index=[day]),
            "TWD=X": pd.DataFrame({"Close": [33.0369987487793]}, index=[day]),
        }
        pending = {
            ("00713.TW", day, "Dividends"): {"old": "0", "value": "1.25"},
            ("TWD=X", day, "Close"): {
                "old": "33.0369987487793",
                "value": "33.10380172729492",
            },
        }
        result, _ = corrected(data, None, pending, [])
        self.assertEqual(result["00713.TW"].at[day, "Dividends"], 1.25)
        self.assertEqual(result["TWD=X"].at[day, "Close"], 33.10380172729492)
        self.assertEqual(data["00713.TW"].at[day, "Dividends"], 0.0)
        self.assertEqual(data["TWD=X"].at[day, "Close"], 33.0369987487793)
