import json,collections
from pathlib import Path
from model import classes,suffix
items=json.loads(Path('results/predictions'+suffix+'.json').read_text())
lines=['# 冻结探针 · 合成证据分类','指标除计数和矩阵外为比例，混淆矩阵行是真值 A–E，列是预测 A–E、拒判。','']
for split in ['dev','test']:
 lines+=['## '+split,'|方法|n|准确率|Macro-F1|ECE5|拒判率|覆盖|选择风险|加句号一致率|','|---|---|---|---|---|---|---|---|---|']
 matrices=[]
 tags=collections.defaultdict(list)
 for method in dict.fromkeys(x[3] for x in items):
  data=[x for x in items if x[1]==split and x[3]==method]
  n=len(data)
  mat=[[0]*6 for i in classes]
  bins=collections.defaultdict(list)
  for _,_,tag,_,y,h,alt,p,q in data:
   mat[classes.index(y)][(classes+'?').index(h)]+=1
   if h!='?':bins[min(int(max(p)*5),4)].append(max(p)-int(y==h))
   if method=='joint':tags[tag].append(y==h)
  ok=sum(row[i] for i,row in enumerate(mat));a=n-sum(row[5] for row in mat)
  f=sum(2*row[i]/(sum(row)+sum(x[i] for x in mat)) for i,row in enumerate(mat))/5
  vals=[ok/n,f,sum(abs(sum(b)) for b in bins.values())/a if a else None,1-a/n,a/n,1-ok/a if a else None,sum(x[5]==x[6] for x in data)/n if method!='select' else None]
  lines+=['|'+method+'|'+str(n)+'|'+'|'.join('—' if v==None else f'{v:.3f}' for v in vals)+'|']
  matrices+=['',method+'　'+' / '.join(' '.join(map(str,row)) for row in mat)]
 lines+=['','joint 分层正确数　'+'，'.join(f'{k} {sum(v)}/{len(v)}' for k,v in tags.items())]+matrices+['']
Path('results/benchmark'+suffix+'.md').write_text('\n'.join(lines).rstrip()+'\n')
