from bank import load
from model import M
import numpy as np,onnxruntime as ort,tokenizers
from pathlib import Path
from collections import Counter
from itertools import combinations
tok=tokenizers.Tokenizer.from_file(str(M/'tokenizer.json'))
opt=ort.SessionOptions()
opt.intra_op_num_threads=3
rt=ort.InferenceSession(str(M/'model_quantized.onnx'),opt,providers=['CPUExecutionProvider'])
def embed(s):
 ids=tok.encode(s).ids
 x=np.array([ids],dtype=np.int64)
 inputs={'input_ids':x,'token_type_ids':x*0,'attention_mask':x*0+1}
 z=rt.run(None,{a.name:inputs[a.name] for a in rt.get_inputs()})[0][0,0]
 return z/np.linalg.norm(z)
data=load()
assert len(data)==len(set(r['first'] for r in data))==300
assert all(len({r['split'] for r in data if r['family']==f})==1 for f in set(s['family'] for s in data))
def scene(r):return r['first']+'。'+r['next']+'。'+r['goal']
def gram(s):return {s[i:i+3] for i in range(len(s)-2)}
def sim(a,b):return len(a&b)/len(a|b)
s=[scene(r) for r in data]
v=np.stack(list(map(embed,s)))
dots=v@v.T
pairs=[(float(dots[i,j]),i,j,sim(gram(s[i]),gram(s[j]))) for i,j in combinations(range(len(data)),2)]
cross=[p for p in pairs if data[p[1]]['split']!=data[p[2]]['split']]
flags=[p for p in cross if p[0]>=.82 or p[3]>=.25]
out=['# BGE 语义审计','各分区 '+str(Counter(r['split'] for r in data)),f'全部 {len(pairs)} 对，跨集 {len(cross)} 对，余弦≥.82 或字符三元组 Jaccard≥.25 跨集 {len(flags)} 对。','按余弦的跨集前十及全部命中，题号从 0 开始。']
for c,i,j,l in sorted(set(flags+sorted(cross,reverse=True)[:10]),reverse=True):
 out.append(f'- {i} ↔ {j}　{c:.3f} / {l:.3f}　{s[i]} ⇄ {s[j]}')
out+=['内部最高 '+str([(i,j,round(c,3)) for c,i,j,l in sorted(pairs,reverse=True)[:5]])]
Path('results/audit.md').write_text('\n\n'.join(out)+'\n')
answers=[(r['id'],r['split'],t) for r in data for t in r['answers']]
shared=[(i,j,s) for (i,a,s),(j,b,t) in combinations(answers,2) if a!=b and s==t]
P=Path('results/audit.md')
with P.open('a') as f:
 print('\n跨集候选答句完全一致',len(shared),shared[:10],file=f)
 print('\n按更宽松余弦阈值统计',[(u,sum(p[0]>=u for p in cross)) for u in [.65,.70,.75,.80]],file=f)
