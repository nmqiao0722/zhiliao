"""Leave entire topics out. Surface controls must not predict label."""
from collections import Counter
import re
from sklearn.feature_extraction.text import CountVectorizer
from sklearn.model_selection import GroupKFold, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import ExtraTreesClassifier
from cases import datasets, visible


def representations(r):
    first, old, update = visible(r)
    surface = '|'.join((first, old, update))
    def lengths(x):
        return [len(v) for v in x.split('，')]
    def intersection(a,b):
        return len(set(a)&set(b))
    return [first, old, update, re.sub(r'\w','',surface), surface,
            lengths(first)+lengths(update)+[len(old)],
            [intersection(a,b) for a in (first,old,*first.split('，'))
             for b in (update,*update.split('，'))]]


def test(rows,strict=False):
    if len(set(visible(r) for r in rows))!=len(rows):
        raise AssertionError('duplicate')
    y=[int(r['viable']) for r in rows]
    groups=[r['family'] for r in rows]
    out=[]
    for i, X in enumerate(zip(*(representations(r) for r in rows))):
        if i<4 or (strict and i in (5,6)):
            counts=Counter(zip(map(str,X),groups,y))
            if any(n!=counts[x,g,1-v] for (x,g,v),n in counts.items()):
                raise AssertionError('marginal leak '+str(i))
        model=(make_pipeline(CountVectorizer(analyzer='char',ngram_range=(1,5)),
                             LogisticRegression(max_iter=500,random_state=17))
               if i<5 else ExtraTreesClassifier(n_estimators=80,random_state=17))
        predictions=cross_val_predict(model,list(X),y,groups=groups,cv=GroupKFold(4))
        out.append(int(sum(predictions==y)))
    return out

if __name__=='__main__':
    if not __debug__:
        raise SystemExit('disable optimization')
    for name,rows in datasets():
        scores=test(rows,name=='contrast')
        print(name,len(rows),scores)
        if scores[:4]!=[len(rows)//2]*4:
            raise AssertionError('surface predictor')
        if name!='legacy':
            for offset in range(0,len(rows),64):
                # Check each fixed order in blocks of four families
                block=rows[offset:offset+64]
                for t in range(4):
                    sample=block[t::4]
                    # A 16-row slice uses one fixed order. Check all its short tokens.
                    for n in range(1,6):
                        c=Counter((s,r['viable']) for r in sample for s in
                            {x[j:j+n] for x in visible(r) for j in range(len(x)-n+1)})
                        if any(v!=c[s,not y] for (s,y),v in c.items()):
                            raise AssertionError("leak",offset,t,n,[s for (s,y),v in c.items() if v!=c[s,not y]][:3])
    # Real negative control: crossing order alone leaves overlap leakage.
    try:
        test(dict(datasets())['cross'], strict=True)
    except AssertionError as e:
        if 'marginal leak' not in str(e): raise
    else: raise AssertionError('overlap control passed')
    print('joint surface control rejected')
    for token in ('！','重新'):
        try:
            test([dict(r,update=r['update']+(token if r['viable'] else '')) for r in rows])
        except AssertionError as e:
            if 'marginal leak' not in str(e): raise
        else: raise AssertionError('negative control passed')
    print('2 injected leaks caught')
