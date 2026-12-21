from math import ceil, sqrt
from statistics import NormalDist
z=NormalDist().inv_cdf(.975)+NormalDist().inv_cdf(.8)
with open('results/power.md','w') as f:
 print('# 两独立组敏感性 · 规划假设，非先导数据\n\n|题数|同人跨题相关ρ|单评信度r|基线相关b|题目效应SD|流失|d=.2|d=.35|d=.5|\n|---|---|---|---|---|---|---|---|---|',file=f)
 for k,rho,r,b,t,loss in [(6,.4,.8,.5,0,.2),(6,.4,.8,.5,.12,.2),(6,.4,.6,.5,.12,.2),(6,.4,.8,.5,.12,.35),(12,.4,.8,.5,.12,.2),(6,.65,.8,0,.2,.25)]:
  v=rho*(1-b*b)+(1-rho)/k+(1/r-1)/(2*k)
  def need(d):
   margin=(d/z)**2-t*t/k
   return ceil(ceil(2*v/margin)/(1-loss)) if margin>0 else '增加题目'
  print('|'+ '|'.join(map(str,[k,rho,r,b,t,loss,*map(need,[.2,.35,.5])]))+'|',file=f)
