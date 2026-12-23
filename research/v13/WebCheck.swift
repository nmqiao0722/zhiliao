import AppKit
import WebKit
let application=NSApplication.shared
let config=WKWebViewConfiguration()
config.websiteDataStore = .nonPersistent()
let web=WKWebView(frame:NSRect(x:0,y:0,width:1050,height:800),configuration:config)
let script="""
const e=k=>document.getElementById(k)
const check=(x,m)=>{if(!x)throw Error(m)}
let n=0
for(let model=0;model<e('model').length;model++)for(let mode=0;mode<6;mode++){
 e('method').selectedIndex=mode;e('model').selectedIndex=model;e('reset').click()
 for(let i=0;i<4;i++){
 e('draft').value='虚构文字';e('go').click()
 if(i===3){check(e('task').hidden&&!e('draft').value&&e('outputs').children.length===0,'finish');continue}
 e('goal').selectedIndex=1;e('go').click()
 check(e('outputs').children.length===(mode<3?2:1),'options')
 if(mode===0){
  const orig=e('outputs').firstChild.textContent
  const code=cards.find(c=>orig.startsWith(c[1]))[0]
  e('known').value=code;e('known').onchange()
  check(!cards.filter(c=>c[0]===code).some(c=>e('outputs').textContent.includes(c[1])),'already seen')
  e('limit').value='1';e('limit').onchange();check(e('outputs').children.length===1,'reduce')
  e('limit').value='2';e('limit').onchange()
 }
 e('outputs').firstChild.click();check(!e('revision').value,'autofill')
 e('edit').click();check(!e('outputs').children.length,'edit')
 e('goal').selectedIndex=2;e('go').click()
 e('skip').click();check(!e('outputs').textContent,'decline');e('revision').value='保持原意';e('go').click()
 check(!e('reflect').hidden,'reflect')
 e('go').click()
 check(e('support').hidden&&!e('revision').value,'reset')
 }
 n++
}
e('reset').click();e('draft').value='test';e('go').click()
e('goal').selectedIndex=3;e('go').click();check(!e('outputs').children.length&&e('example').hidden,'no data')
e('quit').click();check(e('task').hidden&&!e('draft').value,'exit')
return n+' WebKit flows passed'
"""
class Driver:NSObject,WKNavigationDelegate {
 func webView(_ view: WKWebView,didFinish navigation: WKNavigation!){
  web.callAsyncJavaScript(script,arguments:[:],in:nil,in:.page){ result in
    switch result {case .success(let value): print(value ?? "empty");exit(0)
    case .failure(let err):print(err);exit(1)}
  }
 }
}
let d=Driver()
web.navigationDelegate=d
let root=URL(fileURLWithPath:FileManager.default.currentDirectoryPath)
web.loadFileURL(root.appendingPathComponent("index.html"),allowingReadAccessTo:root)
DispatchQueue.main.asyncAfter(deadline:.now()+300){exit(2)}
application.run()
