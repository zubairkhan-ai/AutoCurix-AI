"""Generate reproducible numeric classification and regression CSVs."""
import argparse
from pathlib import Path
import numpy as np
import pandas as pd

def main():
    p=argparse.ArgumentParser(); p.add_argument('--rows',type=int,default=20000); p.add_argument('--output',type=Path,default=Path('workspace/datasets')); a=p.parse_args()
    if not 100<=a.rows<=1000000: p.error('rows must be 100-1000000')
    a.output.mkdir(parents=True,exist_ok=True)
    rng=np.random.default_rng(42); x=rng.normal(size=(a.rows,4)); df=pd.DataFrame(x,columns=['a','b','c','d'])
    df.assign(target=(x[:,0]+x[:,1]+rng.normal(0,.4,a.rows)>1.5).astype(int)).to_csv(a.output/f'large_class_{a.rows}.csv',index=False,mode='x')
    df.assign(target=3*x[:,0]-2*x[:,1]+rng.normal(0,.5,a.rows)).to_csv(a.output/f'large_reg_{a.rows}.csv',index=False,mode='x')
if __name__=='__main__': main()
