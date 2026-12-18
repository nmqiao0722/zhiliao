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
check(plans()==='ABAB/BBAB','startup');
choose('policy',2);check(plans()==='ABAB/ABAB','static');
choose('policy',3);choose('preset',1);check(plans()==='AABA/ABAB','reversal');
$('abstain').click();check(plans().startsWith('ABAB'),'abstain');
$('restore').click();check(plans().startsWith('AABA'),'restore');
choose('trace',3);check(plans().startsWith('ABAB'),'correct');
choose('preset',3);choose('policy',4);check(plans()==='AABA/AABA','pair');
$('broken').click();check(!document.querySelector('[data-step]')&&logs[0].opportunities===0,'broken');
$('broken').click();check(plans()==='AABA/AABA','repaired');
check(!dev.some(d=>$('journal').textContent.includes(d[2])),'raw text');
document.querySelectorAll('[data-step]')[7].click();
check($('panel').textContent.includes('相机还空着'),'card');
$('erase').click();check(!$('journal').textContent&&!codes.length&&!logs.length,'erase');
$('restart').click();check(plans()==='ABAB/BBAB','restart');
return 'training ok'
""","""
if(typeof M1!=='undefined'||typeof dev!=='undefined')throw Error('contamination');
for(let i=0;i<24;i++){
 const opts=document.querySelectorAll('.choices button');
 if(!opts.length||scene.textContent.includes('命中'))throw Error('exposure');
 const k=[6,10,4][i%3];
 [...opts].find(b=>b.textContent===holdout[Math.floor(i/3)][k]).click();
}
if(!scene.textContent.includes('初次回应 8　后续行动 8　理解 8'))throw Error('scores');
document.getElementById('erase').click();
if(selections.length||scene.textContent.includes('命中'))throw Error('erase');
document.getElementById('again').click();
if(!scene.textContent.includes('情境 1 /'))throw Error('restart');
return 'independent ok'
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
            if self.index==2 {exit(0)}
            self.load()
        }
    }
}
let driver=Driver()
web.navigationDelegate=driver
driver.load()
DispatchQueue.main.asyncAfter(deadline:.now()+25){print("timeout");exit(1)}
app.run()
