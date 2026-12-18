'use strict';
const scene=document.getElementById('scene');
let selections=[];
const fields=[[6,7,8],[10,11],[4,5]];
const cues=['选择一条模拟回复','选择后续行动','回看首句，当时有何依据？'];
function clearRun(){
  selections=[];
  scene.innerHTML='<p>测验记录已清除</p><button id="again">重新开始</button>';
  document.getElementById('again').onclick=paint;
}
function paint(){
  const n=selections.length,t=Math.floor(n/3),stage=n%3,row=holdout[t];
  if(!row){
    const totals=fields.map((set,k)=>selections.filter((v,i)=>i%3===k&&v!==null&&v!==set.at(-1)).length);
    scene.innerHTML=`<h2>模拟回放结束</h2>预设可接受路径命中次数<br>初次回应 ${totals[0]}　后续行动 ${totals[1]}　理解 ${totals[2]}<p>跳过 ${selections.filter(v=>v===null).length} 次。这里仅检验分支与计数，不代表个人能力。</p>`;
    return;
  }
  const options=fields[stage].slice();
  // Shuffle independently of story text and of the training plan.
  for(let i=options.length-1;i>0;i--){
    const j=Math.floor(Math.random()*(i+1));
    [options[i],options[j]]=[options[j],options[i]];
  }
  const prior=stage?selections[t*3]:null;
  scene.innerHTML=`<small>情境 ${t+1} / ${holdout.length}　·　${row[1]}</small>
  <blockquote>${row[2]}</blockquote><p>角色目标　${row[3]}</p>
  ${stage===1?'<p>模拟回应　'+(row[prior]||'跳过')+'</p><blockquote>'+row[9]+'</blockquote>':''}
  <h2>${cues[stage]}</h2><div class="choices"></div>`;
  for(const v of [...options,null]){
    const btn=document.createElement('button');
    btn.textContent=v===null?'跳过此步':row[v];
    btn.onclick=()=>{selections.push(v);paint()};
    scene.querySelector('.choices').appendChild(btn);
  }
}
document.getElementById('erase').onclick=clearRun;
window.addEventListener('pagehide',clearRun);
paint();
