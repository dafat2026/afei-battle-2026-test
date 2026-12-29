import unittest
import tempfile
import subprocess
import os
from pathlib import Path
from unittest.mock import Mock, patch
import pandas as pd
import approvals
import feeds
import release
from engine2026 import merge, collect, fx_check
from reliability import targets, sessions
from finance import holding
from update import read, P

T = "0050.TW"
D = pd.Timestamp("2026-12-21")
NEXT = pd.Timestamp("2026-12-22")


def frame(day=D, price=93.15, div=0.0, split=0.0):
    return pd.DataFrame(
        {
            "Close": [price],
            "Volume": [123],
            "Dividends": [div],
            "Stock Splits": [split],
        },
        index=pd.DatetimeIndex([day], name="Date"),
    )


EMPTY = frame().iloc[:0]


def quote(t, d):
    return pd.Series({"Close": 93.15})


def join(old, new, locks=None, t=T, payouts=None, source=quote):
    return merge(t, old, new, [D], locks or {}, payouts or {}, source, [])


def batch(tickers, fetch):
    idx = pd.DataFrame({"TAIEX_Total_Return": [1.0]}, index=[D])
    return collect(
        {
            t: pd.concat([frame(d) for d in pd.bdate_range("2026-12-08", D)])
            for t in tickers
        },
        idx,
        dict(tw="2026-12-22", us="2026-12-18"),
        [],
        fetch=fetch,
        official=lambda t, d: pd.Series({"TAIEX_Total_Return": 1.0}),
        payout=lambda *_: {},
        sleep=lambda _: None,
        action_source=lambda *_: {},
        locks={},
    )


class Cases(unittest.TestCase):
    def test_R01(self):
        old = read(P / "market_data/0050.TW.csv")
        out = join(old, EMPTY)
        pd.testing.assert_frame_equal(out, old)
        self.assertEqual(round(out.at[D, "Close"], 2), 93.15)

    def test_R02(self):
        with self.assertRaises(ValueError) as ex:
            batch([T, "0052.TW"], lambda *_: EMPTY)
        for t in [T, "0052.TW", "2026-12-22"]:
            self.assertIn(t, str(ex.exception))

    def test_R03(self):
        for t in [T, "00937B.TWO"]:
            row = ["115/12/21", "1,000", "0", "91.5", "93.25", "91.15", "93.15"]
            j = {"data": [row], "title": "115年12月 0050 元大"}
            if t != T:
                j = {"tables": [dict(j, subtitle="00937B ETF")]}
            with patch("feeds.get", return_value=j):
                feeds.month.cache_clear()
                out = merge(t, EMPTY, EMPTY, [D], {}, {}, feeds.official, [], {})
                self.assertEqual(out.at[D, "Close"], 93.15)
                self.assertEqual(out.at[D, "Volume"], 1000 if t == T else 1000000)
        feeds.month.cache_clear()

    def test_R04(self):
        with self.assertRaisesRegex(ValueError, "offline"):
            join(EMPTY, EMPTY, source=Mock(side_effect=OSError("offline")))

    def test_R05(self):
        old = frame()
        out = join(old, frame(price=94))
        pd.testing.assert_frame_equal(out, old)
        with self.assertRaisesRegex(ValueError, "official conflict"):
            join(old, frame(price=94), source=lambda *_: {"Close": 95})

    def test_R06(self):
        t = "00713.TW"
        new = frame(price=float("nan"), div=1.25)
        out = join(
            EMPTY,
            new,
            t=t,
            payouts={(t, D): 1.25},
            source=lambda *_: pd.Series({"Close": 58.4}),
        )
        self.assertEqual(out.loc[D, ["Close", "Dividends"]].tolist(), [58.4, 1.25])
        with self.assertRaisesRegex(ValueError, "historical Dividends"):
            join(frame(price=58.4), new, t=t)

    def test_R07(self):
        locks = {(T, D, "Dividends"): 1.25}
        first = join(EMPTY, frame(), locks)
        second = join(first, frame(), locks)
        cal = pd.date_range("2025-12-31", D)

        def ledger(v):
            return holding(
                pd.concat([frame(cal[0]), v]), cal, 1000, pd.Series(1, index=cal)
            )[1]

        self.assertEqual(ledger(first), ledger(second))
        self.assertEqual(len(ledger(second)["events"]), 2)

    def test_R08(self):
        with self.assertRaisesRegex(ValueError, "basis review"):
            join(EMPTY, frame(split=2))
        with self.assertRaisesRegex(ValueError, "historical Stock Splits"):
            join(frame(), frame(split=2))
        with self.assertRaisesRegex(ValueError, "invalid"):
            join(EMPTY, frame(div=-1))

    def test_R09(self):
        calls = []

        def fetch(t, s, e):
            calls.append((t, s))
            if len(calls) == 1:
                raise TimeoutError()
            return frame(NEXT)

        result, _ = batch([T, "0052.TW"], fetch)
        self.assertEqual([k for k, _ in calls], [T, T, "0052.TW"])
        self.assertEqual(calls[0][1], pd.Timestamp("2026-12-08"))
        self.assertEqual(len(result), 2)

    def test_R10(self):
        for v in [float("nan"), 0, float("inf")]:
            with self.assertRaises(ValueError):
                fx_check(frame(price=v), D, D)
        with self.assertRaises(ValueError):
            fx_check(frame(), D, NEXT)
        fx_check(frame(price=33), D, D)

    def test_R11(self):
        self.assertEqual(
            targets("2026-12-28T16:22:06+08:00"), dict(tw="2026-12-28", us="2026-12-24")
        )

    def test_R12(self):
        for d in ("2026-10-23", "2026-07-10", "2026-12-25", "2026-12-26"):
            self.assertNotIn(pd.Timestamp(d), sessions("tw", "2026-12-28"))

    def test_R13(self):
        once = join(EMPTY, frame())
        pd.testing.assert_frame_equal(join(once, frame()), once)
        baseline = read(P / "market_data/0050.TW.csv")
        cal = pd.date_range(baseline.index.min(), D)
        calc = lambda data: holding(data, cal, 10000000, pd.Series(1, index=cal))[1]
        self.assertEqual(calc(baseline), calc(join(baseline, EMPTY)))

    def test_R14(self):
        with self.assertRaisesRegex(ValueError, "historical price"):
            join(frame(), frame(), {(T, D, "Close"): 91})
        with self.assertRaisesRegex(ValueError, "historical Dividends"):
            join(frame(), frame(div=1))

    def test_R15(self):
        with tempfile.TemporaryDirectory() as root:
            private = Path(root) / "key"
            pub = Path(root) / "admin"
            subprocess.run(
                ["openssl", "genpkey", "-algorithm", "ED25519", "-out", private],
                check=True,
            )
            subprocess.run(
                ["openssl", "pkey", "-in", private, "-pubout", "-out", pub], check=True
            )
            record = dict(
                previous="",
                ticker=T,
                date="2026-12-21",
                field="Close",
                value=93.15,
                op="lock",
                source="TWSE",
                reason="missing",
            )
            sign = lambda r: dict(record=r, signature=approvals.signature(r, private))
            item = sign(record)
            active, prev = approvals.replay([item], pub)
            self.assertEqual(join(EMPTY, frame(price=94), active).at[D, "Close"], 93.15)
            with self.assertRaises(ValueError):
                approvals.replay([item, sign(dict(record, previous=prev))], pub)
            self.assertFalse(
                approvals.replay(
                    [item, sign(dict(record, op="revoke", previous=prev))], pub
                )[0]
            )
            with self.assertRaises(subprocess.CalledProcessError):
                approvals.replay([dict(item, record=dict(record, value=20))], pub)

    def test_R16(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "index.html").write_text("old")

            def fail(p):
                (p / "index.html").write_text("partial")
                raise OSError("interrupted")

            with self.assertRaises(OSError):
                release.stage(root, fail)
            self.assertFalse((root / "candidate").exists())
            self.assertEqual((root / "index.html").read_text(), "old")
            release.stage(root, lambda p: [(p / k).touch() for k in release.FILES])
            self.assertTrue((root / "candidate/index.html").exists())

    def test_R17(self):
        # Disposable local Git only, no connection to the checkout or GitHub.
        cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as tmp:
            try:
                os.chdir(tmp)
                git = release.git
                git("init", "--bare", "-b", "main", "backup")
                git("init", "-b", "main", "runner")
                os.chdir("runner")
                git("remote", "add", "origin", str(Path(tmp) / "backup"))
                git("config", "user.name", "test")
                git("config", "user.email", "test@example.invalid")
                for content in ["old", "candidate"]:
                    Path("index.html").write_text(content)
                    git("add", "index.html")
                    git("commit", "-m", content)
                    git("push", "origin", "HEAD:main")
                sha = git("rev-parse", "HEAD")
                try:
                    Mock(side_effect=OSError("deploy failed"))()
                except OSError:
                    release.rollback(sha)
                self.assertEqual(git("show", "origin/main:index.html"), "old")
                self.assertEqual(git("show", sha + ":index.html"), "candidate")
            finally:
                os.chdir(cwd)

    def test_R18(self):
        self.assertEqual(
            targets("2027-01-04T16:00:00+08:00"), dict(tw="2026-12-31", us="2026-12-31")
        )


class Integration(unittest.TestCase):
    def test_candidate_round_trip(self):
        import update
        import json
        import sys

        if json.loads((P / "update_status.json").read_text())["tw"] != "2026-12-21":
            self.skipTest("requires original incident snapshot")
        from datetime import datetime

        class Clock(datetime):
            @classmethod
            def now(cls, tz):
                return cls(2026, 12, 22, 16, 0, tzinfo=tz)

        def fetch(t, s, e):
            data = read(P / "market_data" / (t + ".csv"))
            last = data.iloc[-1].copy()
            last["Close"] *= 1.01
            last["Volume"] = 100
            for col in ("Dividends", "Stock Splits", "Capital Gains"):
                if col in last:
                    last[col] = 0.0
            for day in pd.bdate_range(data.index[-1] + pd.Timedelta(days=1), e):
                data.loc[day] = last
            return data.loc[s:e]

        def events(t, s, e):
            data = fetch(t, s, e)
            return {
                (d, k): row[k]
                for d, row in data.iterrows()
                for k in ["Dividends", "Stock Splits", "Capital Gains"]
                if row.get(k, 0)
            }

        def simulate(*args):
            return collect(
                *args,
                fetch=fetch,
                official=lambda t, d: pd.Series(
                    {
                        "TAIEX_Total_Return": read(
                            P / "index_history.csv"
                        ).TAIEX_Total_Return.get(d, 92000.0)
                    }
                ),
                action_source=events,
                payout=lambda *_: {},
                locks={},
                sleep=lambda _: None,
            )

        with tempfile.TemporaryDirectory() as tmp:
            import shutil

            root = Path(tmp)
            for f in release.FILES:
                if f == "market_data":
                    shutil.copytree(P / f, root / f)
                elif f != "audit.json":
                    shutil.copyfile(P / f, root / f)
            with (
                patch.object(update, "P", root),
                patch("approvals.LOG", root / "approvals.jsonl"),
                patch.object(update, "datetime", Clock),
                patch.object(update, "collect", simulate),
                patch.object(sys, "argv", ["update.py"]),
            ):
                update.main()
            candidate = root / "candidate"
            self.assertEqual(
                json.loads((candidate / "update_status.json").read_text())["tw"],
                "2026-12-22",
            )
            for p in (root / "market_data").glob("*.csv"):
                old = read(p)
                pd.testing.assert_frame_equal(
                    read(candidate / "market_data" / p.name).loc[
                        old.index, old.columns
                    ],
                    old,
                    check_dtype=False,
                    check_exact=True,
                )
            with (
                patch.object(update, "P", candidate),
                patch.object(sys, "argv", ["update.py", "--offline"]),
            ):
                update.main()
