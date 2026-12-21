'use strict'
const el=id=>document.getElementById(id)
const tasks=['dev','train','test'].flatMap(split=>bank.filter(s=>s.id.startsWith(split))).slice(10)
let i,part,historyRows,done,log,first,request,arm
const model=policy.frozen // replace with a synchronous (scene, level) => string offline adapter
function reset(){
 arm=el('arm').value
 i=part=0;historyRows=[];done=[];log=[];first='';request=false
 document.querySelector('details').open=false
 draw()
}
function panel(){
 el('summary').textContent='已展示训练机会 '+done.length+'/12　最近证据 '+(policy.infer(historyRows)??'暂缓判断')+'　等级仅为模拟编码'
 el('plot').textContent=done.map((n,j)=>String(j+1).padStart(2)+'  '+ '▰'.repeat(n)+' L'+n).join('\n')
 el('trace').textContent=JSON.stringify(log,null,2)
}
function draw(){
 const s=tasks[i],training=i>=2&&i<14
 el('draft').value=el('prior').textContent=el('hint').textContent=el('warn').textContent=''
 el('need').value='';el('axis').value='level'
 el('work').hidden=!s
 panel()
 el('stage').textContent=s?(i<2?'基线':training?'训练':i<20?'即时独立测验':'第 14 天独立测验 · 仅演示跳时')+'　'+(i+1)+' / '+tasks.length:'本轮结束'
 el('title').textContent=s?'第 '+(part+1)+' 轮':'已清空作答文本，可查看研究面板'
 if(!s)return
 el('goal').textContent=s.relation+'　/　你的角色目标 · '+s.goal
 el('msg').textContent=part?s.next:s.first
 el('prior').textContent=part?'你的首稿 · '+first:''
 el('prompt').textContent=part?'根据补充信息重新回应':'直接写下你的回应'
 el('coding').hidden=!!part||i>=14
 el('ask').disabled=request
 el('challenge').disabled=!historyRows.length||historyRows.at(-1).disputed
 el('hint').hidden=true
 if(part&&training){
  const d=log.at(-1)
  el('hint').hidden=d.level===0
  if(d.level)el('hint').textContent='冻结样例 L'+d.level+'　'+model(s,d.level)
 }
}
el('ask').onclick=()=>{request=true;el('ask').disabled=true}
el('challenge').onclick=()=>{
 const row=historyRows.at(-1)
 if(!row)return
 row.original=row.need;row.need=null;row.disputed=true;el('challenge').disabled=true;panel()
}
el('next').onclick=()=>{
 const s=tasks[i],text=el('draft').value.trim()
 if(!s||!text){el('warn').textContent='请先填写虚构回应';return}
 if(!part){
  first=text
  const row={id:s.id,arm,synthetic:true}
  if(i<14){
   const axis=el('axis').value, code=axis==='choice'?'':el('need').value
   Object.assign(row,{axis,need:code===''?null:Number(code),request})
   historyRows.push(row)
   if(i>=2){
    Object.assign(row,policy.decide(arm,historyRows,done))
    done.push(row.level)
   }
  }
  log.push(row);part=1
 }else{log.at(-1).complete=true;i++;part=0;first='';request=false}
 draw()
}
el('save').onclick=()=>{
 const a=document.createElement('a')
 a.href=URL.createObjectURL(new Blob([JSON.stringify(log)],{type:'application/json'}))
 a.download='synthetic-v10.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)
}
el('arm').onchange=el('reset').onclick=reset
window.addEventListener('pagehide',reset)
reset()
