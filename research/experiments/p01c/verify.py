import json, subprocess, tempfile
from pathlib import Path
from bank import bank,ROOT
body=(ROOT/'page.in').read_text().replace('/*DATA*/[]',json.dumps(bank(),ensure_ascii=False).replace('<',r'\u003c'))
(ROOT/'lab.html').write_text(body)
host=(ROOT.parent/'p01a'/'verify.swift').read_text()
check="""
(()=>{
const click=id=>el(id).click();
function test(ok,key){if(!ok)throw Error(key)}
let count=0;
for(let i=0;i<data.length;i++)for(let d=0;d<3;d++)for(let m=0;m<6;m++){
 el('scene').selectedIndex=i;el('stage').selectedIndex=d;el('mode').selectedIndex=m;reset();
 test(!arrived&&state.text===draft.value&&draft.readOnly===(d!==2),'reset');
 test(el('use').disabled,'no premature insert');
 if(d===2){
   test(el('arrive').disabled,'D2');
   draft.value='嗯 '+draft.value;draft.oninput();
 }
 const text=draft.value; click('arrive');test(arrived&&draft.value===text,'preserve');
 test(el('use').disabled===(!r.valid&&m>=3),'withdraw');
 test(el('advice').textContent===(m===2?r.advice.replace(r.before,r.after):!r.valid&&m>=3?'旧建议已收起':r.advice),'refresh');
 test(el('mirror').hidden===(r.valid||m<4),'cue');
 if(!r.valid&&m>=4){
   test(document.querySelector('mark').className===(m===5&&d?'local':'whole'),'cue location');
   if(d)test(document.querySelector('mark').textContent===(m===5?r.before:text),'anchor');
   for(const action of ['ignore','confirm']){
    click(action);test(el('mirror').hidden&&draft.value===text,'review');click('undo');
    test(!el('mirror').hidden,'undo');
   }
   click('edit'); draft.value=text.replace(r.before,r.after);draft.oninput();
   test(!state.span,'invalidate');click('undo');test(draft.value===text,'undo edit');
 }
 count++;
}
test(!performance.getEntriesByType('resource').length,'external');
return count
})()
"""
host=host[:host.index('(()=>')]+check+host[host.index('"""',host.index('(()=>')):]
host=host.replace('256','864')
host=host[:host.index('            webView.evaluateJavaScript("el')]+'            self.width([375,768,900])\n'+host[host.index('        }\n    }\n    func width'):]
with tempfile.TemporaryDirectory() as folder:
    (Path(folder)/'prototype.html').write_text(body)
    (Path(folder)/'verify.swift').write_text(host)
    subprocess.run(['swift','verify.swift'],cwd=folder,check=True)
