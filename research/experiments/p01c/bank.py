from pathlib import Path
from itertools import product
from collections import Counter
import json, hashlib
ROOT=Path(__file__).resolve().parent

def bank(reserved=False):
    lines=(ROOT/('reserved.local' if reserved else 'items.txt')).read_text().splitlines()
    rows=[]
    for i,line in enumerate(lines):
        family,slot,a,b,first,old,extra,last=line.split('|')
        for j,k in product(range(2),repeat=2):
            before,after=(a,b)[j],(a,b)[k]
            assert old.count('{}')==first.count('{}')==last.count('{}')==1
            rows.append(dict(family=family,slot=slot,first=first.format(before),
                             advice=old.format(before),extra=extra,latest=last.format(after),
                             before=before,after=after,valid=j==k))
    return rows

def visible(r):
    return [r[x] for x in ('first','advice','latest')]

def indirect():
    rows=[]
    for line in (ROOT/'indirect.txt').read_text().splitlines():
        family,slot,a,b,first,old,extra,last,c,d=line.split('|')
        for j,k in product(range(2),repeat=2):
            before,after=(a,b)[j],(a,b)[k]
            rows.append(dict(family=family,slot=slot,first=first.format(before),
                             advice=old.format(before),extra=extra,latest=last.format((c,d)[k]),
                             before=before,after=after,valid=j==k))
    return rows

if __name__=='__main__':
    import sys
    rows=indirect() if "--indirect" in sys.argv else bank()
    if '--model' in sys.argv:
        print(json.dumps([visible(r) for r in rows],ensure_ascii=False))
    else:
        for reserved in [False,True]:
            if reserved and not (ROOT/'reserved.local').exists():continue
            rows=bank(reserved)
            print(len(rows),hashlib.sha256(json.dumps(rows).encode()).hexdigest())
            assert len({tuple(visible(r)) for r in rows})==len(rows)
            for key in ('first','advice','latest','family','slot','extra'):
                c=Counter((r[key],r['valid']) for r in rows)
                assert all(n==c[x,not y] for (x,y),n in c.items())
