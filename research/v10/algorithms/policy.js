const policy=(()=>{
 const fixed=[4,3,2,1,3,2,1,0,2,1,0,0]
 const names=['full','low','random','fixed','recent','confidence','self','joint','matched','alone']
 // Newest independent observation per event. Null = no scorable evidence.
 function infer(rows,fast=false){
  const valid=[...new Map(rows.map(r=>[r.id,r])).values()].slice(-3)
  const last=valid.slice(fast?-1:-2)
  if(last.length<(fast?1:2)||!last.every(x=>x.axis===last[0].axis&&x.axis!=='choice'&&Number.isInteger(x.need)&&x.need>=0&&x.need<=4&&x.need===last[0].need))return null
  return last[0].need
 }
 function decide(name,rows,done,wish=2,u=.5){
  const t=done.length, dx=infer(rows,name==='recent'),base=fixed[t]
  if(!names.includes(name)||base===undefined)throw Error('policy or budget')
  let target=dx??base
  let level={full:4,low:1,random:Math.floor(u*5),fixed:base,recent:target,confidence:target,self:wish,joint:Math.round((target+wish)/2),alone:0}[name]
  if(name==='matched'){
   const start=t-t%4, left=fixed.slice(start,start+4)
   for(const x of done.slice(start)){
    const j=left.indexOf(x)
    if(j<0)throw Error('quota')
    left.splice(j,1)
   }
   level=dx===null?left[0]:left.sort((a,b)=>Math.abs(a-dx)-Math.abs(b-dx))[0]
  }
  return {level,dx,base}
 }
 function frozen(s,n){
  if(!s.example||!n)return ''
  return ['', '你希望对方明白什么？哪些还不能确定？','留意自己的目标，别替对方决定。','回应对方说的事 → 表达「'+s.goal+'」→ 给对方选择空间。','示例「'+s.example+'」\n理由 · 贴合角色目标「'+s.goal+'」，也可以换一种说法。'][n]
 }
 return {fixed,names,infer,decide,frozen}
})()
if(typeof module!=='undefined')module.exports=policy
