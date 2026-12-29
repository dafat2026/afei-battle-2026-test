from approvals import checkpoint, load, corrected
import argparse
import json
import re
from engine2026 import collect, fx_warnings
from fx_calendar import completed_fx_day
from release import stage
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import pandas as pd
from finance import calculate
from reliability import targets, validate, decorate

P = Path(__file__).resolve().parent
BASE = "2025-12-31"
END = "2026-12-31"


def read(f):
    return (
        pd.read_csv(f, parse_dates=["Date"], float_precision="round_trip")
        .set_index("Date")
        .sort_index()
    )


def ticker(k):
    return (
        "BRK-B"
        if k == "BRKB"
        else k + (".TWO" if k in {"5314", "3105", "00937B"} else ".TW")
        if k[0].isdigit()
        else k
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--overlap", type=int, default=14)
    ap.add_argument(
        "--corrections-only",
        action="store_true",
        help="Stage signed historical corrections at the existing cutoffs without downloading",
    )
    a = ap.parse_args()
    if a.offline and a.corrections_only:
        ap.error("choose one mode")
    html = (P / "index.html").read_text()
    old = json.loads(
        re.search(
            r'<script type="application/json" id="market">(.*?)</script>', html, re.S
        )[1]
    )
    players = old["players"]
    bench = {n: {n: 1} for n in old["bench"]}
    keys = set(k for w in (players | bench).values() for k in w) - {"現金", "台股大盤"}
    tickers = {ticker(k) for k in keys} | {"TWD=X", "^TWII"}
    now = datetime.now(ZoneInfo("Asia/Taipei"))
    target = targets(now)
    cutoff = max(target.values())
    raw = {}
    idx = read(P / "index_history.csv")
    meta_path = P / "update_status.json"
    previous = json.loads(meta_path.read_text()) if meta_path.exists() else {}
    journal = checkpoint(previous) if not a.offline else {}
    pending = {}
    locks = load(pending, previous.get("journal_size", 0)) if not a.offline else {}
    if not a.offline and not a.corrections_only:
        target["fx"] = completed_fx_day(now, cutoff, locks)
    if a.corrections_only:
        if not pending:
            raise ValueError("no new signed corrections")
        target = {k: previous[k] for k in ("tw", "us")}
        cutoff = old["dates"][-1]
        if "fx" in previous:
            target["fx"] = previous["fx"]
    if (
        not a.offline
        and not pending
        and not a.force
        and all(previous.get(k, "") >= v for k, v in target.items())
    ):
        print("SKIP: completed sessions already published", target)
        return
    raw = {t: read(P / "market_data" / f"{t}.csv") for t in tickers}
    log = []
    if a.offline:
        cutoff = old["dates"][-1]
    else:
        validate(raw, idx, previous)
        for t, day, field in locks:
            if t not in raw and t != "MFI94U":
                raise ValueError("unknown approved ticker " + t)
            if field == "NoFixing" and day in raw[t].index:
                raise ValueError("cannot exclude existing FX quote")
        if pending:
            historic = pd.DatetimeIndex(old["dates"])
            baseline = calculate(raw, idx, historic, players, bench, ticker)[0]
            if baseline != old["series"]:
                raise ValueError("baseline performance mismatch")
            raw, idx = corrected(raw, idx, pending, log)
            validate(raw, idx, previous)
            approved = calculate(raw, idx, historic, players, bench, ticker)[0]
        try:
            if not a.corrections_only:
                raw, idx = collect(
                    raw,
                    idx,
                    target,
                    log,
                    a.overlap,
                    **({"locks": locks} if locks else {}),
                )
            if checkpoint(previous) != journal:
                raise ValueError("approval log changed during run")
        finally:
            print(json.dumps(log, ensure_ascii=False))
        validate(raw, idx, target)
        for warning in fx_warnings(raw["TWD=X"]):
            log.append(warning)
            print("::warning::" + json.dumps(warning))
    if cutoff < old["dates"][-1]:
        raise ValueError("date regression")
    cal = pd.date_range(BASE, cutoff)
    data = dict(old)
    data["dates"] = cal.strftime("%Y-%m-%d").tolist()
    data["series"], ledger, risk = calculate(raw, idx, cal, players, bench, ticker)
    data["risk"] = risk
    data["source"] = "V1.7.3 股數帳務試算｜除息日再投入｜小韭菜沿用扣20百分點"
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace(
        "<", "\\u003c"
    )
    html = re.sub(
        r'(<script type="application/json" id="market">).*?(</script>)',
        lambda m: m[1] + payload + m[2],
        html,
        flags=re.S,
    ).replace("V1.6", "V1.7")
    if a.offline:
        for n, series in data["series"].items():
            if (
                len(series) != len(old["series"][n])
                or max(abs(x - y) for x, y in zip(series, old["series"][n])) > 0.00001
            ):
                raise ValueError("Offline mismatch " + n)
        print("Offline verification passed; no files changed")
        return
    meta = {**journal, **target, "updated_at": now.strftime("%Y-%m-%d %H:%M:%S")}
    html = decorate(html, meta)
    # A Taiwan afternoon snapshot still awaits the US close. Archive that
    # provisional valuation in Git and report every change to the unfinished day.
    final = min(previous["tw"], previous["us"], previous.get("fx", previous["tw"]))
    for n, series in data["series"].items():
        for pos, (day, before, after) in enumerate(
            zip(old["dates"], old["series"][n], series)
        ):
            if pending:
                expected = approved[n][pos]
                if before != expected:
                    log.append(["approved revaluation", n, day, before, expected])
                before = expected
            if before == after:
                continue
            if day <= final:
                raise ValueError("published performance changed " + n + " " + day)
            log.append(["provisional valuation", n, day, before, after])

    def write(root):
        (root / "market_data").mkdir()
        (root / "ledger.json").write_text(
            json.dumps(
                {"dates": data["dates"], "holdings": ledger, "risk": risk},
                ensure_ascii=False,
                separators=(",", ":"),
            )
        )
        for t, d in raw.items():
            d.to_csv(root / "market_data" / f"{t}.csv")
        idx.to_csv(root / "index_history.csv")
        (root / "market.json").write_text(payload)
        (root / "index.html").write_text(html)
        (root / "update_status.json").write_text(json.dumps(meta, ensure_ascii=False))
        (root / "audit.json").write_text(json.dumps(log, ensure_ascii=False))
        validate(
            {t: read(root / "market_data" / f"{t}.csv") for t in raw},
            read(root / "index_history.csv"),
            target,
        )

    stage(P, write)
    print("Candidate only", cutoff, meta)


if __name__ == "__main__":
    main()
