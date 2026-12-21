// macOS smoke test. Loads only local files, in a non-persistent WKWebView.
import AppKit
import WebKit
let app = NSApplication.shared
let config = WKWebViewConfiguration()
config.websiteDataStore = .nonPersistent()
let web = WKWebView(frame: NSRect(x:0,y:0,width:980,height:810),configuration:config)
let root = URL(fileURLWithPath: FileManager.default.currentDirectoryPath, isDirectory:true)
let scripts = ["""
const $ = id=>document.getElementById(id);
const check = (v,msg)=>{if(!v)throw Error(msg)};
for(let a=0;a<4;a++){
 $('arm').selectedIndex=a;$('arm').dispatchEvent(new Event('change'))
 for(let j=0;j<26;j++){
  $('draft').value='合成甲';$('need').value='0'
  if(j===2)$('challenge').click()
  if(j===5)$('axis').value='choice'
  $('next').click()
  if(j===5)check(JSON.parse($('trace').textContent)[5].need===null,'choice')
  if(j===2&&a===0)check(JSON.parse($('trace').textContent)[2].dx===null,'dispute')
  if(j<2||j>=14||a===3)check(!$('hint').textContent,'hint leak')
  if(a===2&&j>=2&&j<14)check($('hint').textContent.includes('示例'),'example')
  $('draft').value='合成乙';$('next').click()
 }
 check($('work').hidden&&!$('trace').textContent.includes('合成甲'),'privacy')
 $('reset').click();check($('trace').textContent==='[]'&&!$('prior').textContent,'reset')
}
return 'ok'
"""]
class Driver:NSObject, WKNavigationDelegate {
    var index=0
    func load(){
        let url=root.appendingPathComponent(["index.html","independent.html"][index])
        web.loadFileURL(url,allowingReadAccessTo:root.deletingLastPathComponent())
    }
    func webView(_ view:WKWebView,didFinish navigation:WKNavigation!){
        web.evaluateJavaScript("(()=>{"+scripts[index]+"})()"){ value,error in
            if let error=error {print(error);exit(1)}
            print(value ?? "empty")
            self.index+=1
            if self.index==1 {exit(0)}
            self.load()
        }
    }
}
let driver=Driver()
web.navigationDelegate=driver
driver.load()
DispatchQueue.main.asyncAfter(deadline:.now()+25){print("timeout");exit(1)}
app.run()
