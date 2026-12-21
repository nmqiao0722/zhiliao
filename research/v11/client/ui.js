const $=id=>document.getElementById(id)
let now,step,chart,lock=false
async function api(op,more={}){
 const res=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({op,...more})})
 if(!res.ok)throw Error('检查输入及进度，勿输入模型控制符。服务异常请看终端。')
 return res.json()
}
async function busy(action){
 if(lock)return
 lock=true;$('error').textContent=''
 try{await action()}catch(e){$('error').textContent=e.message}finally{lock=false}
}
const names={A:'事实误读线索',B:'表达受阻线索',C:'主动选择',D:'可接受表达',E:'信息不足','?':'暂缓'}
async function draw(){
 now=await api('status');step=0
 const log=await api('log')
 $('log').textContent=JSON.stringify(log,null,2)
 $('arm').value=log.arm
 $('bar').value=now.done?24:now.index
 $('work').hidden=now.done
 for(const id of ['a','b','n','revision'])$(id).value=''
 for(const id of ['evidence','why','hint','msg','first','goal','who'])$(id).textContent=''
 $('state').textContent=$('arm').selectedOptions[0].textContent+'　/　'+(now.done?'演练结束 · 24 题':now.stage+'　'+(now.index+1)+' / 24')
 if(now.done)return
 $('who').textContent=now.family
 $('goal').textContent='角色目标　'+now.goal
 $('first').textContent=now.first
 $('go').textContent='查看对方补充'
 $('train').hidden=now.index>=14
 $('correct').selectedIndex=$('choice').selectedIndex=$('wish').selectedIndex=0
 $('example').hidden=now.index>=14
 $('a').disabled=$('b').disabled=$('challenge').disabled=false
 $('second').hidden=$('result').hidden=true
}
$('example').onclick=()=>{if(step===0)$('a').value='你是想问我怎么安排吗';else $('b').value='我想先说清我的想法，咱们再商量'}
$('go').onclick=()=>busy(async()=>{
 if(step===2)return draw()
 if(!$('a').value.trim()||(step&&!$('b').value.trim()))throw Error('请先填写回应')
 if(!step){
  $('msg').textContent=(await api('next',{i:now.index})).next
  $('second').hidden=false;$('a').disabled=true;step=1
  $('go').textContent=now.index<14?'提交并分析':'提交独立作答'
  return
 }
 $('go').textContent=now.index<14?'本机分析中…':'记录中…'
 const r=await api('submit',{i:now.index,...Object.fromEntries(['a','b','n','choice','wish'].map(k=>[k,$(k).value])),wish:Number($('wish').value)})
 if(!r.evidence||now.index<2)return draw()
 const e=r.evidence
 $('b').disabled=true;$('train').hidden=$('example').hidden=true
 $('result').hidden=false
 $('why').textContent='Qwen 本地推理 · '+names[e.model]+' '+Math.round(100*e.confidence)+'%　采用：'+names[e.code]
 $('evidence').textContent=r.row.reason+'。规则线索（1首轮、2续轮、3说明） '+Object.entries(e.marks).filter(([k,v])=>v.length).map(([k,v])=>k+v.join('/')).join(' · ')
 $('hint').textContent=('offer'in r.row?'本次提议 L'+r.row.offer+'　'+(r.card||'未展示帮助'):'基线无帮助')
 $('revision').hidden=now.index<2
 step=2;$('go').textContent='下一题'
 $('log').textContent=JSON.stringify(await api('log'),null,2)
})
$('reset').onclick=()=>busy(async()=>{await api('reset',{arm:$('arm').value});await draw()})
$('challenge').onclick=()=>busy(async()=>{await api('challenge',{code:$('correct').value});$('challenge').disabled=true;$('why').textContent='已更正，后续重新估计。已用配额不回填。';$('log').textContent=JSON.stringify(await api('log'),null,2)})
function show(){
 $('chart').replaceChildren()
 const p=document.createElement('p');p.textContent='低噪声合成回放 · 等级命中率，非学习效果';$('chart').append(p)
 for(const r of chart.filter(x=>x[0]===$('world').value&&x[1]===.05)){
  const row=document.createElement('div'),m=document.createElement('meter')
  m.max=100;m.value=+r[4];row.append(r[2].padEnd(14),m,r[4]+'%');$('chart').append(row)
 }
}
$('world').onchange=show
function save(x,name){
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(x)],{type:'application/json'}));a.download=name+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
$('save').onclick=async()=>save(await api('log'),'synthetic')
$('compare').onclick=()=>save(chart,'policy-comparison')
busy(async()=>{chart=await api('chart');for(const w of new Set(chart.map(x=>x[0])))$('world').add(new Option(w,w));show();await draw()})
