"""Run all earlier gates before the new Qwen strategy checks."""
import os
from pathlib import Path
import subprocess
import sys


def main():
    root = Path(__file__).resolve().parents[1]
    earlier = subprocess.run([sys.executable, "checks/verify_phase8a.py", *sys.argv[1:]], cwd=root)
    if earlier.returncode or "--live" not in sys.argv[1:]:
        return earlier.returncode
    print("\nLive Qwen recovery strategy selection and independent approval across four domains", flush=True)
    env = dict(os.environ, PHOENIX_LIVE_TEST="1", PHOENIX_MODEL="qwen2.5:3b")
    return subprocess.run([sys.executable, "-m", "pytest", "checks/strategy_selection_live.py",
                           "-q", "--tb=short"], cwd=root, env=env).returncode


if __name__ == "__main__":
    raise SystemExit(main())
