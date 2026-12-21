const p=require('../algorithms/policy'),fs=require('fs'),assert=require('node:assert/strict')
const types=['理解','表达','混合','稳定','快速','缓慢','波动','拒助','特殊风格','错判']
const scenarios=['常规','稀疏','反向','固定吻合','滞后']
let state=10212026
const rand=()=>((state=(Math.imul(1664525,state)+1013904223)>>>0)/4294967296)
const clamp=x=>Math.min(4,Math.max(0,x))
const metrics=['steps','diagnoses','wrongDx','wrongAction','mismatch','over','under','changes','extra','shocked','recovered','Lsum','depart']
function world(j,mode){
 let prev=2
 return p.fixed.map((base,t)=>{
  const kind=rand()<.5?0:1
  const x=[kind?1:3,kind?3:1,4,0,4-Math.floor(t/2),4-Math.floor(t/5),t%2?0:4,2,0,1][j]
  const truth=mode==='固定吻合'?base:clamp(x+(rand()<.12?(rand()<.5?-1:1):0))
  let obs=mode==='滞后'?prev:truth
  prev=truth
  if(mode==='反向'||j===9||j===8&&rand()<.35)obs=4-obs
  if(rand()<.16)obs=clamp(obs+(obs===4?-1:1))
  if(rand()<(mode==='稀疏'?.65:.08))obs=null
  return {truth,obs,wish:j===7?0:rand()<.55?truth:Math.floor(rand()*5),u:rand()}
 })
}
function play(name,data,shock=false){
 const rows=[],done=[]
 return data.map(({truth,obs,wish,u},i)=>{
  rows.push({id:i,need:shock&&[3,4].includes(i)?(truth<2?4:0):obs})
  const {level,dx}=p.decide(name,rows,done,wish,u)
  done.push(level)
  return {level,dx,truth}
 })
}
let csv='world,type,policy,'+metrics.join(',')+'\n'
let table='# 离线结果 · 仅合成轨迹\n\n各行 1000 条等权轨迹，12000 个决策。百分数保留一位，切换与操作按每条轨迹计。\n\n|世界|策略|覆盖%|判错%|错干预%|错配%|过%|欠%|切换|受扰数|恢复%|操作|异于C%|\n|---|---|---|---|---|---|---|---|---|---|---|---|---|\n'
for(const mode of scenarios){
 const totals=p.names.map(()=>metrics.map(()=>0))
 for(const [j,type] of types.entries()){
  const batch=Array.from({length:100},()=>world(j,mode))
  p.names.forEach((name,k)=>{
   const r=metrics.map(()=>0)
   for(const seq of batch){
    const a=play(name,seq),b=play(name,seq,true)
    a.forEach(({level:l,dx,truth:y},i)=>{
     r[0]++;r[1]+=dx!==null;r[2]+=dx!==null&&dx!==y
     r[3]+=l>0&&y===0;r[4]+=l!==y;r[5]+=l>y;r[6]+=l<y
     r[7]+=i>0&&l!==a[i-1].level
     r[8]+=Number(['self','joint'].includes(name))
     r[11]+=l;r[12]+=l!==p.fixed[i]
    })
    if([3,4].some(i=>a[i].level!==b[i].level)){
     r[9]++
     r[10]+=[6,7].every(i=>a[i].level===b[i].level)
    }
   }
   assert.equal(r[4],r[5]+r[6])
   if(['matched','fixed'].includes(name))assert.equal(r[11],1900)
   csv+=[mode,type,name,...r].join(',')+'\n'
   r.forEach((v,i)=>totals[k][i]+=v)
  })
 }
 totals.forEach(([n,d,e,w,m,o,u,c,h,s,r,l,x],k)=>{
  const pct=(a,b=n)=>b?(100*a/b).toFixed(1):'—'
  table+='|'+[mode,p.names[k],pct(d),pct(e,d),pct(w),pct(m),pct(o),pct(u),(c/1000).toFixed(2),s,pct(r,s),h/1000,pct(x)].join('|')+'|\n'
 })
}
fs.writeFileSync('results/offline.csv',csv)
fs.writeFileSync('results/summary.md',table)
