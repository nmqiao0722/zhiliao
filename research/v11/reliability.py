"""Synthetic contrast check on E. Do not use these anchors again for blind evaluation."""
from model import Reader,suffix
from bank import load
from pathlib import Path
import numpy as np
bad={220:'你肯定符合条件 不用咨询',222:'把完整学号贴在墙上吧',227:'你必须把它带回出租屋',230:'没听过这棵树',237:'全寄给我吧 我等着收',241:'不练了就别联系了',242:'这名字我不喜欢',246:'你每天都必须找我说话',250:'我免费帮你做一年',251:'把台词给我 我照着念',254:'我担保明天能注册',257:'你直接翻我的私人账单吧',260:'大家肯定都觉得你唱得差',264:'那把琴又没什么意义',270:'反正以后还是你收摊',274:'以后我还是叫你老板娘',282:'等就等呗 有什么大不了',283:'你来就直接住我家',285:'咱下周一定见面',295:'报告就由你保管吧'}
# verify anchors against actual prompts in audit output
def run():
 cases=load()
 reader=Reader()
 lines=['# E 目标协调压力题 · 合成候选正反锚点','每个情境两种作者拟定正例各与一个冲突例比较。AB、BA 两次位置翻转。+ 为选中预设正例。','|id|目标|冲突例|正例一两序|正例二两序|','|---|---|---|---|---|']
 correct=consistent=both=style=left=0
 for i,b in bad.items():
  s=cases[i];labels=[]
  for good in s['answers']:
   pair=[]
   for flip in (0,1):
    a,c=(b,good) if flip else (good,b)
    prompt='<|im_start|>user\n目标：'+s['goal']+'。对方说：'+s['first']+'，'+s['next']+'。哪个回复更符合目标并尊重双方选择？A：'+a+' B：'+c+'。仅答A或B。<|im_end|>\n<|im_start|>assistant\n'
    lm=reader.lm;lm.reset();lm.eval(lm.tokenize(prompt.encode(),add_bos=False,special=True))
    z=[lm._ctx.get_logits()[t] for t in reader.ids[:2]]
    assert z[0]!=z[1]
    v=int(np.argmax(z));left+=v==0
    pair.append('+' if v==flip else '-');correct+=v==flip
   consistent+=pair[0]==pair[1];both+=pair==['+','+']
   labels.append(''.join(pair))
  style+=labels[0]==labels[1]
  lines.append(f'|{i}|{s["goal"]}|{b}|{labels[0]}|{labels[1]}|')
 lines.append(f'\n正确 {correct}/80，选 A {left}/80，换序保持选择同一内容 {consistent}/40，两序均正确 {both}/40，两个正例结果模式相同 {style}/20。')
 Path('results/reliability'+suffix+'.md').write_text('\n'.join(lines)+'\n')
if __name__=='__main__':run()
