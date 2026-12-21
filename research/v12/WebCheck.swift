import AppKit
import WebKit
let application=NSApplication.shared
let config=WKWebViewConfiguration()
config.websiteDataStore = .nonPersistent()
let web=WKWebView(frame:NSRect(x:0,y:0,width:1050,height:800),configuration:config)
let script="""
const e=k=>document.getElementById(k)
const check=(ok,msg)=>{if(!ok)throw Error(msg)}
for(const mode of ['A','B','C','N']){
 e('arm').value=mode;e('reset').click()
 for(let n=0;n<12;n++){
  check(e('raw').hidden&&!e('replay').textContent,'leak')
  e('draft').value='fiction';e('go').click()
  check(!e('second').hidden,'follow')
  const solo=n>=8||mode==='N'
  check(e('controls').hidden===solo,'transfer')
  if(!solo){
   e('status').value='stuck'
   e('unknown').click();check(!e('help').hidden,'clarify')
   const id=mode==='A'?'example':'hint'
   e(id).click();check(e('help').textContent.length>0,'help')
   if(mode==='C'&&n===2){
    check(e('help').textContent.includes('先想想'),'expand')
    e('undo').click();check(!e('help').textContent.includes('先想想'),'restore')
   }
   e('keep').click();check(e('help').hidden&&!e('help').textContent,'override')
  }
  e('final').value='fiction';e('go').click()
 }
 const log=JSON.parse(e('trace').textContent)
 check(log.slice(8).every(r=>r.shown.length===0),'later')
 if(mode==='A')check(log[0].shown.includes('example')&&log[0].type==='none','exposure')
 check(e('work').hidden&&!e('raw').hidden&&e('replay').textContent.includes('冻结草稿'),'replay')
 check(JSON.parse(e('trace').textContent).length===12&&!e('trace').textContent.includes('fiction'),'privacy')
}
e('reset').click();check(e('trace').textContent==='[]','reset')
return 'WebKit 4 x 12 OK'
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
