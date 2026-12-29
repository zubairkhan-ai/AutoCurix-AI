"""Run the previous gates, phase 10 live checks and comparison in order."""
import argparse
from datetime import datetime
import os
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    commands = [["checks/verify_phase8d.py"]]
    demo = ["PhoenixAI_10_Demo.py"]
    if args.live:
        env.update(PHOENIX_LIVE_TEST="1", PHOENIX_MODEL="qwen2.5:3b")
        commands[0].append("--live")
        commands.append(["-m", "pytest", "checks/adaptive_live.py", "-q", "--tb=short"])
        commands.append(["-m", "pytest", "checks/experience_live.py", "-q", "--tb=short"])
        commands.append(["-m", "pytest", "checks/goals_live.py", "-q", "--tb=short"])
        demo.extend(["--html", datetime.now().strftime("phase10_%Y%m%d_%H%M%S_%f.html")])
    else:
        env.pop("PHOENIX_LIVE_TEST", None)
    for command in [*commands, ["PhoenixAI_8EF_Demo.py"], ["PhoenixAI_9_Demo.py"], demo]:
        print("\nRunning", *command, flush=True)
        proc = subprocess.run([sys.executable, *command], cwd=root, env=env)
        if proc.returncode:
            return proc.returncode
    if args.live:
        print("Report saved to", root / demo[-1])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
