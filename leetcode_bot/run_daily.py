"""Daily auto-runner for the LeetCode bot.

Launched by Windows Task Scheduler whenever the machine gets a network
connection. It is deliberately defensive and — importantly — keyed off
LeetCode's *daily challenge slug*, not the local calendar date.

Why the slug and not the date?  LeetCode's daily challenge rolls over at
00:00 UTC (05:30 IST). A "once per local day" guard would fire just after
local midnight, solve the *previous* day's challenge, mark the day done, and
then never touch the real new challenge that appears at 05:30. Tracking the
slug instead means: every time LeetCode shows a challenge we haven't solved
yet, we solve it — exactly once, whatever the timezone.

Everything is logged to ../solved/auto_run.log so you can see what happened
even though it runs invisibly in the background.
"""

import subprocess
import sys
from datetime import datetime
from pathlib import Path

import config
from client import LeetCodeClient

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
# Stores the titleSlug of the last daily challenge we successfully ran for.
MARKER = PROJECT / "solved" / ".last_daily_slug"
LOG = PROJECT / "solved" / "auto_run.log"

# How many problems to solve per run, and the pause between them (seconds).
# One of these is always today's daily challenge (for the streak/badge).
COUNT = 2
GAP = 90


def log(msg: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")
    print(line)


def current_daily() -> tuple[str, str]:
    """Return (slug, "Title (Difficulty)") for LeetCode's current daily.

    Also doubles as our connectivity check — if the network is down this raises
    and the caller simply waits for the next connection.
    """
    client = LeetCodeClient(config.LEETCODE_SESSION, config.LEETCODE_CSRF)
    d = client.get_daily_challenge()
    return d["titleSlug"], f"{d['title']} ({d['difficulty']})"


def last_solved_slug() -> str:
    if MARKER.exists():
        return MARKER.read_text(encoding="utf-8").strip()
    return ""


def mark_solved(slug: str) -> None:
    MARKER.parent.mkdir(parents=True, exist_ok=True)
    MARKER.write_text(slug, encoding="utf-8")


def main() -> int:
    try:
        slug, label = current_daily()
    except Exception as exc:
        log(f"Couldn't reach LeetCode ({exc}) — will retry on next connection.")
        return 0

    if slug == last_solved_slug():
        log(f"Today's daily '{label}' already done — skipping.")
        return 0

    log(f"New daily '{label}' detected. Starting batch: "
        f"{COUNT} problem(s) (1 daily challenge for streak + random).")
    cmd = [
        sys.executable, str(HERE / "bot.py"), "batch",
        "--count", str(COUNT), "--gap", str(GAP), "--include-daily",
    ]
    try:
        proc = subprocess.run(
            cmd, cwd=str(HERE), capture_output=True, text=True, timeout=1800
        )
        if proc.stdout:
            log("Output:\n" + proc.stdout.strip())
        if proc.stderr:
            log("Errors:\n" + proc.stderr.strip())
        if proc.returncode == 0:
            # Record this daily's slug so we don't run again until it rolls over.
            mark_solved(slug)
            log("Daily batch finished OK.")
        else:
            log(f"Batch exited with code {proc.returncode} — not marking done, "
                f"will retry on next connection.")
        return proc.returncode
    except subprocess.TimeoutExpired:
        log("Batch timed out after 30 min — not marking done.")
        return 1
    except Exception as exc:
        log(f"Unexpected error: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
