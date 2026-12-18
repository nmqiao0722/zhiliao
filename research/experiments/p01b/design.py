"""Design sensitivity only. No participant records or synthetic outcome logs."""
from itertools import product
import random
import math
from statistics import NormalDist
from collections import Counter

def schedule(n, seed=418):
    if n%16: raise ValueError('complete blocks of 16 required')
    rng=random.Random(seed)
    for _ in range(n//16):
        cells=list(product(range(2),range(2),range(4)))
        rng.shuffle(cells)
        for fold,reason,offset in cells:
            trials=[(item,*divmod((item+offset)%4,2)) for item in range(24)]
            rng.shuffle(trials)
            yield fold,reason,trials

def check(n):
    people=list(schedule(n))
    cells=Counter()
    for f,r,trials in people:
        assert len(set(t[0] for t in trials))==24
        assert set(Counter((d,c) for _,d,c in trials).values())=={6}
        cells.update((f,r,i,d,c) for i,d,c in trials)
    assert len(cells)==384 and set(cells.values())=={n//16}

def required(sd,delta=.08):
    # Equal allocation to four cells, primary comparison between two reason-on groups.
    z=NormalDist().inv_cdf
    per_arm=2*((z(.975)+z(.8))*sd/delta)**2
    return math.ceil(4*per_arm/16)*16

if __name__=='__main__':
    for sd in (.15,.20,.25,.30):
        n=required(sd)
        check(n)
        print(sd,n,math.ceil(n/.85/16)*16)
