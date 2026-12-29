"""Single-command regression runner. Use --live to include the local Qwen gates."""
import argparse
from datetime import datetime
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main(*, include_recovery=False, include_memory=False):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--live", action="store_true", help="Use the local Ollama server with qwen2.5:3b")
    args = parser.parse_args()
    env = dict(os.environ, PHOENIX_MODEL="qwen2.5:3b",
               PHOENIX_LIVE_TEST="1" if args.live else "0")
    groups = [("Regression suite", ["pytest", "-q", "-rs", "--tb=short"])]
    if args.live:
        prefix = "phase5b_gate_" if include_recovery else "phase5a_gate_"
        if include_memory:
            prefix = "phase5c_gate_"
        report = prefix + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".json"
        groups.append(("Live plan, execution and coordination checks",
                       ["pytest", "checks/dependency_live.py", "checks/validation_live.py",
                        "checks/execution_live.py", "checks/coordination_live.py", "-q", "--tb=short"]))
        if include_recovery:
            groups.append(("Live Qwen recovery checks with controlled file faults",
                           ["pytest", "checks/recovery_live.py", "-q", "--tb=short"]))
        if include_memory:
            groups.append(("Live Qwen memory checks with isolated history",
                           ["pytest", "checks/memory_live.py", "-q", "--tb=short"]))
        groups.append(("Live understanding gate",
                       ["phoenix.understanding_gate", "--repeat", "3", "--output", report]))
    else:
        print("Offline mode. Live Qwen checks are excluded.", flush=True)
    for label, command in groups:
        print(f"\n{label}", flush=True)
        run = subprocess.run([sys.executable, "-m", *command], cwd=ROOT, env=env, check=False)
        if run.returncode:
            print(f"Stopped after {label} (exit {run.returncode}).", file=sys.stderr)
            return run.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
