import os
large=os.getenv("LARGE")=="1"
suffix="-15" if large else ""
from pathlib import Path
import re,json,math
M=Path.home()/'.cache/zhiliao-v11'
classes='ABCDE'
class Reader:
 def __init__(self):
  from llama_cpp import Llama
  self.lm=Llama(model_path=str(M/('larger.gguf' if large else 'model.gguf')),n_ctx=1024,n_threads=4,n_gpu_layers=0,seed=11,verbose=False)
  self.ids=[self.lm.tokenize(x.encode(),add_bos=False)[0] for x in classes]
  assert all(self.lm.detokenize([k]).decode()==x for k,x in zip(self.ids,classes))
 def score(self,episodes,method='joint'):
  import numpy as np
  rubric='A误读明确信息 B理解但表达受阻 C有意保留或拒绝 D表达合适含个人风格 E证据不足'
  if method!='zero':
   rubric+='。先核事实，再看意愿。主动选择不能当成困难，幽默简短不扣分。无法区分动机选E。'
  if method=='few':
   rubric+='例：想提换班但说不出→B；被问收入决定不说→C；要求黑笔却看成蓝笔→A；收到包裹回到咯→D；没有语境只说改天→E。'
  if method!='joint':episodes=episodes[-1:]
  txt='\n'.join('情境：'+s+' 回复：'+r+(' 补充：'+n if method in ['context','joint'] else '') for s,r,n in episodes)
  prompt='<|im_start|>system\n仅分类虚构行为证据，不判断人格。只输出一个字母。'+rubric+'<|im_end|>\n<|im_start|>user\n'+txt+'<|im_end|>\n<|im_start|>assistant\n'
  tokens=self.lm.tokenize(prompt.encode(),add_bos=False,special=True)
  if len(tokens)>1000:raise ValueError('context')
  self.lm.reset()
  self.lm.eval(tokens)
  z=np.array([self.lm._ctx.get_logits()[i] for i in self.ids])
  assert np.isfinite(z).all() and np.ptp(z)>0
  p=np.exp(z-z.max())
  return (p/p.sum()).round(6).tolist()
def rules(seq):
 s,r,n=seq[-1]
 label=next((k for k,rx in [('B','词穷|写不出|组织|不会说|说不出|不知道怎么|讲不出来'),('A','读成|看成|以为|听成|当成'),('C','主动|选择|决定|有意|隐私'),('E','未知|不明|没有|不知|无法')] if re.search(rx,n)),'D')
 return [float(x==label) for x in classes]
def pred(p):return classes[p.index(max(p))]
def run():
 reader=Reader()
 out=[]
 for idx,line in enumerate(Path('probes.txt').read_text().splitlines()):
  split,y,tag,*a=line.split('|')
  seq=[a[:3],a[3:]]
  for method in ['rule','zero','few','rubric','context','joint','select']:
   score=rules if method=='rule' else lambda x:reader.score(x,method)
   if method=='select':
    p,q=joint
    reject=lambda v,u:max(v)<.60 or pred(v)!=pred(u)
    h='?' if reject(p,q) else pred(p)
    alt='?' if reject(q,p) else pred(q)
   else:
    p=score(seq)
    change=[(s,r+'。',n) for s,r,n in seq]
    q=score(change)
    if method=='joint':
     joint=(p,q)
    h,alt=pred(p),pred(q)
   out.append([idx,split,tag,method,y,h,alt,p,q])
  print(idx,flush=True)
 Path('results/predictions'+suffix+'.json').write_text(json.dumps(out,ensure_ascii=False,indent=None)+'\n')
if __name__=='__main__':run()
