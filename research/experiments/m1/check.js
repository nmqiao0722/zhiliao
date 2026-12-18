'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs');
const m=require('./engine.js'),dev=require('./dev.js'),hold=require('./holdout.js');
const profile=c=>m.profile(dev.slice(0,4),c);
const a=profile([2,0,2,1]),b=profile([0,3,3,0]),u=profile([7,5,7,4]);
for(const row of dev){
  const [one,two,mis,stuck,choice,unknown,noChange,abstain]=m.labels.map((_,i)=>m.assess(row,i));
  assert(one.E&&two.E&&one.reply!==two.reply);
  assert.equal(new Set([mis,stuck,choice,unknown].map(o=>o.reply)).size,1);
  assert.deepEqual([mis.U,mis.E,stuck.U,stuck.E,choice.E,unknown.U,noChange.A,abstain.E],
    [false,null,true,false,null,null,false,null]);
  assert.equal(one.I,row[12]?true:null);
  assert.throws(()=>m.assess(row,9));
}
assert.equal(a.focus,'A');assert.equal(b.focus,'B');assert.equal(u.focus,null);
for(const codes of [[2,0,0,0],[3,3,2,1],[4,4,0,0],[2,2,2,2],[6,6,6,6]])assert.equal(profile(codes).focus,null);
const seq=(p,x,y)=>m.block(p,1,x,y).sequence;
assert.equal(seq('dynamic',a,b),'ABAB');
assert.equal(seq('dynamic',u,b),'BBAB');
assert.equal(seq('static',a,b),'AABA');
assert.equal(seq('dynamic',b,u),'ABAB');
assert.equal(seq('balanced',a,b),'ABAB');
assert.equal(seq('random',a,b),seq('random',b,a));
const totals={};
for(let seed=0;seed<100;seed++)for(const phase of [0,1]){
  const donor=m.block('dynamic',phase,a,a,seed);
  const copy=m.block('yoked',phase,b,b,seed,donor);
  assert.deepEqual(m.schedule(donor),m.schedule(copy));
  assert.throws(()=>m.block('yoked',phase,b,b,seed,donor));
  for(const strategy of Object.keys(m.policies)){
    const plan=strategy==='yoked'?copy:m.block(strategy,phase,b,b,seed);
    const items=m.schedule(plan);
    assert.equal(items.length,4);
    assert.equal(items.reduce((s,x)=>s+x.seconds,0),240);
    assert.equal(items.reduce((s,x)=>s+x.attempts,0),4);
    assert(items.every(x=>x.card.length===3&&x.card.every(Boolean)));
    totals[strategy]=(totals[strategy]||0)+1;
  }
}
const plan=m.block('dynamic',0,a,a);
for(const invalid of [null,{...plan},m.block('static',0,b,b),m.block('dynamic',1,b,b),m.block('dynamic',0,b,b,99)])
  assert.throws(()=>m.block('yoked',0,b,b,18,invalid));
console.log('budget blocks',totals);
const counts={A:0,B:0,abstain:0};
for(let x=0;x<4096;x++){
  const c=[0,1,2,3].map(j=>(x>>(3*j))&7);
  const p=profile(c);
  counts[p.focus||'abstain']++;
  if(p.focus)assert(p.a.length+p.b.length>=2);
}
console.log('all code vectors, not prevalence',counts);
for(const error of [0,1,2]){
  const c=[3,3,0,0];
  for(let i=0;i<error;i++)c[i]=2;
  const p=profile(c);
  console.log('swapped causes',error,'B cards',seq('dynamic',p,p).split('B').length-1);
  assert.equal(seq('dynamic',p,p).split('B').length-1,3-error);
}
function clean(s){return s.replace(/[\p{P}\s]/gu,'')}
const texts=rows=>rows.flatMap(r=>r.slice(2,12).map(clean));
for(const rows of [dev,hold]){
  assert.equal(new Set(rows.map(r=>r[1])).size,8);
  assert(rows.every(r=>r.length===13&&new Set(r.slice(6,9)).size===3));
}
const held=new Set(texts(hold));
assert(!texts(dev).some(t=>held.has(t)));
assert(!dev.some(d=>hold.some(h=>d[0]===h[0])));
const grams=rows=>new Set(texts(rows).flatMap(t=>Array.from({length:Math.max(0,t.length-5)},(_,i)=>t.slice(i,i+6))));
const g=grams(hold);
const overlap=[...grams(dev)].filter(s=>g.has(s));
console.log('shared 6-grams',overlap);
assert.equal(overlap.length,0);
const read=f=>fs.readFileSync(__dirname+'/'+f,'utf8');
const lab=['index.html','engine.js','dev.js','lab.js'].map(read).join('');
const exam=['independent.html','holdout.js','independent.js'].map(read).join('');
assert(!/holdout|independent\.js/.test(lab));
assert(!/engine\.js|dev\.js|lab\.js/.test(exam));
assert(!/localStorage|sessionStorage|fetch\(|XMLHttpRequest|sendBeacon|indexedDB|document\.cookie|WebSocket|https?:/.test(lab+exam));
for (const t of texts(hold))if(t.length>=6)assert(!clean(lab).includes(t));
for(const key of ['我','你','不','就','那','吗','？',' ']){
  const hit=hold.map(r=>r.slice(6,9).map(t=>t.includes(key)));
  console.log(key,'ok/16',hit.filter(x=>x[0]).length+hit.filter(x=>x[1]).length,'off/8',hit.filter(x=>x[2]).length);
}
for(const f of ['short','long']){
  const hits=hold.filter(r=>{
    const len=r.slice(6,9).map(t=>clean(t).length);
    return len[2]===(f==='short'?Math.min(...len):Math.max(...len));
  }).length;
  console.log('off-target tied or unique '+f,hits,'/8');
}
console.log('synthetic checks passed');
