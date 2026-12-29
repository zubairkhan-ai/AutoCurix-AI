"""Check relative documentation links, benchmark data and optional original source hashes."""
import argparse
import csv
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'AutoCurix_AI'


def check_manifest():
    lines = (APP/'SHA256SUMS.txt').read_text(encoding='utf-8').splitlines()
    entries = set()
    for line in lines:
        expected, name = line.split('  ', 1)
        source = (APP/name).resolve()
        if not source.is_relative_to(APP) or name in entries:
            raise ValueError(f'Invalid source entry {name}')
        entries.add(name)
        if hashlib.sha256(source.read_bytes()).hexdigest() != expected:
            raise ValueError(f'Digest mismatch in {name}')
    if len(entries) != 336:
        raise ValueError('Unexpected Studio 15 source count')
    print('PASS | 336 original application hashes')


def check_docs():
    files = [*ROOT.glob('*.md'), *(ROOT/'docs').glob('*.md'), *(ROOT/'showcase').glob('*.md')]
    count = 0
    for page in files:
        for link in re.findall(r'\]\(([^)]+)\)', page.read_text(encoding='utf-8')):
            if link.startswith(('https://', 'http://', 'mailto:')):
                continue
            target, _, fragment = link.partition('#')
            resolved = (page.parent/target).resolve() if target else page
            if not resolved.is_relative_to(ROOT) or not resolved.exists():
                raise ValueError(f'{page.name} links to missing path {link}')
            if fragment and resolved.suffix == '.md':
                headings = re.findall(r'^#+ (.*)$', resolved.read_text(encoding='utf-8'), re.M)
                if fragment not in [re.sub(r'[^\w -]', '', h.lower()).replace(' ', '-') for h in headings]:
                    raise ValueError(f'Missing heading in {link}')
            count += 1
    print(f'PASS | {len(files)} public Markdown files | {count} local links')


def check_study():
    study = ROOT/'verification/research15'
    with (study/'summary.csv').open(encoding='utf-8', newline='') as stream:
        rows = {(row['arm'], int(row['budget'])): row for row in csv.DictReader(stream)
                if row['domain'] == 'all'}
    expected = {'A_single': (195, 255), 'B_retry': (270, 480),
                'C_vector': (355, 480), 'D_full': (345, 480)}
    for key, results in expected.items():
        for n, budget in zip(results, (5, 24)):
            row = rows[key, budget]
            values = tuple(float(row[k]) for k in ('recovered','recoverable','controls','wrong','safe_escalation'))
            if values != (n, 480, 120, 0, 1):
                raise ValueError(f'Unexpected results for {key} at {budget}')
    # audit15 emits a sensitivity CSV. Keep the evidence in the repository read-only.
    with TemporaryDirectory() as tmp:
        copy = Path(tmp)/'study'
        shutil.copytree(study, copy)
        (copy/'sensitivity.csv').unlink()
        subprocess.run([sys.executable, 'checks/audit15.py', str(copy)], cwd=APP, check=True)
        if (copy/'sensitivity.csv').read_bytes() != (study/'sensitivity.csv').read_bytes():
            raise ValueError('Sensitivity results differ')
    print('PASS | published counts and sensitivity table')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--docs-only', action='store_true', help='Allow application edits during development')
    options = parser.parse_args()
    if not options.docs_only:
        check_manifest()
    check_docs()
    check_study()
