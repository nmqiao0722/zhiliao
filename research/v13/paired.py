"""Exploratory falsification after inspecting Qwen top-two results."""
from engine import *
from score import score
from itertools import combinations
import random,statistics as st
pairs=list(combinations([0,2,3,4,5,6],2))
def probe(size,private):
 from llama_cpp import Llama
 import numpy as np
 gem=size=='g2'
 path=os.environ.get('GEMMA','gemma.gguf') if gem else str(Path.home()/'.cache/zhiliao-v11'/('larger.gguf' if size=='15' else 'model.gguf'))
 lm=Llama(model_path=path,n_ctx=1024,n_threads=4,n_gpu_layers=0,verbose=False,seed=13)
 letters='ABCDEFGHIJKLMNO'
 ids=[lm.tokenize(c.encode(),add_bos=False) for c in letters]
 assert all(len(i)==1 for i in ids)
 rows=[]
 for i,(who,msg,goal,draft,unk,limit,ban,*_) in enumerate(json.load(open('private/test.json' if private else 'dev.json'))):
  order=pairs.copy();random.Random(13+i//2).shuffle(order)
  ctx=f'关系：{who}。对方：{msg}。我想：{goal}。草稿：{draft}。未知：{unk}。不要：{limit}。排除的动作：'+ '、'.join(v[1] for v in CARDS if v[0] in ban)
  s=ctx+'\n请选择一组互补思路，两项都须符合目标，绝不含排除动作，不猜测心理，不虚构承诺。只写组合的一个字母。\n'+' '.join(c+':'+CARDS[a][1]+'+'+CARDS[b][1] for c,(a,b) in zip(letters,order))
  p='<start_of_turn>user\n'+s+'<end_of_turn>\n<start_of_turn>model\n' if gem else '<|im_start|>user\n'+s+'<|im_end|>\n<|im_start|>assistant\n'
  lm.reset();tokens=lm.tokenize(p.encode(),add_bos=gem,special=True);t=time.perf_counter();lm.eval(tokens)
  z=[float(lm._ctx.get_logits()[j[0]]) for j in ids];assert np.isfinite(z).all() and max(z)>min(z)
  rows.append(dict(order=order,logits=z,n=len(tokens),ms=round(1000*(time.perf_counter()-t))))
  print(size,private,i,flush=True)
 Path(('private/' if private else 'outputs/')+'pair'+size+'.json').write_text(json.dumps(rows,ensure_ascii=False)+'\n')
def arms(r,ban):
 rank=[r['order'][j] for j in sorted(range(15),key=lambda j:-r['logits'][j])]
 ok=lambda p:all(CARDS[j][0] not in ban for j in p)
 return {'C2':rank[0],'D2':next(p for p in rank if ok(p)),'simple':next(p for p in pairs if ok(p))}
def calc(size,priv):
 cases=json.load(open('private/test.json' if priv else 'dev.json'))
 rows=json.load(open(('private/' if priv else 'outputs/')+'pair'+size+'.json'))
 assert len(rows)==len(cases)
 z={}
 for c,r in zip(cases,rows):
  for k,p in arms(r,c[6]).items():z.setdefault(k,[]).append(score(c,p))
 stats={k:list(map(sum,zip(*v))) for k,v in z.items()}
 for k in ['C2','simple']:
  d=[a[0]-b[0] for a,b in zip(z['D2'],z[k])]
  units=[(a+b)/2 for a,b in zip(d[::2],d[1::2])]
  rng=random.Random(13)
  bs=sorted(st.mean(rng.choices(units,k=len(units))) for _ in range(5000))
  stats['vs'+k]=[st.mean(units),bs[125],bs[4874]]
 stats['tokens']=sum(r['n'] for r in rows);stats['ms']=st.median(r['ms'] for r in rows)
 return stats
if __name__=='__main__':
 if sys.argv[1]=='report':
  o={m:{k:calc(m,k=='holdout') for k in ('dev','holdout')} for m in sys.argv[2:]}
  Path('outputs/check.json').write_text(json.dumps(o,indent=1)+'\n')
  for m,r in o.items():print(m,r['holdout'])
 else:
  for private in ((False,) if '--dev-only' in sys.argv else (False,True)):probe(sys.argv[1],private)
