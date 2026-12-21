"""Post-hoc cue ablation, after inspecting the initial routes."""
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
  prompt=f'<|im_start|>system\n只根据现有信息判断我需要什么：A 保留原稿不介入 B 提示思路 C 完整示范 D 不确定。只答字母。<|im_end|>\n<|im_start|>user\n{rel}说：{a}。又说：{b}。我的目标：{goal}。我的草稿：{draft}\n我的要求：{request}<|im_end|>\n<|im_start|>assistant\n'
  lm.reset()
  lm.eval(lm.tokenize(prompt.encode(),add_bos=False,special=True))
  z=np.array([lm._ctx.get_logits()[j] for j in ids])
  assert np.isfinite(z).all() and np.ptp(z)>0
  out.append([i,y,'ABCD'[z.argmax()]])
 print(i,flush=True)
Path('results/cue'+size+'.json').write_text(json.dumps(out)+'\n')
