"""Run the full 5C verification path followed by 6A live acceptance if requested."""
from pathlib import Path
import os
import subprocess
import sys


def main():
    root = Path(__file__).resolve().parents[1]
    base = subprocess.run([sys.executable, str(root / "checks" / "verify_phase5c.py"), *sys.argv[1:]],
                          cwd=root, check=False)
    if base.returncode or "--live" not in sys.argv[1:]:
        return base.returncode
    print("\nLive Qwen plan with reviewed repair and protected artifact reuse", flush=True)
    env = dict(os.environ, PHOENIX_LIVE_TEST="1", PHOENIX_MODEL="qwen2.5:3b")
    return subprocess.run([sys.executable, "-m", "pytest", "checks/repair_live.py", "-q", "--tb=short"],
                          cwd=root, env=env, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
