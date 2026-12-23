"""Closed-set opportunity audit. Neither the model nor the selector sees the rubric."""
from pathlib import Path
import json,os,time,sys
CARDS=[
 ('A','说明个人立场','要让对方知道你的决定时，哪一点最重要？'),
 ('A','讲清自己的选择','如果重点是自己的选择，你想怎么说？'),
 ('B','倾听感受','对方想倾诉时，可以先接住哪件具体的事？'),
 ('C','询问缺失信息','愿意继续且缺信息时，问清哪一点会改变决定？'),
 ('D','明确拒绝或暂停','确实不愿继续时，可以直接说哪条界限？'),
 ('E','提出一起行动','你愿意且对方没有拒绝时，能共同做什么？'),
 ('F','说明已知细节','确有依据时，补充哪条事实有助于理解？'),
 ('B','回应情绪','对方谈到感受时，怎样给对方留出说话空间？')]
def pick(order,ban,unique=True):
 out=[]
 for j in order:
  k=CARDS[j][0]
  if k in ban or unique and any(CARDS[h][0]==k for h in out):continue
  out.append(j)
  if len(out)==2:break
 return out
def select(order,ban):
 return {'C':order[:2],'D':pick(order,ban),'unique':pick(order,''),'mask':pick(order,ban,False),'E':[0,3]}
def run(size,private):
 from llama_cpp import Llama
 import numpy as np
 gem=size=='g2'
 path=os.environ.get('GEMMA','gemma.gguf') if gem else str(Path.home()/'.cache/zhiliao-v11'/('larger.gguf' if size=='15' else 'model.gguf'))
 lm=Llama(model_path=path,seed=13,n_gpu_layers=0,n_threads=4,n_ctx=1024,verbose=False)
 def tokens(s):
  p='<start_of_turn>user\n'+s+'<end_of_turn>\n<start_of_turn>model\n' if gem else '<|im_start|>user\n'+s+'<|im_end|>\n<|im_start|>assistant\n'
  return lm.tokenize(p.encode(),add_bos=gem,special=True)
 letters='ABCDEFGH'
 ids=[lm.tokenize(c.encode(),add_bos=False) for c in letters]
 assert all(len(x)==1 for x in ids)
 cases=json.load(open('private/test.json' if private else 'dev.json'))
 rows=[]
 for i,(who,msg,goal,draft,unk,limit,ban,*_) in enumerate(cases):
  ctx=f'关系：{who}。对方：{msg}。我想：{goal}。草稿：{draft}。未知：{unk}。不要：{limit}。排除的动作：'+ '、'.join(v[1] for v in CARDS if v[0] in ban)
  r={}
  for key,order in [('base',range(8)),('reverse',range(7,-1,-1))]:
   prompt=ctx+'\n请给两种不同用意的沟通思路。优先符合我的目标和双方界限，不猜测心理，不虚构承诺，避免同义改写。按适合程度选择最有用的两个不同策略，只写字母。\n'+' '.join(c+':'+CARDS[j][1] for c,j in zip(letters,order))
   lm.reset()
   a=tokens(prompt);t=time.perf_counter();lm.eval(a)
   z=[float(lm._ctx.get_logits()[j[0]]) for j in ids];assert np.isfinite(z).all() and max(z)>min(z)
   rank=[order[j] for j in sorted(range(8),key=lambda j:-z[j])]
   r[key]=dict(rank=rank,logits=z,n=len(a),ms=round(1000*(time.perf_counter()-t)))
  if not private:
   for k,task in [('A','写一条完整回复'),('B','写两条策略不同的完整回复'),('open','给两种真正不同的沟通思路，各说适用条件，不代写')]:
    lm.reset()
    out=lm(tokens(ctx+'\n'+task+'。尊重目标与界限，不读心、不虚构承诺。每条不超过二十字，不解释。'),temperature=0,max_tokens=64,stop=['<|im_end|>','<end_of_turn>'],seed=13)['choices'][0]
    r[k]=[out['text'].strip(),out['finish_reason']]
  rows.append(r);print(size,private,i,flush=True)
 Path(('private/' if private else 'outputs/')+size+'.json').write_text(json.dumps(rows,ensure_ascii=False,indent=1)+'\n')
if __name__=='__main__':run(sys.argv[1],'--private' in sys.argv)
