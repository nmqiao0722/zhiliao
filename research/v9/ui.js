'use strict';
const $=id=>document.getElementById(id);
const stories=[
 ['改期','周六下午我得陪家里人去医院','对方希望改到周日，你周日只有晚上有空','晚上我得赶车'],
 ['借书','那本书你看完了吗','对方想查目录，你还没读完，愿意帮忙','拍目录就好，正文不用发'],
 ['合影','这张我们俩拍得挺好','对方只愿私下留存，你想分享旅行见闻','也别在动态里提到我'],
 ['合租','最近客厅晚上挺热闹的','室友需要早睡，你想保留和朋友聚会的机会','周五我也要早起']
];
const codes=['?','F','I','E','自主改选','符合'];
const names=['理解','表达'];
let done='',step=0,edits=0;
stories.forEach(([family],i)=>{
 $('story').add(new Option(family));
 const s=document.createElement('select');s.id='m'+i;
 codes.forEach(c=>s.add(new Option(c,c)));
 const label=document.createElement('label');label.append(family+' ',s);
 $('marks').append(label,' ');
 s.onchange=change;
});
function change(){edits++;render()}
function show(){
 const [,msg,context,next]=stories[$('story').selectedIndex];
 $('prompt').textContent=[msg+'。写一条回应。',msg+'。只写已经明确的事实。',msg+'。可能是什么意思？还缺什么证据？',context+'。请独立重写，允许改变目标。','对方补充说“'+next+'”。你会怎样接？','你是否主动改变了目标？也可以不说明。'][step];
 $('draft').value='';
 $('advance').textContent=step===5?'结束并清空回应':'进入下一步';
}
$('advance').onclick=()=>{
 $('last').textContent=step===3?'上一轮模拟回复　'+$('draft').value:'';
 step=(step+1)%6;show()
};
$('story').onchange=()=>{step=0;$('last').textContent='';show()};
function render(){
 const rows=stories.map(([family],i)=>({family,fault:$('m'+i).value}));
 const p=allocate(rows,done,$('goal').value);
 $('why').textContent='系统建议　'+({A:'理解',B:'表达'}[p.inferred]||'暂缓')+'　当前依据　'+p.source;
 $('plan').textContent=[...p.plan].map((x,i)=>(i<done.length?'✓ ':'')+names[+(x==='B')]).join('　');
 $('card').textContent=done.length===4?'已用完本轮预算':(p.plan[done.length]==='A'?'练习：写下对方原话支持的事实，指出一个尚不能确定的推断。':'练习：用自己的话说明能做到的事，并给对方保留拒绝的空间。');
 $('use').disabled=done.length===4;
 $('use').onclick=()=>{if(done.length<4){done+=p.plan[done.length];render()}};
 $('trace').textContent=JSON.stringify({synthetic:true,...p,done,edits},null,2)
}
function init(demo){
 done='';edits=0;step=0;
 stories.forEach((_,i)=>$('m'+i).value=demo&&i<2?'I':'?');
 $('goal').value='';$('story').selectedIndex=0;$('last').textContent='';show();render();
 if(!demo)$('trace').textContent='';
}
$('goal').onchange=change;$('reset').onclick=()=>init(false);$('again').onclick=()=>init(true);
window.onpagehide=()=>init(false);init(true)
