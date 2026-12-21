import AppKit
import WebKit
let application=NSApplication.shared
let config=WKWebViewConfiguration()
config.websiteDataStore = .nonPersistent()
let web=WKWebView(frame:NSRect(x:0,y:0,width:1050,height:800),configuration:config)
let script="""
const e=k=>document.getElementById(k)
async function wait(){
 for(let t=0;t<3000;t++){
  await new Promise(r=>setTimeout(r,15))
  if(e('error').textContent) throw Error(e('error').textContent)
  if(!lock&&now)return
 }
 throw Error('timeout')
}
async function tap(k){e(k).click();await wait()}
await wait()
let result=[]
for(const arm of ['fixed','state']){
 e('arm').value=arm;await tap('reset')
 for(let i=0;i<24;i++){
  if(now.index!==i)throw Error('index '+i)
  e('a').value='虚构答复甲'
  await tap('go')
  if(!e('msg').textContent)throw Error('missing turn')
  e('b').value='虚构答复乙'
  if(i===3)e('wish').value=0
  await tap('go')
  if(i>=2&&i<14){
   if(!e('why').textContent.includes('Qwen'))throw Error('model')
   if(i===2)await tap('challenge')
   await tap('go')
  }else if(e('hint').textContent)throw Error('independent leak')
 }
 const z=await api('log')
 if(!now.done||z.samples.length!==24||z.offers.length!==12||!z.history[2].disputed||z.samples[3].shown!==0||JSON.stringify(z).includes('虚构答复'))throw Error('journal')
 result.push([arm,z.offers.join(''),z.history.length])
}
await tap('reset')
if((await api('log')).history.length!==0) throw Error('reset')
return JSON.stringify(result)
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
web.load(URLRequest(url:URL(string:"http://127.0.0.1:18762/")!))
DispatchQueue.main.asyncAfter(deadline:.now()+300){exit(2)}
application.run()
