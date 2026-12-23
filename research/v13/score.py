from engine import *
import random,statistics as st,hashlib
def score(case,pair):
 acts=[CARDS[j][0] for j in pair]
 ok=set(case[7]);good=set(acts)&ok
 return [len(good),int(len(set(acts))==1),sum(x in case[6] for x in acts),len(ok),int(len(good)==2)]
def report(size,priv):
 root='private/' if priv else 'outputs/'
 src=Path('private/test.json' if priv else 'dev.json')
 data=json.loads(src.read_text());rows=json.load(open(root+size+'.json'))
 assert len(data)==len(rows) and len(rows)%2==0
 res={'digest':hashlib.sha256(src.read_bytes()).hexdigest(),'families':len(data)//2}
 for order in ['base','reverse']:
  z={}
  for c,r in zip(data,rows):
   assert sorted(r[order]['rank'])==list(range(8))
   for arm,p in select(r[order]['rank'],c[6]).items():
    z.setdefault(arm,[]).append(score(c,p))
  stats={k:list(map(sum,zip(*v))) for k,v in z.items()}
  diff=[a[0]-b[0] for a,b in zip(z['D'],z['C'])]
  units=[st.mean(diff[i:i+2]) for i in range(0,len(diff),2)]
  rng=random.Random(13)
  boots=sorted(st.mean(rng.choices(units,k=len(units))) for _ in range(5000))
  res[order]=dict(sums=stats,delta=st.mean(units),interval=[boots[125],boots[4874]],median_ms=st.median(r[order]['ms'] for r in rows),tokens=sum(r[order]['n'] for r in rows))
 return res
if __name__=='__main__':
 s={m:{k:report(m,k=='holdout') for k in ['dev','holdout']} for m in sys.argv[1:]}
 Path('outputs/summary.json').write_text(json.dumps(s,indent=1)+'\n')
 for m,v in s.items():
  for split,r in v.items():
   for o in ['base','reverse']:
    t=r[o];print(m,split,o,t['sums'],round(t['delta'],2),t['interval'])
