"""Weekly timer for the Mac (launchd). Not needed on other systems.

    python scripts/mac_timer.py install     # Saturdays 08:00: plan the week, drafts to Typefully
    python scripts/mac_timer.py remove

It only plans and creates plain drafts. It never approves and never schedules: that stays
with you (make social-approve, make social-schedule). The Mac must be on at that time; if it
was asleep, macOS runs the job when it wakes.
"""
import plistlib
import subprocess
import sys
from pathlib import Path

LABEL = "com.santosh.content-week"
ROOT = Path(__file__).resolve().parent.parent
PLIST = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def plist(python: str, weekday: int = 6, hour: int = 8) -> dict:
    """weekday: 0 = Sunday ... 6 = Saturday (launchd numbering)."""
    return {
        "Label": LABEL,
        "ProgramArguments": [python, "-m", "pipeline.week", "--drafts"],
        "WorkingDirectory": str(ROOT),
        "StartCalendarInterval": {"Weekday": weekday, "Hour": hour, "Minute": 0},
        "StandardOutPath": str(ROOT / "state" / "week-timer.log"),
        "StandardErrorPath": str(ROOT / "state" / "week-timer.log"),
    }


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if sys.platform != "darwin":
        sys.exit("This is for macOS only.")
    if cmd == "install":
        (ROOT / "state").mkdir(exist_ok=True)
        PLIST.parent.mkdir(parents=True, exist_ok=True)
        PLIST.write_bytes(plistlib.dumps(plist(sys.executable)))
        subprocess.run(["launchctl", "unload", str(PLIST)], capture_output=True)
        subprocess.run(["launchctl", "load", str(PLIST)], check=True)
        print(f"Installed. Runs Saturdays 08:00 with {sys.executable}. Log: state/week-timer.log")
    elif cmd == "remove":
        subprocess.run(["launchctl", "unload", str(PLIST)], capture_output=True)
        PLIST.unlink(missing_ok=True)
        print("Removed.")
    else:
        sys.exit(__doc__)
