"""Exploratory fixed wording stress check. No optimization."""
from run import scenes
from pathlib import Path
import json,os
from llama_cpp import Llama
import numpy as np
size=os.getenv('SIZE','05')
lm=Llama(model_path=str(Path.home()/'.cache/zhiliao-v11'/('larger.gguf' if size=='15' else 'model.gguf')),seed=12,n_gpu_layers=0,n_ctx=768,n_threads=4,verbose=False)
ids=[lm.tokenize(c.encode(),add_bos=False)[0] for c in 'ABCD']
out=[]
for i,(rel,a,b,goal,draft,*_) in enumerate(scenes):
 for y,request in zip('ABC',['就按我写的来，不用帮我改','给个方向，具体我想自己写','能写一句让我参考吗']):
  for variant,req,labels in [('order',request,'DCBA'),('words',['我打算原样发，别给建议了','别替我写，提醒我想想哪一点就好','想先看看你会怎么回，给个完整例子吧']['ABC'.index(y)],'ABCD')]:
   options=' '.join(k+v for k,v in zip(labels,[' 保留原稿不介入',' 提示思路',' 完整示范',' 不确定']))
   prompt=f'<|im_start|>system\n只根据现有信息判断我需要什么：{options}。只答字母。<|im_end|>\n<|im_start|>user\n{rel}说：{a}。又说：{b}。我的目标：{goal}。我的草稿：{draft}\n我的要求：{req}<|im_end|>\n<|im_start|>assistant\n'
   lm.reset()
   lm.eval(lm.tokenize(prompt.encode(),add_bos=False,special=True))
   z=np.array([lm._ctx.get_logits()[j] for j in ids])
   assert np.isfinite(z).all() and np.ptp(z)>0
   out.append([i,y,'ABCD'[labels.index('ABCD'[z.argmax()])],variant])
 print(i,flush=True)
Path('results/perturb'+size+'.json').write_text(json.dumps(out)+'\n')
