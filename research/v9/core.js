'use strict';
// Synthetic assessor codes. F = fact, I = inference, E = expression after context.
function allocate(rows,done='',goal='',mode='confirm'){
 if(!/^[AB]{0,4}$/.test(done)||!['','A','B'].includes(goal))throw Error('input');
 const count={F:new Set(),I:new Set(),E:new Set()};
 for(const {family,fault,choice} of rows){
   if(!family||!Object.hasOwn(count,fault)||choice)continue;
   count[fault].add(family);
 }
 const evidence=Object.fromEntries(Object.entries(count).map(([k,v])=>[k,v.size]));
 const {F,I,E}=evidence;
 const a=Math.max(F,I),b=E,threshold=mode==='single'?1:2;
 const inferred=a>=threshold&&!b?'A':b>=threshold&&!a?'B':'';
 const focus=goal||inferred;
 const target=focus==='A'?3:focus==='B'?1:2;
 let plan=done;
 while(plan.length<4){
   const need=target-plan.split('A').length+1;
   plan+=need*2>=4-plan.length?'A':'B';
 }
 return {evidence,inferred,plan,source:goal?'本人选择':inferred?'一致证据':'暂缓判断，均衡练习',loss:Math.abs(plan.split('A').length-1-target)};
}
if(typeof module!=='undefined')module.exports=allocate;
