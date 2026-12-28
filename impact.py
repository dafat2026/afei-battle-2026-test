"""Counterfactual only. No file writes."""

from update import P, read, ticker
from finance import calculate
import json
import pandas as pd


def trial():
    m = json.loads((P / "market.json").read_text())
    raw = {p.stem: read(p) for p in (P / "market_data").glob("*.csv")}
    d = pd.Timestamp("2026-12-21")
    price = raw["00713.TW"].at[d, "Close"]
    assert round(price, 2) == 58.4 and raw["00713.TW"].at[d, "Dividends"] == 0

    def run():
        return calculate(
            raw,
            read(P / "index_history.csv"),
            pd.DatetimeIndex(m["dates"]),
            m["players"],
            {n: {n: 1} for n in m["bench"]},
            ticker,
        )

    a, b, c = run()
    assert a == m["series"]
    raw["00713.TW"].at[d, "Dividends"] = 1.25
    x, y, z = run()
    n = "雞歪仁"
    i = m["dates"].index(str(d.date()))
    assert all(a[k] == x[k] for k in a if k != n) and a[n][:i] == x[n][:i]
    rank = lambda v: 1 + sum(v[k][i] > v[n][i] for k in m["players"])
    return dict(
        event=y[n]["00713"]["events"][-1],
        shares=[q[n]["00713"]["shares"][i] for q in [b, y]],
        equity=[q[n]["equity_twd"][i] for q in [c, z]],
        returns=[q[n][i] for q in [a, x]],
        mdd=[q[n]["mdd"][i] for q in [c, z]],
        rank=[rank(q) for q in [a, x]],
    )


if __name__ == "__main__":
    print(trial())
