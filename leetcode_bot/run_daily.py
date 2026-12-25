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

import ctypes
import os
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
# Popped up in Notepad when the LeetCode cookie has expired, so a missed daily
# is visible the same day instead of silently sitting in the log.
ALERT = PROJECT / "SESSION_EXPIRED.txt"
ALERT_MARKER = PROJECT / "solved" / ".last_expiry_alert"
RUNNING_MARKER = PROJECT / "solved" / ".daily_run_in_progress"
RUNNING_STALE_SECONDS = 20 * 60

# How many problems to solve per run, and the pause between them (seconds).
# The daily challenge is attempted first; its marker is written only after an
# Accepted result. Extra practice problems scale with power state.
#
# Plugged in  -> 1 daily + 6 random (7 total)
# On battery  -> 1 daily + 2 random (3 total)
#
# Keep the run shorter on battery while still doing a little practice.
COUNT_AC = 7
COUNT_BATTERY = 3
GAP = 45


def on_battery() -> bool:
    """True if the laptop is running on battery right now.

    Uses GetSystemPowerStatus so there's no extra dependency. ACLineStatus is
    0 when unplugged, 1 when on mains, 255 when the platform can't say. Both
    255 and an outright API failure mean "no battery to protect" (desktop, VM,
    or a driver that won't answer), so those count as plugged in.
    """
    class _PowerStatus(ctypes.Structure):
        _fields_ = [
            ("ACLineStatus", ctypes.c_byte),
            ("BatteryFlag", ctypes.c_byte),
            ("BatteryLifePercent", ctypes.c_byte),
            ("SystemStatusFlag", ctypes.c_byte),
            ("BatteryLifeTime", ctypes.c_ulong),
            ("BatteryFullLifeTime", ctypes.c_ulong),
        ]

    status = _PowerStatus()
    try:
        ok = ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status))
    except Exception:
        return False
    if not ok:
        return False
    return status.ACLineStatus == 0


def log(msg: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")
    print(line)


def current_daily() -> tuple[str, str, bool]:
    """Return (slug, "Title (Difficulty)", signed_in) for LeetCode's daily.

    Also doubles as our connectivity check — if the network is down this raises
    and the caller simply waits for the next connection. `signed_in` reports
    whether the LEETCODE_SESSION cookie is still valid (it expires every couple
    of weeks); without it, problems still fetch but run/submit return 403.
    """
    client = LeetCodeClient(config.LEETCODE_SESSION, config.LEETCODE_CSRF)
    d = client.get_daily_challenge()
    signed_in = client.is_signed_in()
    return d["titleSlug"], f"{d['title']} ({d['difficulty']})", signed_in


def last_solved_slug() -> str:
    if MARKER.exists():
        return MARKER.read_text(encoding="utf-8").strip()
    return ""


def mark_solved(slug: str) -> None:
    MARKER.parent.mkdir(parents=True, exist_ok=True)
    MARKER.write_text(slug, encoding="utf-8")


def acquire_run_lock() -> bool:
    """Prevent network/logon triggers from starting duplicate batches."""
    RUNNING_MARKER.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            fd = os.open(str(RUNNING_MARKER), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, "w", encoding="utf-8") as lock:
                lock.write(f"pid={os.getpid()} started={datetime.now().isoformat()}\n")
            return True
        except FileExistsError:
            try:
                age = datetime.now().timestamp() - RUNNING_MARKER.stat().st_mtime
                if age < RUNNING_STALE_SECONDS:
                    return False
                RUNNING_MARKER.unlink(missing_ok=True)
                log("Removed a stale daily-run lock.")
            except FileNotFoundError:
                continue
    return False


def release_run_lock() -> None:
    try:
        RUNNING_MARKER.unlink(missing_ok=True)
    except OSError as exc:
        log(f"Couldn't remove daily-run lock ({exc}).")


def warn_session_expired() -> None:
    """Write the expiry note and pop it open in Notepad — at most once a day.

    The task fires on every network reconnect and every logon, so without the
    once-a-day guard an expired cookie would stack up a new Notepad window
    every time the wifi blinked.
    """
    now = datetime.now()
    today = f"{now:%Y-%m-%d}"
    try:
        if ALERT_MARKER.exists() and \
                ALERT_MARKER.read_text(encoding="utf-8").strip() == today:
            return  # already told you today
    except Exception:
        pass

    try:
        ALERT.write_text(alert_text(f"EXPIRED on {now:%Y-%m-%d %H:%M} "
                                    "- aaj ka daily SOLVE NAHI hua."),
                         encoding="utf-8")
        ALERT_MARKER.parent.mkdir(parents=True, exist_ok=True)
        ALERT_MARKER.write_text(today, encoding="utf-8")
        # Popen, not run() — don't block this script until Notepad is closed.
        subprocess.Popen(["notepad.exe", str(ALERT)])
        log(f"Opened {ALERT.name} in Notepad to flag the expired cookie.")
    except Exception as exc:
        log(f"Couldn't show the expiry note ({exc}) — see {ALERT} manually.")


def clear_expiry_alert() -> None:
    """Put the note back to OK once the cookie works again.

    Also drops the once-a-day guard, so if the cookie dies a second time in the
    same day you still get told about it.
    """
    try:
        ALERT.write_text(alert_text(
            "OK - cookie valid hai. Yeh note tab khulta hai jab expire ho jaye."
        ), encoding="utf-8")
        ALERT_MARKER.unlink(missing_ok=True)
    except Exception:
        pass  # cosmetic only — never let this stop the actual run


def alert_text(status: str) -> str:
    """The body of SESSION_EXPIRED.txt. `status` is the first line."""
    return f"""STATUS: {status}

========================================================
   LEETCODE BOT  --  SESSION KEY EXPIRED
========================================================

Kya hua:
  LeetCode ka login cookie expire ho gaya hai (~2 hafte me
  hota hai). Problems fetch to ho jaate hain, lekin run aur
  submit 403 dete hain -- to bot ne kuch solve nahi kiya.

  Aaj ka daily "done" mark NAHI kiya gaya hai. Cookie theek
  karte ho, bot next network connect / logon pe khud hi
  dobara chala lega. Streak bach jayegi -- bas aaj hi kar lo.

Fix (2 minute):
  1. Browser me leetcode.com kholo, test account se logged in raho.
  2. F12 -> Application -> Storage -> Cookies -> https://leetcode.com
  3. Do values copy karo:
       LEETCODE_SESSION   (lamba token hai)
       csrftoken
  4. Ye file kholo:
       {PROJECT / ".env"}
  5. In do lines ki values replace karo:
       LEETCODE_SESSION=<step 3 ka LEETCODE_SESSION>
       LEETCODE_CSRF=<step 3 ka csrftoken>
  6. Save karo. Bas. Kuch restart nahi karna.

Turant chalana ho to:
  Task Scheduler -> LeetCodeDailyBot -> Run
  ya phir:
  "{PROJECT / 'leetcode_bot' / 'run_daily.py'}"

Log:
  {LOG}
"""


def main() -> int:
    try:
        slug, label, signed_in = current_daily()
    except Exception as exc:
        log(f"Couldn't reach LeetCode ({exc}) — will retry on next connection.")
        return 0

    if slug == last_solved_slug():
        log(f"Today's daily '{label}' already done — skipping.")
        return 0

    # Session cookie expires every ~2 weeks. If it's dead, run/submit would 403
    # on every problem, so don't even start — and DON'T mark done, so it retries
    # automatically once you refresh LEETCODE_SESSION in .env.
    if not signed_in:
        log("LeetCode session cookie has EXPIRED (not signed in). "
            "Refresh LEETCODE_SESSION + LEETCODE_CSRF in .env from your browser. "
            "Skipping — will retry automatically once the cookie is valid.")
        warn_session_expired()
        return 0

    # Cookie is valid again, so any leftover expiry note is stale — reset it.
    clear_expiry_alert()

    if not acquire_run_lock():
        log("A daily batch is already running — skipping this trigger.")
        return 0

    battery = on_battery()
    count = COUNT_BATTERY if battery else COUNT_AC
    # Cap the run with a generous slice per problem plus the gaps; the batch
    # process is stopped if it exceeds that budget.
    budget = 180 + (count - 1) * (GAP + 60)
    log(f"New daily '{label}' detected. "
        f"Power: {'BATTERY' if battery else 'plugged in'}. "
        f"Starting batch: {count} problem(s) "
        f"({'daily challenge only' if count == 1 else '1 daily + random'}), "
        f"gap {GAP}s, cap {budget // 60}m.")
    cmd = [
        sys.executable, str(HERE / "bot.py"), "batch",
        "--count", str(count), "--gap", str(GAP), "--include-daily",
    ]
    try:
        proc = subprocess.run(
            cmd, cwd=str(HERE), capture_output=True, text=True, timeout=budget
        )
        if proc.stdout:
            log("Output:\n" + proc.stdout.strip())
        if proc.stderr:
            log("Errors:\n" + proc.stderr.strip())
        if proc.returncode == 0:
            mark_solved(slug)
            log("Daily challenge accepted; batch finished OK.")
        else:
            log(f"Batch exited with code {proc.returncode}; "
                "daily remains unmarked and will be retried.")
        return proc.returncode
    except subprocess.TimeoutExpired:
        log(f"Batch timed out after {budget // 60} min; "
            "daily remains unmarked and will be retried.")
        return 1
    except Exception as exc:
        log(f"Unexpected error: {exc}; daily remains unmarked and will be retried.")
        return 1
    finally:
        release_run_lock()


if __name__ == "__main__":
    sys.exit(main())
