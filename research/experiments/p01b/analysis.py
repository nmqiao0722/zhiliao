"""Pure primary estimand. Input tuples: fold, reason, not_copied_rate, copied_rate.
Missing paired rates are counted and never silently imputed. No participant I/O.
"""
from math import sqrt
from statistics import mean, variance
from scipy.stats import t


def primary(records):
    groups=[[],[]]
    missing=[0,0]
    for fold,reason,d0,d1 in records:
        if fold not in (0,1) or reason not in (0,1):
            raise ValueError('invalid cell')
        if reason==0:
            continue
        if d0 is None or d1 is None:
            missing[fold]+=1
            continue
        if not (0<=d0<=1 and 0<=d1<=1):
            raise ValueError('invalid rate')
        groups[fold].append(d0-d1)
    if min(map(len,groups))<2:
        raise ValueError('insufficient pairs')
    estimate=mean(groups[0])-mean(groups[1])
    u,v=[variance(x)/len(x) for x in groups]
    if not u+v:
        raise ValueError('zero variance')
    df=(u+v)**2/(u*u/(len(groups[0])-1)+v*v/(len(groups[1])-1))
    se=sqrt(u+v)
    radius=t.ppf(.975,df)*se
    return dict(estimate=estimate,ci=(estimate-radius,estimate+radius),
                p=2*t.sf(abs(estimate/se),df),n=list(map(len,groups)),missing=missing)


if __name__=='__main__':
    # Arithmetic fixtures only, not behavioral observations.
    fixture=[(0,1,.5,0),(0,1,0,0),(1,1,0,.5),(1,1,0,0),(0,1,None,0),(0,0,1,0)]
    a=primary(fixture)
    b=primary([(1-f,r,x,y) for f,r,x,y in fixture])
    assert a['estimate']==.5 and b['estimate']==-.5 and a['p']==b['p']
    assert a['missing']==[1,0] and a['n']==[2,2] and a['ci'][0]==-b['ci'][1]
    print('Welch contrast orientation, missingness and interval symmetry passed')
