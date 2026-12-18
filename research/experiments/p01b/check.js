(()=>{
const click=id=>el(id).click();
const check=(v,msg)=>{if(!v)throw Error(msg)};
let runs=0;
for (const [j,r] of data.entries()){
  index=j;
  for(let s=0;s<5;s++){
    el('source').selectedIndex=s;
    el('source').onchange();
    const risk=[!r.viable,replay[0][j]==='0',replay[1][j]==='0',true,false][s];
    for(let i=0;i<4;i++){
      click('reset');click('clear');buttons[i].click();click('insert');
      const t=el('draft');
      check(t.value===r.old,'initial');
      t.value+=' 手写测试'; t.oninput();
      click('arrive');
      const hidden=i>=2&&risk;
      check(el('insert').disabled===hidden,'availability');
      check(el('badge').textContent.includes('可能')===(risk && i%2===1),'reason');
      check(el('suggest').textContent===(hidden?'建议已收起，手写内容保留':r.old),'text');
      check(t.value===r.old+' 手写测试'&&!confirmed,'draft');
      click('refresh');check(el('suggest').textContent===r.fresh,'refresh');
      click('stop');check(el('finish').disabled&&el('insert').disabled,'stop');
      runs++;
    }
  }
}
click('clear');click('reset');
check(!performance.getEntriesByType('resource').length,'network');
return runs
})()
