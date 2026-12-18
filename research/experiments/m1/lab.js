'use strict';
const el=id=>document.getElementById(id);
const presets=[[0,1,6,4,3,3,0,1],[2,2,0,1,3,3,0,1],[5,7,5,7,7,5,7,5],[3,3,0,1,0,3,3,1]];
const donor=[2,0,1,2,2,0,1,2];
let codes=[],item=0,step=0,logs=[];
el('policy').innerHTML=Object.entries(M1.policies).map(([k,v])=>'<option value="'+k+'">'+v+'</option>').join('');
el('policy').value='dynamic';
function reset(){
  codes=presets[el('preset').selectedIndex].slice();
  item=step=0;
  render();
}
function erase(){
  codes=[];logs=[];item=step=0;
  el('broken').checked=false;el('disconnect').hidden=true;
  el('policy').value='dynamic';el('preset').selectedIndex=0;
  el('journal').textContent='';
  el('panel').innerHTML='<section>本页状态与日志已清空。独立测验需在其页面单独清除。 <button id="restart">重新载入合成案例</button></section>';
  el('restart').onclick=reset;
}
function buttons(n,active,kind,labels){
  return Array.from({length:n},(_,i)=>'<button data-'+kind+'="'+i+'" aria-pressed="'+(active===i)+'">'+labels[i]+'</button>').join(' ');
}
function profile(c,t){return M1.profile(dev.slice(t*4,t*4+4),c.slice(t*4,t*4+4))}
function render(){
  if(!codes.length)return;
  const policy=el('policy').value, seed=18;
  const base=profile(codes,0),recent=profile(codes,1);
  el('disconnect').hidden=policy!=='yoked';
  if(policy==='yoked'&&el('broken').checked){
    logs=[{synthetic:true,version:'0.1',policy,reason:'配对中断',opportunities:0}];
    el('journal').textContent=JSON.stringify(logs,null,2);
    el('panel').innerHTML='<section>配对计划缺失，已暂停。未发卡，也不会暗中改成均衡组。取消勾选可重新模拟。</section>';
    return;
  }
  const plans=[0,1].map(t=>{
    const source=policy==='yoked'?M1.block('dynamic',t,profile(donor,0),profile(donor,1),seed):null;
    return M1.block(policy,t,base,recent,seed,source);
  });
  logs=plans.map((plan,t)=>({synthetic:true,version:'0.1',...plan,
    schedule:M1.schedule(plan).map(({key,task})=>({key,task})),
    codes:codes.slice(t*4,t*4+4),evidence:t?recent:base,plannedSeconds:240,opportunities:4}));
  el('journal').textContent=JSON.stringify(logs,null,2);
  const row=dev[item],o=M1.assess(row,codes[item]);
  const schedule=plans.flatMap(M1.schedule),card=schedule[step],practice=dev[step];
  const fact=i=>i===null?'未判':i?'符合':'偏离';
  el('panel').innerHTML=`
    <section><div class="row"><h2>01　核查作答证据</h2><small>前四题为基线，后四题为新表现</small></div>
    ${buttons(8,item,'item',dev.map(d=>d[0]))}
    <blockquote>${row[2]}</blockquote><p>情境目标　${row[3]}</p>
    <label>切换或纠正合成证据　<select id="trace">${M1.labels.map((label,i)=>'<option '+(i===codes[item]?'selected':'')+'>'+label+'</option>').join('')}</select></label>
    <article>合成依据　${o.evidence}<br>理解记录　${o.reading}<br>表面回复　<strong>${o.reply}</strong><br>对方补充　${row[9]}<br>后续回应　${o.next}</article>
    <p>理解 U · ${fact(o.U)}　意图 I · ${fact(o.I)}　表达 E · ${fact(o.E)}　调整 A · ${fact(o.A)}　约束 R · ${fact(o.R)}</p>
    <button id="abstain">拒绝判断此题</button>　<button id="restore">恢复本题预设</button></section>
    <h2>02　按段查看训练计划</h2>
    <div class="grid">${plans.map((p,i)=>{
      const e=i?recent:base;
      const names=arr=>arr.map(j=>dev[4*i+j][0]).join('、')||'无';
      return `<section><small>${i?'新表现后':'基线后'} · ${M1.policies[policy]}</small>
      <h2>${[...p.sequence].join('　')}</h2>${p.reason}
      <p>A 理解线索　${names(e.a)}（可判 ${e.nA}）<br>B 表达线索　${names(e.b)}（可判 ${e.nB}）</p>
      ${policy==='yoked'?'按模拟同伴计划给卡，不按本人的线索调整。':''}</section>`;
    }).join('')}</div>
    <section><h2>03　逐张检查练习卡</h2>
    ${buttons(8,step,'step',schedule.map((s,i)=>(i+1)+' · '+s.key))}
    <article><small>${practice[1]}　/　${card.card[0]}</small><blockquote>${practice[2]}</blockquote>
    目标　${practice[3]}<br>练习　${card.card[1]}<br>自查　${card.card[2]}</article>
    <details><summary>查看两种可接受表达</summary>${practice[6]}<br>${practice[7]}</details></section>`;
  el('trace').onchange=e=>{codes[item]=e.target.selectedIndex;render()};
  el('abstain').onclick=()=>{codes[item]=7;render()};
  el('restore').onclick=()=>{codes[item]=presets[el('preset').selectedIndex][item];render()};
  document.querySelectorAll('[data-item]').forEach(b=>b.onclick=()=>{item=+b.dataset.item;render()});
  document.querySelectorAll('[data-step]').forEach(b=>b.onclick=()=>{step=+b.dataset.step;render()});
}
el('broken').onchange=render;
el('erase').onclick=erase;
el('policy').onchange=render;
el('preset').onchange=reset;
window.addEventListener('pagehide',erase);
reset();
