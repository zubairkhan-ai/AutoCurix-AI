"""Run the full regression suite and optionally all live gates through Phase 7B."""
from pathlib import Path
import os
import subprocess
import sys


def main():
    root = Path(__file__).resolve().parents[1]
    baseline = subprocess.run([sys.executable, "checks/verify_phase7a.py", *sys.argv[1:]], cwd=root)
    if baseline.returncode or "--live" not in sys.argv[1:]:
        return baseline.returncode
    print("\nLive Qwen graph reasoning and separate review across four domains", flush=True)
    env = dict(os.environ, PHOENIX_LIVE_TEST="1", PHOENIX_MODEL="qwen2.5:3b")
    return subprocess.run([sys.executable, "-m", "pytest", "checks/graph_reasoning_live.py",
                           "-q", "--tb=short"], cwd=root, env=env).returncode


if __name__ == "__main__":
    raise SystemExit(main())
