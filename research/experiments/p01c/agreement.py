"""No file input. Unweighted pre-adjudication agreement on paired labels."""
from collections import Counter

def agreement(pairs):
    cells=Counter(pairs)
    n=sum(cells.values())
    if not n: raise ValueError('no paired codes')
    labels={v for pair in cells for v in pair}
    left=Counter()
    right=Counter()
    for (a,b),count in cells.items():
        left[a]+=count
        right[b]+=count
    same=sum(cells[x,x] for x in labels)/n
    expected=sum(left[x]*right[x] for x in labels)/n**2
    return dict(n=n,observed=same,kappa=None if expected==1 else (same-expected)/(1-expected),
                by_class={x:2*cells[x,x]/(left[x]+right[x]) for x in labels},cells=dict(cells))

if __name__=='__main__':
    assert agreement([(1,1)])['kappa'] is None
    assert agreement([(1,0),(0,1)])['kappa']==-1
    assert agreement([(1,1),(0,0)])['kappa']==1
    print('arithmetic fixtures passed, no independent ratings')
