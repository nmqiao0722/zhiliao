const fs=require('fs'),assert=require('node:assert/strict')
const {decide,card,cues}=require('./client/core.js'),stories=require('./scenes.json')
const results={}
const order={A:'none',B:'prompt',C:'example',D:'ask'}
for(const size of ['05','15']){
 const rows=require('./results/qwen'+size+'.json')
 assert.equal(rows.length,stories.length)
 const pred=rows.map(r=>order[r.route]),echo=(r,k)=>r[k].includes('我的草稿')||r[k].includes('我的目标')
 results[size]={routes:Object.values(order).map(v=>pred.filter(x=>x===v).length),
  echoA:rows.filter(r=>echo(r,'A')).length,echoB:rows.filter(r=>echo(r,'B')).length,
  qB:rows.filter(r=>/[?？]/.test(r.B)).length,cutB:rows.filter(r=>r.Bstop==='length').length}
}
const logs=[]
for(const [id,s] of stories.entries()){
 for(const cue of cues)for(const history of ['empty','ready','stuck','conflict','same','excluded','other']){
  const h=history==='empty'?[]:[1,2].map(k=>({id:history==='same'?99:90+k,focus:history==='other'?'boundary':'intent',
   status:history==='ready'||(history==='conflict'&&k===2)?'ready':history==='excluded'&&k===2?'withdrawn':'stuck'}))
  const c=decide('C',cue,h,id),simple=decide('C',cue,[],id)
  const expected={keep:'none',unknown:'ask',example:'example',hint:history==='stuck'?'structure':'prompt'}[cue]
  assert.equal(c.type,expected)
  for(const arm of ['N','A','B','C']){
   const d=decide(arm,cue,h,id)
   if(arm==='N'||cue==='keep')assert.equal(d.level,0)
   if(cue!=='example')assert.notEqual(d.type,'example')
   if(d.type!=='example')assert(!card(s,d,'intent').includes(s[7]))
  }
  logs.push({id,history,cue,type:c.type,changed:c.type!==simple.type})
 }
}
const changed=logs.filter(x=>x.changed).length
console.log(results,logs.length,changed)
for(const size of ['05','15']){
 const cues=require('./results/cue'+size+'.json')
 const matrix='ABC'.split('').map(y=>'ABCD'.split('').map(h=>cues.filter(([i,a,b])=>a===y&&b===h).length))
 const correct=cues.filter(([i,y,h])=>y===h).length
 assert.equal(new Set(cues.map(([i,y])=>i+y)).size,36)
 results[size].matrix=matrix;results[size].correct=correct
 console.log(size,matrix,correct)
}
for(const size of ['05','15']){
 const base=require('./results/cue'+size+'.json'),perturb=require('./results/perturb'+size+'.json')
 for(const key of ['words','order']){
  const subset=perturb.filter(x=>x[3]===key)
  assert.equal(subset.length,36)
  const hit=subset.filter(([i,y,p])=>p===y).length
  const flip=subset.filter(([i,y,p])=>p!==base.find(x=>x[0]===i&&x[1]===y)[2]).length
  const over=subset.filter(([i,y,p])=>y==='A'&&['B','C'].includes(p)).length
  results[size][key]={hit,flip,over}
  console.log(size,key,hit,flip,over)
 }
}
fs.writeFileSync('results/counts.json',JSON.stringify({results,n:logs.length,changed},null,2)+'\n')
