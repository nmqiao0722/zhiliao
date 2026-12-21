const assert=require('node:assert/strict'),p=require('../algorithms/policy'),bank=require('../scenarios/bank')
assert.equal(bank.length,36)
for(const key of ['first','next','goal','id'])assert.equal(new Set(bank.map(s=>s[key])).size,36)
for(const s of bank)assert.equal(!!p.frozen(s,4),s.id.startsWith('train'))
const rows=[{id:'x',need:0},{id:'y',need:0}]
assert.equal(p.infer(rows),0)
for(const r of [[],rows.slice(1),[rows[0],rows[0]],rows.concat({id:'z',need:null}),rows.concat({id:'z',need:4})])assert.equal(p.infer(r),null)
for(let a of [null,0,1,2,3,4])for(let b of [null,0,1,2,3,4])for(let c of [null,0,1,2,3,4])for(let d of [null,0,1,2,3,4]){
 const done=[]
 for(let k=0;k<3;k++){
  for(const need of [a,b,c,d])done.push(p.decide('matched',[{id:1,need},{id:2,need}],done).level)
  assert.deepEqual(done.slice(-4).sort(),p.fixed.slice(k*4,k*4+4).sort())
 }
}
const gram=s=>new Set([...s].slice(3).map((_,i)=>s.slice(i,i+4)))
let shared=[]
for(const s of bank)for(const t of bank)if(s.id.startsWith('test')&&!t.id.startsWith('test')){
 const a=gram(s.first+s.next+s.goal),b=gram(t.first+t.next+t.goal+(t.example||''))
 for(const g of a)if(b.has(g))shared.push([g,s.id,t.id])
}
console.log('cross-test shared 4grams',shared)
console.log('checks passed')
assert.equal(shared.length,0)
for(const topic of new Set(bank.map(s=>s.topic))){
 const subset=bank.filter(s=>s.topic===topic)
 assert.equal(new Set(subset.map(s=>s.relation)).size,3)
}
const compare=(a,b)=>{
 const chars=s=>new Set([...s.first+s.next+s.goal])
 const A=chars(a),B=chars(b)
 return [...A].filter(x=>B.has(x)).length/new Set([...A,...B]).size
}
const pairs=bank.flatMap(a=>bank.filter(b=>a.id.split(/\d/)[0]!==b.id.split(/\d/)[0]).map(b=>[compare(a,b),a.id,b.id]))
console.log('maximum character Jaccard',pairs.sort((a,b)=>b[0]-a[0])[0])
for(const axis of ['choice','I','E']){
 const two=rows.map(x=>({...x,axis}))
 assert.equal(p.infer(two),axis==='choice'?null:0)
 assert.equal(p.infer([two[0],{...two[1],axis:'other'}]),null)
}
