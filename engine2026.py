from fx_calendar import fx_sessions, reason, NO_FIXING
import math
import time
import pandas as pd
import feeds
from reliability import sessions, market
from approvals import load

EVENTS = ["Dividends", "Stock Splits", "Capital Gains"]
FX = "TWD=X"
INDEX = "MFI94U"


def valid(x):
    return pd.notna(x) and math.isfinite(x) and x > 0


def fx_check(d, start, end, locks=None):
    expected = fx_sessions(start, end, locks)
    missing = expected.difference(d.index)
    if len(missing) or not d.index.is_unique or not d.Close.map(valid).all():
        raise ValueError(f"FX invalid or missing {missing.tolist()}")
    if len(expected) and d.index.max() < expected[-1]:
        raise ValueError("FX stale")


def merge(t, old, new, days, locks, payouts, official, log, actions=None):
    if not new.index.is_unique or not old.index.is_unique:
        raise ValueError("duplicate dates")
    col = "TAIEX_Total_Return" if t == INDEX else "Close"
    security = t not in (FX, INDEX, "^TWII")
    events = (
        [
            c
            for c in EVENTS
            if c in old
            or c in new
            or c != "Capital Gains"
            or any(k[1] == c for k in (actions or {}))
        ]
        if security
        else []
    )
    add = {}
    errors = []
    for d in days:
        try:
            before = old.loc[d] if d in old.index else None
            row = new.loc[d].copy() if d in new.index else pd.Series(dtype=float)
            price = row.get(col)
            lock = locks.get((t, d, col))
            if before is not None:
                if lock is not None and lock != before[col]:
                    raise ValueError("historical price change requires separate review")
                if not valid(price):
                    log.append([t, str(d.date()), "preserve verified history"])
                elif not math.isclose(price, before[col], rel_tol=1e-7, abs_tol=1e-7):
                    log.append(
                        [
                            t,
                            str(d.date()),
                            "conflict retained",
                            float(before[col]),
                            float(price),
                        ]
                    )
                    if t != FX and (t == INDEX or market(t) == "tw") and lock is None:
                        check = official(t, d)[col]
                        if not valid(check) or abs(check - before[col]) > 0.005:
                            raise ValueError("official conflict")
                    elif lock is None:
                        raise ValueError("unresolved historical conflict")
                if (
                    d not in new.index
                    and not any(k[:2] == (t, d) for k in locks)
                    and (t, d) not in payouts
                    and not any(k[0] == d for k in (actions or {}))
                ):
                    continue
            elif lock is not None:
                row[col] = lock
                log.append([t, str(d.date()), "admin price"])
            elif not valid(price) or (security and not valid(row.get("Volume"))):
                if t == FX:
                    raise ValueError(reason(d))
                if t != INDEX and market(t) != "tw":
                    raise ValueError("missing or invalid price")
                quote = official(t, d)
                for k, v in quote.items():
                    row[k] = v
                log.append([t, str(d.date()), "official"])
            for f in events:
                previous = before.get(f, 0) if before is not None else None
                val = locks.get(
                    (t, d, f),
                    row.get(f, previous if previous is not None else float("nan")),
                )
                if actions is not None and (t, d, f) not in locks:
                    reported = actions.get((d, f), 0)
                    if pd.isna(val) or d not in new.index:
                        val = reported
                    if not math.isclose(val, reported, abs_tol=1e-7):
                        raise ValueError(f + " inconsistent event")
                if f == "Dividends" and (t, d) in payouts:
                    if val != payouts[t, d]:
                        raise ValueError("official dividend mismatch")
                if pd.isna(val) or not math.isfinite(val) or val < 0:
                    raise ValueError(f + " missing or invalid")
                if previous is not None and previous != val:
                    raise ValueError("historical " + f + " conflict")
                if f == "Stock Splits" and previous is None and val not in (0, 1):
                    raise ValueError("split requires full basis review")
                row[f] = val
            if before is None:
                if not valid(row.get(col)):
                    raise ValueError("invalid close")
                for f in ["Dividends", "Stock Splits"]:
                    if f in old and not security:
                        row[f] = 0
                add[d] = row
        except Exception as e:
            errors.append(f"{d.date()} {e}")
    if errors:
        raise ValueError(" | ".join(errors))
    if not add:
        return old.copy()
    result = pd.concat([old, pd.DataFrame.from_dict(add, orient="index")]).sort_index()
    if "Capital Gains" in result and "Capital Gains" not in old:
        result.loc[old.index, "Capital Gains"] = 0.0
    result.index.name = "Date"
    return result


def collect(
    raw,
    idx,
    target,
    log,
    overlap=14,
    fetch=feeds.yahoo,
    official=feeds.official,
    payout=feeds.distributions,
    sleep=time.sleep,
    locks=None,
    action_source=feeds.actions,
):
    if overlap < 1:
        raise ValueError("overlap")
    locks = load() if locks is None else locks
    result = {}
    bad = []
    for t, old in sorted({**raw, INDEX: idx}.items()):
        end = pd.Timestamp(
            target.get("fx", max(target.values()))
            if t == FX
            else target["tw" if t == INDEX else market(t)]
        )
        start = max(
            pd.Timestamp("2025-12-31"), old.index.max() - pd.Timedelta(days=overlap - 1)
        )
        if end < old.index.max():
            bad.append("date regression " + t)
            continue
        days = (
            fx_sessions(start, end, locks)
            if t == FX
            else sessions("tw" if t == INDEX else market(t), end)
        )
        days = days[days >= start]
        for attempt in range(3):
            try:
                if t == INDEX:
                    rows = []
                    for d in days:
                        if (t, d, "TAIEX_Total_Return") in locks or d in old.index:
                            rows.append(
                                pd.Series(
                                    {
                                        "TAIEX_Total_Return": locks.get(
                                            (t, d, "TAIEX_Total_Return"),
                                            old.TAIEX_Total_Return.get(d),
                                        )
                                    }
                                )
                            )
                        else:
                            rows.append(official(t, d))
                    new = pd.DataFrame(rows, index=days)
                else:
                    try:
                        new = fetch(t, start, end)
                    except Exception as exc:
                        log.append([t, "download", str(exc)])
                        new = pd.DataFrame()
                    if new.empty and attempt < 2:
                        raise ValueError("empty feed")
                if t == FX:
                    for day in pd.bdate_range(start, end).difference(days):
                        if day in old.index or (
                            day in new.index and valid(new.at[day, "Close"])
                        ):
                            raise ValueError(
                                f"{day.date()} quoted FX day conflicts with calendar"
                            )
                        log.append(
                            [
                                t,
                                str(day.date()),
                                "daily close missing",
                                "calendar" if day in NO_FIXING else "signed exception",
                            ]
                        )
                payouts = (
                    payout(start, end)
                    if t.startswith("00") and t.endswith(".TW")
                    else {}
                )
                actions = None
                if t not in (INDEX, FX, "^TWII"):
                    try:
                        actions = action_source(t, start, end)
                    except Exception as exc:
                        if not all(
                            (t, d, f) in locks
                            for d in days
                            if d not in old.index
                            for f in EVENTS
                        ):
                            raise ValueError("event feed unavailable") from exc
                    if actions and any(k[0] not in days for k in actions):
                        raise ValueError("event outside market calendar")
                data = merge(t, old, new, days, locks, payouts, official, log, actions)
                if t == FX:
                    fx_check(data, start, end, locks)
                field = "TAIEX_Total_Return" if t == INDEX else "Close"
                if not data[field].map(valid).all():
                    raise ValueError("invalid history")
                result[t] = data
                break
            except Exception as exc:
                log.append([t, attempt + 1, str(exc)])
                if attempt == 2:
                    bad.append(t + " " + str(exc))
                else:
                    feeds.month.cache_clear()
                    sleep(2**attempt)
    if bad:
        raise ValueError("\n".join(bad))
    idx = result.pop(INDEX)
    return result, idx


def fx_warnings(data):
    """Report anomalous source values without changing the pricing input."""
    if "Low" not in data:
        return
    for day, row in data.loc[data.Close < data.Low].iterrows():
        if valid(row.Close) and valid(row.Low):
            yield [FX, str(day.date()), "FX_CLOSE_BELOW_LOW", float(row.Close), float(row.Low)]
