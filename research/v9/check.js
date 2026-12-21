const a=require('node:assert/strict'),p=require('./core');
const rows=s=>[...s].map((fault,family)=>({family:String(family),fault}));
a.equal(p(rows('FI')).inferred,'');
a.equal(p(rows('IF'),'','','single').inferred,'A');
a.equal(p(rows('IIE')).inferred,'');
a.equal(p(rows('EE').map(x=>({...x,choice:true}))).inferred,'');
a.equal(p([...rows('I'),...rows('I')]).inferred,'');
a.equal(p(rows('II'),'','B').inferred,'A');
for(const c of ['F','I','E'])a.equal(p(rows(c+c)).inferred,c==='E'?'B':'A');
const bad=p(rows('II')).plan;
for(let i=0;i<=4;i++)console.log(i,p(rows('EE'),bad.slice(0,i)).plan);
let n=0;
for(let i=0;i<31;i++)for(const g of ['','A','B']){
 const prefix=(i+1).toString(2).slice(1).replaceAll('1','A').replaceAll('0','B');
 const {plan,loss}=p([],prefix,g);
 a(plan.startsWith(prefix)&&plan.length===4);
 const target=g==='A'?3:g==='B'?1:2;
 a.equal(loss,Math.max(0,prefix.split('A').length-1-target,prefix.split('B').length-1-(4-target)));
 n++;
}
console.log(n,'budget checks');
for(const d of [.3,.4,.5,.6]){
 const pairs=Math.ceil((2.802/d)**2);
 console.log(d,pairs,...[.8,.9].map(r=>Math.ceil(pairs/r**2)));
}
