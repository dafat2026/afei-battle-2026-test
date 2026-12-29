"""One administrator signs a chained, append-only public journal. Never commit the key."""

import hashlib
import json
import subprocess
import base64
import tempfile
import os
import sys
import math
from pathlib import Path
from datetime import datetime, timezone
import pandas as pd

LOG = Path("approvals.jsonl")
FIELDS = {"Close", "Dividends", "Stock Splits", "Capital Gains", "TAIEX_Total_Return"}


def encode(v):
    return json.dumps(
        v, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def signature(data, key, sig=None):
    with tempfile.TemporaryDirectory() as temp:
        p = Path(temp) / "entry"
        p.write_bytes(encode(data))
        args = ["openssl", "pkeyutl", "-rawin", "-in", str(p), "-inkey", str(key)]
        if sig is None:
            return base64.b64encode(subprocess.check_output(args + ["-sign"])).decode()
        s = p.with_suffix(".sig")
        s.write_bytes(base64.b64decode(sig, validate=True))
        subprocess.run(
            args + ["-verify", "-pubin", "-sigfile", str(s)],
            check=True,
            capture_output=True,
        )


def replay(entries, key, pending=None, offset=0):
    active = {}
    prev = ""
    for i, item in enumerate(entries):
        record = item["record"]
        if record["previous"] != prev or not key:
            raise ValueError("journal chain or admin key missing")
        signature(record, key, item["signature"])
        t, d, f = record["ticker"], record["date"], record["field"]
        if (
            not record["reason"].strip()
            or not record["source"].strip()
            or pd.Timestamp(d).date().isoformat() != d
            or not "2025-12-31" <= d <= "2026-12-31"
        ):
            raise ValueError("date or evidence")
        if f == "NoFixing" and t == "TWD=X":
            from fx_calendar import joint_closures

            if pd.Timestamp(d) not in joint_closures():
                raise ValueError("not joint holiday")
        elif (
            f not in FIELDS
            or (t == "MFI94U") != (f == "TAIEX_Total_Return")
            or (t in ("TWD=X", "^TWII") and f != "Close")
        ):
            raise ValueError("field")
        k = t, pd.Timestamp(d), f
        if record["op"] in ("lock", "correct"):
            v = float(record["value"])
            if f == "NoFixing" and v != 1:
                raise ValueError("invalid exception")
            if record["op"] == "correct":
                if (
                    f
                    not in ("Close", "Dividends", "Capital Gains", "TAIEX_Total_Return")
                    or not math.isfinite(float(record["old"]))
                    or not pd.Timestamp(record["time"]).tzinfo
                ):
                    raise ValueError("invalid correction")
                if pending is not None and i >= offset:
                    pending[k] = record
            if (
                k in active
                or not math.isfinite(v)
                or v < 0
                or (f in ("Close", "TAIEX_Total_Return") and v == 0)
            ):
                raise ValueError("locked or invalid")
            active[k] = v
        elif record["op"] == "revoke":
            del active[k]
            if pending is not None:
                pending.pop(k, None)
        else:
            raise ValueError("invalid operation")
        prev = hashlib.sha256(encode(item)).hexdigest()
    for t, d, f in active:
        if f == "NoFixing" and (t, d, "Close") in active:
            raise ValueError("cannot approve both quote and no fixing")
    return active, prev


def load(pending=None, offset=0):
    if not LOG.exists():
        return {}
    with tempfile.TemporaryDirectory() as tmp:
        key = Path(tmp) / "admin.pem"
        key.write_text(os.environ["AFEI_PUBLIC_KEY"])
        return replay(
            [json.loads(x) for x in LOG.read_text().splitlines()], key, pending, offset
        )[0]


if __name__ == "__main__":
    _, private, op, t, d, f, v, source, reason = sys.argv
    if t != "MFI94U" and not Path("market_data", t + ".csv").is_file():
        raise ValueError(t)
    with tempfile.TemporaryDirectory() as tmp:
        key = Path(tmp) / "pub"
        key.write_text(os.environ["AFEI_PUBLIC_KEY"])
        entries = (
            [json.loads(x) for x in LOG.read_text().splitlines()]
            if LOG.exists()
            else []
        )
        _, prev = replay(entries, key)
        record = dict(
            op=op,
            ticker=t,
            date=d,
            field=f,
            value=float(v),
            source=source,
            reason=reason,
            previous=prev,
            time=datetime.now(timezone.utc).isoformat(),
        )
        item = dict(record=record, signature=signature(record, private))
        replay(entries + [item], key)
        with LOG.open("a") as out:
            out.write(encode(item).decode() + "\n")


def checkpoint(previous):
    """Refuse deletion/truncation of the journal used by a published snapshot."""
    entries = LOG.read_bytes().splitlines() if LOG.exists() else []
    length = previous.get("journal_size", 0)
    digest = lambda lines: hashlib.sha256(b"\n".join(lines)).hexdigest()
    if len(entries) < length or (
        length and digest(entries[:length]) != previous["journal_digest"]
    ):
        raise ValueError("published approval history changed")
    return dict(journal_size=len(entries), journal_digest=digest(entries))


def corrected(raw, idx, pending, log):
    """Copy only after every expected old value matches the approved record."""
    tables = {**raw, "MFI94U": idx}
    for (t, d, f), entry in pending.items():
        if t not in tables or d not in tables[t].index or f not in tables[t]:
            raise ValueError("unknown history cell")
        if float(tables[t].at[d, f]) != float(entry["old"]):
            raise ValueError(f"{t} {d.date()} {f}: stale old value")
    result = dict(tables)
    for t in {k[0] for k in pending}:
        result[t] = tables[t].copy()
    for (t, d, f), entry in pending.items():
        result[t].at[d, f] = float(entry["value"])
        log.append(["approved correction", entry])
    idx = result.pop("MFI94U")
    return result, idx
