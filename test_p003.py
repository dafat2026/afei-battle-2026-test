"""Run only against temp copies, test keys and a disposable Git remote."""

import hashlib, json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import pandas as pd
import approvals, feeds, release, update
from engine2026 import fx_check
from fx_calendar import fx_sessions

D = pd.Timestamp("2026-12-21")
X = pd.Timestamp("2026-12-25")


class Isolated(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.root)


class Corrections(Isolated):
    def setUp(self):
        super().setUp()
        subprocess.run(
            ["openssl", "genpkey", "-algorithm", "ED25519", "-out", "private"],
            check=True,
        )
        pub = subprocess.check_output(
            ["openssl", "pkey", "-in", "private", "-pubout"], text=True
        )
        env = patch.dict(os.environ, AFEI_PUBLIC_KEY=pub)
        env.start()
        self.addCleanup(env.stop)
        self.items = []

    def add(self, t="00713.TW", f="Dividends", old="0", v="1.25", op="correct"):
        prev = (
            hashlib.sha256(approvals.encode(self.items[-1])).hexdigest()
            if self.items
            else ""
        )
        r = dict(
            op=op,
            date="2026-12-21",
            ticker=t,
            field=f,
            old=old,
            value=v,
            source="fixture",
            reason="隔離試算",
            previous=prev,
            time="2026-12-28T00:00:00Z",
        )
        item = dict(record=r, signature=approvals.signature(r, "private"))
        self.items.append(item)
        with approvals.LOG.open("ab") as out:
            out.write(approvals.encode(item) + b"\n")

    def test_signed_revaluation_and_offline(self):
        for f in ["index.html", "index_history.csv", "update_status.json"]:
            shutil.copyfile(update.P / f, f)
        # This temporary test journal has its own key and starts at entry zero.
        status = Path("update_status.json")
        meta = json.loads(status.read_text())
        for name in ("journal_size", "journal_digest"):
            meta.pop(name, None)
        status.write_text(json.dumps(meta))
        shutil.copytree(update.P / "market_data", "market_data")
        src = Path("market_data/00713.TW.csv")
        before = src.read_bytes()
        old = update.read(src).at[D, "Dividends"]
        self.add(old=str(old), v=str(old + 1.25))
        with (
            patch.object(update, "P", self.root),
            patch.object(sys, "argv", ["update.py", "--corrections-only"]),
        ):
            update.main()
        self.assertEqual(before, src.read_bytes())
        c = self.root / "candidate"
        self.assertEqual(update.read(c / src).at[D, "Dividends"], old + 1.25)
        records = json.loads((c / "audit.json").read_text())
        self.assertEqual(records[0][1], self.items[0]["record"])
        self.assertTrue(
            any(x[0] == "approved revaluation" and x[1] == "雞歪仁" for x in records)
        )
        with (
            patch.object(update, "P", c),
            patch.object(sys, "argv", ["update.py", "--offline"]),
        ):
            update.main()
        pending = {}
        approvals.load(pending, 1)
        self.assertFalse(pending)
        checkpoint = approvals.checkpoint({})
        approvals.LOG.write_text("")
        with self.assertRaises(ValueError):
            approvals.checkpoint(checkpoint)

    def test_stale_batch_no_partial_write(self):
        self.add("0050.TW", "Close", "93", "94")
        self.add("TWD=X", "Close", "32", "33.1")
        frames = {
            "0050.TW": pd.DataFrame({"Close": [93.0]}, index=[D]),
            "TWD=X": pd.DataFrame({"Close": [33.0]}, index=[D]),
        }
        pending = {}
        approvals.load(pending)
        with self.assertRaisesRegex(ValueError, "stale"):
            approvals.corrected(frames, None, pending, [])
        self.assertEqual(frames["0050.TW"].at[D, "Close"], 93.0)
        frames["TWD=X"].at[D, "Close"] = 32.0
        result, _ = approvals.corrected(frames, None, pending, [])
        self.assertEqual(result["TWD=X"].at[D, "Close"], 33.1)
        self.assertEqual(result["0050.TW"].at[D, "Close"], 94.0)

    def test_revoke_before_publish(self):
        self.add()
        self.add(op="revoke")
        pending = {}
        self.assertFalse(approvals.load(pending))
        self.assertFalse(pending)

    def test_forged_old_value(self):
        self.add()
        approvals.LOG.write_text(
            approvals.LOG.read_text().replace('"old":"0"', '"old":"1"')
        )
        with self.assertRaises(subprocess.CalledProcessError):
            approvals.load()


class Market(unittest.TestCase):
    def test_fx_holiday_needs_evidence(self):
        prices = pd.DataFrame({"Close": [33.0]}, index=[pd.Timestamp("2026-12-24")])
        with self.assertRaises(ValueError):
            fx_check(prices, prices.index[0], X)
        fx_check(prices, prices.index[0], X, {("TWD=X", X, "NoFixing"): 1})
        self.assertNotIn(X, prices.index)
        self.assertNotIn(
            pd.Timestamp("2026-01-01"), fx_sessions("2025-12-31", "2026-01-02")
        )
        self.assertIn(pd.Timestamp("2026-12-24"), fx_sessions(D, X))

    def test_no_arbitrary_fx_exclusion(self):
        with self.assertRaises(ValueError):
            fx_sessions(D, X, {("TWD=X", D, "NoFixing"): 1})

    def test_official_schema_change(self):
        with self.assertRaisesRegex(ValueError, "schema"):
            feeds.parse(
                "0050.TW", dict(title="115年 0050 元大", fields=["x"] * 7, data=[])
            )
        with self.assertRaisesRegex(ValueError, "code"):
            feeds.parse("3105.TWO", dict(code="00937B"))
        with self.assertRaisesRegex(ValueError, "status"):
            feeds.parse("MFI94U", dict(stat="ERROR"))


class Recovery(Isolated):
    def setUp(self):
        super().setUp()
        g = release.git
        g("init", "--bare", "-b", "main", "remote")
        g("init", "-b", "main", "local")
        os.chdir("local")
        g("remote", "add", "origin", str(self.root / "remote"))
        g("config", "user.name", "test")
        g("config", "user.email", "test@example.invalid")
        Path("index.html").write_text("old")
        g("add", ".")
        g("commit", "-m", "old")
        release.PENDING.write_text(json.dumps(dict(previous=g("rev-parse", "HEAD"))))
        Path("index.html").write_text("new")
        g("add", ".")
        g("commit", "-m", "new")
        self.head = g("rev-parse", "HEAD")
        g("push", "origin", "HEAD:main")

    def test_cancel_guard(self):
        with self.assertRaisesRegex(RuntimeError, "Pending"):
            release.guard()
        with self.assertRaises(ValueError):
            release.finish(self.head, "cancelled")
        self.assertTrue(release.PENDING.exists())

    def test_restored(self):
        release.finish(self.head, "restored")
        release.guard()
        self.assertEqual(release.git("show", "origin/main:index.html"), "old")

    def test_confirm(self):
        release.finish(self.head, "published")
        release.guard()
        self.assertEqual(release.git("show", "origin/main:index.html"), "new")

    def test_remote_advanced(self):
        release.git("commit", "--allow-empty", "-m", "concurrent")
        with self.assertRaises(ValueError):
            release.finish(self.head, "restored")

    def test_recovery_push_failure(self):
        release.git("remote", "set-url", "--push", "origin", str(self.root / "missing"))
        with self.assertRaises(subprocess.CalledProcessError):
            release.finish(self.head, "restored")
        self.assertIn(
            "previous", release.git("show", "origin/main:.release-pending.json")
        )
