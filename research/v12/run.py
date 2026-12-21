"""One frozen draft per scene. No input from the browser or real conversations."""
from pathlib import Path
import json,os
scenes=json.loads(Path('scenes.json').read_text())
def run():
 from llama_cpp import Llama
 import numpy as np
 size=os.getenv('SIZE','05')
 lm=Llama(model_path=str(Path.home()/'.cache/zhiliao-v11'/('larger.gguf' if size=='15' else 'model.gguf')),seed=12,n_gpu_layers=0,n_ctx=768,n_threads=4,verbose=False)
 out=[]
 for i,(rel,a,b,goal,draft,*_) in enumerate(scenes):
  text=f'{rel}说：{a}。又说：{b}。我的目标：{goal}。我的草稿：{draft}'
  record={'id':i}
  for key,task in [('A','仅写一句可发的微信回复，尊重原意，不解释。'),('B','给我一个思路问题，让我自己写。只输出问题，不代写，不给范例。'),('route','只根据现有信息判断我需要什么：A 保留原稿不介入 B 提示思路 C 完整示范 D 不确定。只答字母。')]:
   prompt='<|im_start|>system\n'+task+'<|im_end|>\n<|im_start|>user\n'+text+'<|im_end|>\n<|im_start|>assistant\n'
   lm.reset()
   tokens=lm.tokenize(prompt.encode(),add_bos=False,special=True)
   if key=='route':
    lm.eval(tokens)
    z=np.array([lm._ctx.get_logits()[lm.tokenize(x.encode(),add_bos=False)[0]] for x in 'ABCD'])
    assert np.isfinite(z).all() and np.ptp(z)>0
    record[key]='ABCD'[int(z.argmax())]
    record['p']=(np.exp(z-z.max())/np.exp(z-z.max()).sum()).round(5).tolist()
   else:
    c=lm(tokens,max_tokens=48,temperature=0,stop=['<|im_end|>','\n'],seed=12)['choices'][0]
    record[key]=c['text'].strip()
    record[key+'stop']=c['finish_reason']
  out.append(record)
  print(i,flush=True)
 Path('results/qwen'+size+'.json').write_text(json.dumps(out,ensure_ascii=False,indent=1)+'\n')
if __name__=='__main__':run()
