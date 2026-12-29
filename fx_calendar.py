"""2026 Yahoo TWD=X London date labels. No synthetic holiday observations."""

import pandas as pd
from functools import lru_cache
from reliability import sessions

# Existing base snapshot + historical Yahoo have no Jan 1 daily fixing.
NO_FIXING = {pd.Timestamp("2026-01-01")}


# Both stock venues are closed on these days. Neither alone is an FX calendar.
@lru_cache(None)
def joint_closures():
    all_days = pd.bdate_range("2025-12-31", "2026-12-31")
    return all_days.difference(
        sessions("tw", "2026-12-31").union(sessions("us", "2026-12-31"))
    )


def fx_sessions(start, end, locks=None):
    days = pd.bdate_range(start, end)
    closed = NO_FIXING.copy()
    for (ticker, day, field), value in (locks or {}).items():
        if field == "NoFixing":
            if ticker != "TWD=X" or day not in joint_closures() or value != 1:
                raise ValueError("FX calendar exception not allowed")
            closed.add(day)
    return days.difference(pd.DatetimeIndex(list(closed)))


def reason(d):
    return (
        "joint stock holiday: daily FX close missing"
        if d in joint_closures()
        else "missing FX close"
    )


def completed_fx_day(now, cutoff, locks):
    """Exclude the open Yahoo TWD=X daily bar (Europe/London)."""
    local_day = pd.Timestamp(now).tz_convert("Europe/London").date()
    last = min(pd.Timestamp(cutoff), pd.Timestamp(local_day) - pd.Timedelta(days=1))
    days = fx_sessions("2025-12-31", last, locks)
    if days.empty:
        raise ValueError("no complete FX day")
    return days[-1].date().isoformat()
