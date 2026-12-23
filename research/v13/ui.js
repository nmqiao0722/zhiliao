'use strict'
const $=id=>document.getElementById(id)
for(const k of ['05','15','g2'])if(models[k])$('model').add(new Option(({ '05':'Qwen 0.5B','15':'Qwen 1.5B',g2:'Gemma 2 2B'})[k],k))
let pos,step,scene,picked
const seq=[0,2,4,6]
function begin(n=0){
 pos=n;step=0;picked=null;scene=null;$('goal').disabled=false;$('known').value=''
 for(const k of ['draft','why','avoid','revision'])$(k).value=''
 for(const k of ['outputs','reflect','info','facts','selection','msg','who','label'])$(k).textContent=''
 for(const k of ['goalbox','support','reflect'])$(k).hidden=true
 $('goal').length=0;$('task').hidden=n>=4;$('done').textContent=n>=4?'练习已结束，本次输入已清空。':''
 if(n>=4)return
 const i=seq[n]
 $('who').textContent=scenes[i][0];$('msg').textContent=scenes[i][1]
 $('progress').textContent=n===3?'04　/　新情境 · 无辅助应用':('0'+(n+1)+'　/　独立首稿')
 $('go').textContent=n===3?'完成独立练习':'选择目标'
 $('goal').add(new Option('请选择，未匹配可自选不求助',''))
 for(const j of [i,i+1])$('goal').add(new Option(scenes[j][2],j))
 $('goal').add(new Option('其他目标，自主表达','other'))
}
function facts(){
 scene=scenes[$('goal').value]
 $('facts').textContent=scene?'明确输入　'+scene[1]+'。未知　'+scene[4]+'。不希望　'+scene[5]+'。补充限制只用于自查。':'其他目标没有对应模型输出。'
}
function choose(k,b){
 picked=k;step=2;$('reflect').hidden=true;$('go').textContent='核对表达';$('selection').textContent=k==='skip'?'本轮自主表达':'已选作参考，不自动填入'
 for(const el of $('outputs').children)el.setAttribute('aria-pressed',el===b)
}
function show(mode){
 $('outputs').textContent='';$('selection').textContent='';picked=null
 $('knownBox').hidden=mode!=='D'||!scene
 $('limitBox').hidden=!['C','D','E'].includes(mode)||!scene
 $('support').hidden=false;$('goal').disabled=true;$('example').hidden=!scene
 $('label').textContent='没有匹配的冻结材料'
 if(!scene)return
 const r=models[$('model').value][$('goal').value]
 const raw=['A','B','open'].includes(mode)
 $('label').textContent=raw?'冻结模型原文 · 对应预写草稿「'+scene[3]+'」，可能出错或截断，不分析现场输入':(mode==='E'?'固定卡片':'冻结排序 · 基于预写草稿「'+scene[3]+'」'+(mode==='D'?' · 排除限制并按功能去重':''))+'。点选一项或拒绝'
 let ids=raw?[]:r[mode]
 if(mode==='D'){
  const seen=new Set(scene[6]+$('known').value)
  ids=r.rank.filter(j=>{const k=cards[j][0];if(seen.has(k))return false;seen.add(k);return true})
 }
 ids=ids.slice(0,Number($('limit').value))
 const items=raw?[r[mode][0]||'无输出']:ids.map(j=>cards[j][1]+'　'+cards[j][2])
 items.forEach((s,j)=>{const b=document.createElement('button');b.textContent=s;b.onclick=()=>choose(raw?'raw':ids[j],b);$('outputs').append(b)})
}
function reflect(){
 const txt=$('revision').value.trim(),stop=$('avoid').value.trim()
 if(!scene)return '没有匹配的规则。由你决定是否调整。'
 if(stop&&txt.includes(stop))return '你标记的原句仍在文中，是否有意保留？也可能是在否定它。'
 if(txt.includes(scene[11]))return '命中了与目标可能相反的片段「'+scene[11]+'」。只核对这几个字，是否符合本意？'
 if(picked==='skip'||txt===scene[3]||txt.includes(scene[10]))return '没有触发额外提醒。规则不评定能力。'
 return '如果只补充「'+scene[9]+'」，会更贴近你的目标吗？不需要就保持原话。'
}
function revise(){
 $('goal').disabled=false;$('support').hidden=true;$('outputs').textContent='';$('reflect').hidden=true;$('revision').value='';step=1;$('go').textContent='查看本轮辅助';facts()
}
$('go').onclick=()=>{
 $('info').textContent=''
 if(!$('draft').value.trim())return $('info').textContent='请先写虚构首稿'
 if(pos===3||step===3){begin(pos+1);return}
 if(!step){$('goalbox').hidden=false;revise();return}
 if(step===1){
  if(!$('goal').value)return $('info').textContent='请选择目标'
  facts();show($('method').value.split('　')[0]);step=2;$('go').textContent='核对表达';return
 }
 if(picked===null||!$('revision').value.trim())return $('info').textContent='请选择参考或全都不用，再自主写下回复'
 $('reflect').textContent=reflect();$('reflect').hidden=false;step=3;$('go').textContent='进入下一情境'
}
$('goal').onchange=facts;$('skip').onclick=()=>{choose('skip');$('outputs').textContent='';$('knownBox').hidden=$('limitBox').hidden=true;$('reflect').hidden=true;step=2;$('go').textContent='核对表达'}
$('known').onchange=$('limit').onchange=()=>{show($('method').value.split('　')[0]);$('reflect').hidden=true;step=2;$('go').textContent='核对表达'}
$('example').onclick=()=>{show('A');$('reflect').hidden=true;step=2;$('go').textContent='核对表达'}
$('edit').onclick=revise
$('reset').onclick=$('method').onchange=$('model').onchange=()=>begin()
$('quit').onclick=()=>begin(4)
window.addEventListener('pagehide',()=>begin(4))
begin()
