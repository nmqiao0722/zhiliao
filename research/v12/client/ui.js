const el=id=>document.getElementById(id)
let arm,i,phase,trail,decisionRecord,clicks,shown
function reset(){arm=el('arm').value;i=0;trail=[];el('case').selectedIndex=0;document.querySelector('details').open=false;render()}
function render(){
 phase=0;decisionRecord=null;clicks=0;shown=[]
 for(const k of ['draft','reason','final'])el(k).value=''
 el('second').hidden=el('help').hidden=true;el('draft').disabled=false
 el('focus').selectedIndex=el('status').selectedIndex=0
 el('help').textContent=el('info').textContent=''
 el('trace').textContent=JSON.stringify(trail,null,1)
 el('work').hidden=i===12
 el('raw').hidden=i<12
 if(i===12)replay()
 else el('replay').textContent=''
 el('stage').textContent=arm+'　/　'+(i===12?'结束':(i<8?'独立首稿与练习':'无辅助换境')+'　'+(i+1)+' / 12')
 el('go').textContent='看下一句'
 el('controls').hidden=el('reflect').hidden=i>=8||arm==='N'
 el('title').textContent=i===12?'本轮结束':stories[i][0]
 el('goal').textContent=i===12?'没有生成能力分数。':'角色目标　'+stories[i][3]
 if(i===12)return
 el('first').textContent=stories[i][1];el('follow').textContent=stories[i][2]
 el('hint').hidden=arm==='A';el('example').hidden=arm==='B'
}
function choose(cue,manual=true){
 if(!phase||i>=8||arm==='N')return
 if(manual)clicks++
 const focus=el('focus').value,d=Coach.decide(arm,cue,trail,i,focus)
 decisionRecord={cue,focus,...d}
 if(d.level>0)shown.push(d.type)
 el('help').textContent=Coach.card(stories[i],d,focus)
 el('help').hidden=!el('help').textContent
 for(const k of Coach.cues)el(k).setAttribute('aria-pressed',k===cue)
}
for(const k of Coach.cues)el(k).onclick=()=>choose(k)
el('focus').onchange=()=>{if(decisionRecord)choose(decisionRecord.cue,false)}
el('go').onclick=()=>{
 if(!phase){
  if(!el('draft').value.trim()){el('info').textContent='请先写下虚构首稿';return}
  phase=1;el('info').textContent='';el('draft').disabled=true
  el('second').hidden=false;el('go').textContent='记录并继续'
  for(const k of Coach.cues)el(k).setAttribute('aria-pressed','false')
  return
 }
 if(!el('final').value.trim()&&decisionRecord?.cue!=='keep'){el('info').textContent='请回应新信息或选择保留';return}
 const independent=i>=8||arm==='N'
 trail.push({arm,id:i,...(decisionRecord||{focus:independent?null:el('focus').value,type:'none',level:0}),clicks,shown,status:independent?'skip':el('status').value})
 i++;render()
}
el('undo').onclick=()=>{if(trail.length){trail.at(-1).status='withdrawn';el('trace').textContent=JSON.stringify(trail,null,1);if(decisionRecord)choose(decisionRecord.cue,false)}}
el('save').onclick=()=>{const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(trail)],{type:'application/json'}));a.download='synthetic12.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)}
function replay(){
 if(i!==12)return
 const j=el('case').selectedIndex,s=stories[j],r=models[el('model').value][j]
 el('replay').textContent=[s[1],s[2],'目标 · '+s[3],'冻结草稿 · '+s[4],'直接生成 · '+r.A,'教练提示 · '+r.B,'猜测的帮助方式 · '+({A:'保留',B:'提示',C:'示范',D:'不确定'})[r.route]].join('\n')
}
stories.forEach(s=>el('case').add(new Option(s[0])))
el('case').onchange=el('model').onchange=replay
el('reset').onclick=()=>{reset();replay()}
window.addEventListener('pagehide',reset)
reset();replay()
