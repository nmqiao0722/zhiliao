from policy import *
from random import Random
from pathlib import Path
import json
seeds=[11,31,73,107,229,421,577,661]
worlds='flat growth volatile sparse bias refusal difficulty unrelated aligned lag'.split()
def generate(r,mode,error):
 base=r.choice([0,1,2,3,4] if mode!='growth' else [3,4])
 out=[]
 for t in range(12):
  d=r.choice([-1,0,1])
  y={'flat':base,'growth':base-t//3,'volatile':4*(t%2),'difficulty':base+2*d,'aligned':fixed[t],'unrelated':r.randrange(5)}.get(mode,base+d)
  y=max(0,min(4,y))
  x=4-y if mode=='bias' or r.random()<error else y
  if r.random()<(.65 if mode=='sparse' else .1):x=None
  wish=0 if mode=='refusal' else (r.choice([0,2,4]) if r.random()<.3 else None)
  out.append((y,x,d,wish,r.random()))
 if mode=='lag':out=[(y,None if i==0 else out[i-1][1],d,w,z) for i,(y,x,d,w,z) in enumerate(out)]
 return out
def replay(seq,name,shock=False):
 hist=[];done=[]
 for i,(y,x,d,wish,z) in enumerate(seq):
  if shock and i in (4,5):x=4 if y<2 else 0
  hist.append((x,d))
  done.append(allocate(name,hist,done,d,wish,z))
 for i in (0,4,8):assert sorted(done[i:i+4])==sorted(fixed[i:i+4])
 return done
def bench():
 result=[]
 for mode in worlds:
  for error in (.05,.35):
   for seed in seeds:
    r=Random(seed)
    batch=[generate(r,mode,error) for _ in range(60)]
    for name in names:
     hit=over=under=diff=loss=miss=need=viol=ask=shock=rec=trend=signal=decline=0
     for seq in batch:
      a=replay(seq,name)
      b=replay(seq,name,True)
      if a[4:6]!=b[4:6]:
       shock+=1;rec+=a[6:8]==b[6:8]
      obs=[x for y,x,d,w,z in seq]
      left=[x for x in obs[:4] if x!=None];right=[x for x in obs[-4:] if x!=None]
      if len(left)>=2 and len(right)>=2:
       signal+=1
       decline+=(sum(left)/len(left)-sum(right)/len(right)>=1.5)
      for i,(y,x,d,w,z) in enumerate(seq):
       v=a[i]
       hit+=v==y;over+=v>y;under+=v<y;diff+=v!=fixed[i];loss+=abs(v-y)
       need+=y>=3;miss+=y>=3 and v<3
       ask+=w==0;viol+=w==0 and v>0
     result.append([mode,error,seed,name,hit,over,under,diff,loss,miss,need,viol,ask,shock-rec,shock,decline,signal])
 return result
if __name__=='__main__':
 rows=bench()
 lines=['# 等配额合成回放','每行 480 条轨迹，5760 次等级分配。差异、命中、过量、不足、强需求未满足、拒助仍获非零提议、短窗恢复、趋势触发均为百分数。Δ 为较固定组减少的平均绝对错配，方括号为八个种子范围。','|环境|翻转参数|策略|差异|命中|过量|不足|绝对错配|Δ [范围]|漏强|拒仍提|恢复|趋势|','|---|---|---|---|---|---|---|---|---|---|---|---|---|']
 chart=[]
 for mode in worlds:
  for err in (.05,.35):
   for name in names:
    subset=[a[4:] for a in rows if a[0]==mode and a[1]==err and a[3]==name]
    h,o,u,d,l,m,n,v,q,b,s,g,k=map(sum,zip(*subset))
    assert h+o+u==5760
    costs=[a[4]/720 for a in subset]
    if name=='fixed':base=costs
    delta=[x-y for x,y in zip(base,costs)]
    pct=lambda x,y=5760:f'{100*x/y:.1f}' if y else '—'
    fields=[mode,err,name,pct(d),pct(h),pct(o),pct(u),f'{l/5760:.3f}',f'{sum(delta)/8:.3f} [{min(delta):.3f},{max(delta):.3f}]',pct(m,n),pct(v,q),pct(s-b,s),pct(g,k)]
    lines.append('|'+'|'.join(map(str,fields))+'|')
    chart.append(fields)
 Path('results/stress.md').write_text('\n'.join(lines)+'\n')
 Path('results/chart.json').write_text(json.dumps(chart,ensure_ascii=False)+'\n')
