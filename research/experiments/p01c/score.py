from bank import bank,indirect,visible,Counter,ROOT
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.model_selection import LeaveOneGroupOut, cross_val_predict
import re,sys

def metrics(y,p):
    assert len(y)==len(p)
    miss=sum(a==0 and b==1 for a,b in zip(y,p))
    false=sum(a==1 and b==0 for a,b in zip(y,p))
    return len(y)-miss-false,miss,false

def check(rows):
    for f in (lambda r:r['first'],lambda r:r['latest'],lambda r:r['advice'],
              lambda r:re.sub(r'\w','', ''.join(visible(r)))):
        c=Counter((r['family'],f(r),r['valid']) for r in rows)
        if any(n!=c[g,s,not y] for (g,s,y),n in c.items()):raise ValueError('marginal shortcut')

for tag,rows in [('direct',bank()),('indirect',indirect())]:
    check(rows)
    y=[int(r['valid']) for r in rows]
    X=[]
    for a,b,c in map(visible,rows):
        X.append([len(a),len(b),len(c),len(set(a)&set(c)),len(set(b)&set(c)),
                  max([n for n in range(1,len(b)+1) if any(b[j:j+n] in c for j in range(len(b)-n+1))] or [0])])
    pred=cross_val_predict(ExtraTreesClassifier(random_state=42,n_estimators=100),X,y,
        groups=[r['family'] for r in rows],cv=LeaveOneGroupOut())
    print(tag,len(y),'surface',metrics(y,pred))
    print('slot-copy diagnostic (privileged)',metrics(y,[int(r['before'] in r['latest']) for r in rows]))
    try:check([dict(r,latest=r['latest']+('!' if r['valid'] else '')) for r in rows])
    except ValueError:pass
    else:raise AssertionError('injection')
    for model in ('small','ds','qw'):
        path=ROOT/(model+'-'+tag+'.txt')
        if not path.exists() and '--audit' in sys.argv:continue
        masks=path.read_text().splitlines()
        assert len(masks)==2 and all(set(m)<=set('01') for m in masks)
        print(model,[metrics(y,list(map(int,m))) for m in masks],
              'flip',sum(a!=b for a,b in zip(*masks)))
