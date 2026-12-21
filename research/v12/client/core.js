'use strict'
const Coach=(()=>{
 const cues=['keep','hint','example','unknown']
 function decide(mode,cue,trail,id,focus='intent'){
  if(!['A','B','C','N'].includes(mode)||!cues.includes(cue))throw Error('condition')
  // Consent always precedes adaptation. Keep uncertainty distinct from a refusal.
  if(mode==='N'||cue==='keep')return {type:'none',level:0}
  if(cue==='unknown')return {type:'ask',level:0}
  if(mode==='A')return cue==='example'?{type:'example',level:3}:{type:'ask',level:0}
  if(mode==='B')return {type:'prompt',level:1}
  if(cue==='example')return {type:'example',level:3}
  const seen=new Set([id]),e=[]
  for(const t of [...trail].reverse()){
   if(t.focus!==focus||seen.has(t.id))continue
   seen.add(t.id)
   if(!['stuck','ready'].includes(t.status))break
   e.push(t.status)
   if(e.length===2)break
  }
  const expand=e.length===2&&e.every(x=>x==='stuck')
  return {type:expand?'structure':'prompt',level:expand?2:1}
 }
 function card(s,decision,focus){
  return {none:'',ask:'保留原稿、看提示，还是看示范？暂时不决定也可以。',example:s[7],
   prompt:focus==='intent'?s[6]:s[8],
   structure:s[5]+'。先想想「'+(focus==='intent'?s[6]:s[8])+'」，再用自己的话表达。'}[decision.type]
 }
 return {decide,card,cues}
})()
if(typeof module!=='undefined')module.exports=Coach
