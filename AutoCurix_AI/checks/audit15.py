"""Integrity, pairing and variant sensitivity checks for offline benchmark results."""
from collections import defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path
import statistics
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from checks.benchmark15 import ARMS, interval, write_csv
from checks.cases15 import suite


def audit(folder):
    meta=json.loads((folder/'manifest.json').read_text())
    trials=folder/'trials.csv'
    if sha256(trials.read_bytes()).hexdigest()!=meta['trials_sha256']:
        raise ValueError('Trial file changed')
    expected={task.uid:(seed,task) for seed in meta['seeds'] for task in suite(seed,meta['rounds'])}
    if set(expected)&set(meta['training_hashes']) or len(expected)!=meta['test_size']:
        raise ValueError('Training overlap or duplicate input')
    paired=defaultdict(dict)
    with trials.open(newline='',encoding='utf-8') as f:
        for r in csv.DictReader(f):
            uid=r['uid']
            seed,t=expected[uid]
            budget=int(r['budget'])
            if (budget not in (5,24) or int(r['probes'])>budget or r['tool']!=t.tool
                    or seed!=int(r['seed']) or int(r['variant'])!=t.variant
                    or int(r['positive'])!=int(t.case.truth is not None)
                    or sum(int(r[k]) for k in ['wrong','blocked','recovered'])!=1):
                raise ValueError('Invalid receipt')
            bucket=paired[budget,uid]
            if r['arm'] in bucket:
                raise ValueError('Arm duplicated')
            bucket[r['arm']]=r
    if len(paired)!=2*len(expected) or any(v.keys()!=ARMS.keys() for v in paired.values()):
        raise ValueError('Missing arm or input')
    stats=[]
    for budget in (5,24):
        for arm in ARMS:
            if arm=='D_full':
                continue
            blocks=defaultdict(list)
            for uid,(_,task) in expected.items():
                if task.case.truth is None:
                    continue
                pair=paired[budget,uid]
                diff=int(pair['D_full']['recovered'])-int(pair[arm]['recovered'])
                blocks[task.tool,task.variant].append(diff)
            diffs=[v for block in blocks.values() for v in block]
            # Resample whole tool/recipe blocks, keeping repeats, seeds and both policies together.
            delta,lo,hi=interval([statistics.mean(v) for v in blocks.values()])
            stats.append(dict(budget=budget,other=arm,blocks=len(blocks),wins=diffs.count(1),
                              losses=diffs.count(-1),ties=diffs.count(0),delta=delta,low95=lo,high95=hi))
    write_csv(folder/'sensitivity.csv',stats)
    print('PASS |',len(expected),'distinct held-out inputs,',len(paired)*len(ARMS),
          'paired trial receipts. Split, budget, outcomes and complete arm coverage verified.')


if __name__=='__main__':
    audit(Path(sys.argv[1]))
