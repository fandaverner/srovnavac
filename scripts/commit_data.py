"""Commit a push změněných dat (multiplatformní náhrada shellového skriptu,
aby workflow běželo i na runneru s Windows)."""

from __future__ import annotations

import subprocess
import sys
import time
from datetime import datetime, timezone


def git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], check=check, text=True)


def main() -> int:
    paths = sys.argv[2:] or ["data"]
    message = f"{sys.argv[1] if len(sys.argv) > 1 else 'Ceny'} {datetime.now(timezone.utc):%Y-%m-%d}"
    git("config", "user.name", "hlidac-cen[bot]")
    git("config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
    git("add", *paths)
    if git("diff", "--cached", "--quiet", check=False).returncode == 0:
        print("Žádná změna dat.")
        return 0
    git("commit", "-m", message)
    for attempt in range(3):
        if git("pull", "--rebase", check=False).returncode == 0 and git("push", check=False).returncode == 0:
            return 0
        time.sleep(5 * (attempt + 1))
    print("Push se nepodařil.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
