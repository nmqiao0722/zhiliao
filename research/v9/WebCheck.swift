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
const choose=(id,i)=>{const e=$(id);e.selectedIndex=i;e.dispatchEvent(new Event('change'))};
const plans=()=>JSON.parse($('journal').textContent).map(x=>x.sequence).join('/');
check(plans9()==='AAAB','start');
function plans9(){return JSON.parse($('trace').textContent).plan}
$('use').click();$('use').click();
choose('m0',3);check($('why').textContent.includes('暂缓'),'conflict');
choose('m1',3);check(plans9()==='AABB','restore');
choose('goal',1);check(plans9()==='AAAB','agency');
for(let i=0;i<4;i++){$('draft').value='虚构文本';$('advance').click()}
check($('last').textContent.includes('虚构文本')&&!$('trace').textContent.includes('虚构文本'),'open');
$('reset').click();check(!$('draft').value&&!$('last').textContent&&!$('trace').textContent,'clear');
return 'ok'
"""]
class Driver:NSObject, WKNavigationDelegate {
    var index=0
    func load(){
        let url=root.appendingPathComponent(["index.html","independent.html"][index])
        web.loadFileURL(url,allowingReadAccessTo:root)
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
