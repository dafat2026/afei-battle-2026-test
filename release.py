"""Stage outside the checkout's tracked data. Git stores immutable versions."""

import os
import json
import tempfile
import subprocess
from pathlib import Path

FILES = [
    "market_data",
    "ledger.json",
    "market.json",
    "index.html",
    "index_history.csv",
    "update_status.json",
    "audit.json",
]


def stage(root, write):
    dest = root / "candidate"
    if dest.exists():
        raise FileExistsError(dest)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        p = Path(tmp) / "data"
        p.mkdir()
        write(p)
        if not all((p / f).exists() for f in FILES):
            raise ValueError("incomplete candidate")
        os.rename(p, dest)


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def rollback(expected):
    if git("rev-parse", "HEAD") != expected:
        raise ValueError("release changed")
    git("revert", "--no-edit", expected)
    git("push", "origin", "HEAD:main")


PENDING = Path(".release-pending.json")


def guard():
    if PENDING.exists():
        raise RuntimeError(
            "Pending deployment: reconcile Pages and Git before another release. "
            + PENDING.read_text()
        )


def finish(expected, outcome):
    state = json.loads(PENDING.read_text())
    if (
        git("rev-parse", "HEAD") != expected
        or git("rev-parse", "HEAD^") != state["previous"]
    ):
        raise ValueError("release changed")
    if outcome == "restored":
        rollback(expected)
    elif outcome == "published":
        git("rm", "--", str(PENDING))
        git("commit", "-m", "Confirm successful Pages deployment " + expected)
        git("push", "origin", "HEAD:main")
    else:
        raise ValueError("unconfirmed deployment")


if __name__ == "__main__":
    import sys
    import shutil

    if (
        os.environ.get("GITHUB_REF") != "refs/heads/main"
        or os.environ.get("GITHUB_ACTIONS") != "true"
    ):
        raise SystemExit("main runner only")
    if sys.argv[1:] == ["check"]:
        guard()
    elif len(sys.argv) > 1:
        finish(sys.argv[2], sys.argv[1])
    else:
        if git("rev-parse", "HEAD") != os.environ["GITHUB_SHA"]:
            raise ValueError("wrong base")
        guard()
        PENDING.write_text(
            json.dumps(
                dict(previous=os.environ["GITHUB_SHA"], run=os.environ["GITHUB_RUN_ID"])
            )
        )
        for name in FILES:
            p = Path("candidate") / name
            if p.is_dir():
                shutil.copytree(p, name, dirs_exist_ok=True)
            else:
                shutil.copyfile(p, name)
        git("add", "--", *FILES, str(PENDING))
        git("commit", "-m", "Publish validated 2026 market snapshot")
        git("push", "origin", "HEAD:main")
        with open(os.environ["GITHUB_OUTPUT"], "a") as out:
            print("sha=" + git("rev-parse", "HEAD"), file=out)
