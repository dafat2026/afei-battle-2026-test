"""Incremental sources. All dates are exchange-local, inclusive."""

import pandas as pd
import requests
from functools import lru_cache
from reliability import market


def yahoo(t, start, end):
    import yfinance as yf

    d = yf.Ticker(t).history(
        start=start.date().isoformat(),
        end=(end + pd.Timedelta(days=1)).date().isoformat(),
        auto_adjust=False,
        actions=True,
        keepna=True,
        timeout=25,
    )
    d.index = d.index.tz_localize(None)
    return d


def get(url, **params):
    r = requests.get(url, params=dict(params, response="json"), timeout=20)
    r.raise_for_status()
    return r.json()


def roc(s):
    y, m, d = map(
        int, s.replace("年", "/").replace("月", "/").replace("日", "").split("/")
    )
    return pd.Timestamp(y + 1911, m, d)


def parse(t, j):
    if str(j.get("stat", "ok")).lower() != "ok":
        raise ValueError("official API status")
    if t.endswith(".TWO") and j.get("code", t.split(".")[0]) != t.split(".")[0]:
        raise ValueError("TPEx code")
    if t.endswith(".TWO"):
        j = j["tables"][0]
        if not j["subtitle"].startswith(t.split(".")[0] + " "):
            raise ValueError("TPEx symbol")
    elif t not in ("MFI94U", "^TWII") and t.split(".")[0] not in j["title"].split():
        raise ValueError("TWSE symbol")
    fields = j.get("fields")
    if fields:
        expected = {"MFI94U": (1, "報酬指數"), "^TWII": (4, "收盤指數")}.get(
            t, (6, "收盤")
        )
        if expected[1] not in fields[expected[0]] or (
            expected[0] == 6
            and fields[1] != ("成交張數" if t.endswith(".TWO") else "成交股數")
        ):
            raise ValueError("official schema")
    values = {}
    for row in j["data"]:
        day = roc(row[0])
        if day in values:
            raise ValueError("duplicate official row")
        field = "TAIEX_Total_Return" if t == "MFI94U" else "Close"
        pos = 1 if t == "MFI94U" else 4 if t == "^TWII" else 6
        values[day] = {field: float(row[pos].replace(",", ""))}
        if pos != 1:
            for col, k in zip(["Open", "High", "Low"], range(pos - 3, pos)):
                values[day][col] = float(row[k].replace(",", ""))
            if pos == 6:
                values[day]["Volume"] = float(row[1].replace(",", "")) * (
                    1000 if t.endswith(".TWO") else 1
                )
    if not values:
        raise ValueError("empty official response")
    return pd.DataFrame.from_dict(values, orient="index")


@lru_cache(None)
def month(t, m):
    code = t.split(".")[0]
    if t.endswith(".TWO"):
        j = get(
            "https://www.tpex.org.tw/www/zh-tw/afterTrading/tradingStock",
            code=code,
            date=m.strftime("%Y/%m/01"),
        )
    else:
        path = {
            "MFI94U": "indicesReport/MFI94U",
            "^TWII": "indicesReport/MI_5MINS_HIST",
        }.get(t, "exchangeReport/STOCK_DAY")
        j = get(
            "https://www.twse.com.tw/" + path,
            date=m.strftime("%Y%m01"),
            **({"stockNo": code} if "." in t else {}),
        )
    result = parse(t, j)
    if not (result.index.to_period("M") == m).all():
        raise ValueError("wrong response month")
    return result


def official(t, d):
    if t != "MFI94U" and market(t) != "tw":
        raise ValueError("no official price")
    return month(t, d.to_period("M")).loc[d]


@lru_cache(None)
def distributions(start, end):
    j = get(
        "https://www.twse.com.tw/rwd/zh/ETF/etfDiv",
        startDate=start.strftime("%Y%m%d"),
        endDate=end.strftime("%Y%m%d"),
    )
    if (
        j.get("status") != "ok"
        or not j["data"]
        or j["fields"][2] != "除息交易日"
        or "收益分配金額" not in j["fields"][5]
    ):
        raise ValueError("ETF distribution feed unavailable")
    return {
        (r[0] + ".TW", roc(r[2])): float(r[5].replace(",", ""))
        for r in j["data"]
        if start <= roc(r[2]) <= end and r[5] is not None
    }


def actions(t, start, end):
    """Independent event extraction even if yfinance drops the price row."""
    zone = "Asia/Taipei" if market(t) == "tw" else "America/New_York"

    def epoch(d):
        return int(d.tz_localize(zone).timestamp())

    r = requests.get(
        "https://query1.finance.yahoo.com/v8/finance/chart/" + t,
        params=dict(
            period1=epoch(start),
            period2=epoch(end + pd.Timedelta(days=1)),
            interval="1d",
            events="div,splits,capitalGains",
        ),
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=20,
    )
    r.raise_for_status()
    item = r.json()["chart"]["result"][0]
    if item["meta"]["symbol"] != t or not item.get("timestamp"):
        raise ValueError("bad action feed")
    result = {}
    for kind, field in [
        ("dividends", "Dividends"),
        ("splits", "Stock Splits"),
        ("capitalGains", "Capital Gains"),
    ]:
        for e in item.get("events", {}).get(kind, {}).values():
            date = (
                pd.Timestamp(e["date"], unit="s", tz="UTC")
                .tz_convert(zone)
                .tz_localize(None)
                .normalize()
            )
            if (date, field) in result:
                raise ValueError("duplicate event")
            result[date, field] = (
                e["numerator"] / e["denominator"] if kind == "splits" else e["amount"]
            )
    return result
