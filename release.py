"""Stage outside the checkout's tracked data. Git stores immutable versions."""

import os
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


if __name__ == "__main__":
    import sys
    import shutil

    if (
        os.environ.get("GITHUB_REF") != "refs/heads/main"
        or os.environ.get("GITHUB_ACTIONS") != "true"
    ):
        raise SystemExit("main runner only")
    if len(sys.argv) > 1:
        rollback(sys.argv[1])
    else:
        if git("rev-parse", "HEAD") != os.environ["GITHUB_SHA"]:
            raise ValueError("wrong base")
        for name in FILES:
            p = Path("candidate") / name
            if p.is_dir():
                shutil.copytree(p, name, dirs_exist_ok=True)
            else:
                shutil.copyfile(p, name)
        git("add", "--", *FILES)
        git("commit", "-m", "Publish validated 2026 market snapshot")
        git("push", "origin", "HEAD:main")
        with open(os.environ["GITHUB_OUTPUT"], "a") as out:
            print("sha=" + git("rev-parse", "HEAD"), file=out)
