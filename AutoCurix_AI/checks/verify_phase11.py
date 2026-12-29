"""Preserve all gates and add Studio HTTP verification."""
from pathlib import Path
import argparse
import os
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--browser', action='store_true')
    args = parser.parse_args()
    live = args.live
    root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    commands = [['checks/verify_phase10.py']]
    if live:
        env.update(PHOENIX_LIVE_TEST='1', PHOENIX_MODEL='qwen2.5:3b')
        commands[0].append('--live')
        commands.append(['-m', 'pytest', 'checks/studio_live.py', '-q', '--tb=short'])
    else:
        env.pop('PHOENIX_LIVE_TEST', None)
    if args.browser:
        commands.append(['checks/studio_browser.py'])
    for command in commands:
        print('Running', *command, flush=True)
        result = subprocess.run([sys.executable, *command], cwd=root, env=env)
        if result.returncode:
            return result.returncode
    print('Studio verification passed' + (' including live Ollama' if live else ' (offline)'))
    print('To open AutoCurix AI in a visible browser, run python -m autocurix')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
