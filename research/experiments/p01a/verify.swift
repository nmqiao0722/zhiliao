import AppKit
import WebKit

let app = NSApplication.shared
let config = WKWebViewConfiguration()
config.websiteDataStore = .nonPersistent()
let browser = WKWebView(frame: NSRect(x:0,y:0,width:900,height:760),configuration:config)
let root = URL(fileURLWithPath:FileManager.default.currentDirectoryPath)
let page = try String(contentsOf:root.appendingPathComponent("prototype.html"), encoding:.utf8)
let checks = """
(()=>{
const verify=(x,m)=>{if(!x)throw Error(m)};
const click=id=>el(id).click();
const t=el("draft");
let runs=0;
for(let j=0;j<64;j++){
 const r=data[j];
 for(let i=0;i<4;i++){
  click("reset");buttons[i].click();click("clear");
  verify(el("suggest").textContent===r.old && el("finish").disabled,"before");
  t.value="未完成的手写";t.dispatchEvent(new Event("input"));
  click("auto");verify(timer!==null,"armed");
  click("arrive");verify(timer===null,"disarmed");
  verify(t.value==="未完成的手写"&&!el("finish").disabled,"preserve");
  if(i===3&&!r.viable)verify(el("insert").disabled && !el("refresh").hidden,"collapse");
  else verify(el("suggest").textContent===(i===1?r.fresh:r.old),"policy");
  if(i===2)verify(el("badge").textContent.includes("上一版"),"badge");
  if(i!==1)click("refresh");
  verify(el("suggest").textContent===r.fresh,"refresh");
  click("insert");verify(t.value==="未完成的手写"+String.fromCharCode(10)+r.fresh,"append");
  click("finish");verify(t.readOnly && el("finish").disabled,"commit");
  click("reset");click("stop");
  verify(el("finish").disabled&&el("insert").disabled&&t.value.startsWith("未完成"),"stop");
  runs++;
 }
 click("next");verify(index===j,"confirm");
 click("next");verify(t.value===""&&index===(j+1)%64,"isolate");
}
verify(performance.getEntriesByType("resource").length===0,"external resource");
click("auto");click("stop");verify(timer===null,"stop cancels timer");
click("reset");click("auto");click("next");verify(timer===null,"next cancels timer");
return runs
})()
"""
class Check: NSObject, WKNavigationDelegate {
    func webView(_ webView:WKWebView,didFinish navigation:WKNavigation!){
        webView.evaluateJavaScript(checks){ result,error in
            guard result as? Int == 256 else {print(error as Any); exit(1)}
            print("256 WebKit interactions passed")
            webView.evaluateJavaScript("el('auto').click();el('draft').value='测试中';true"){_,_ in
                DispatchQueue.main.asyncAfter(deadline:.now()+5.5){
                    webView.evaluateJavaScript("phase===1 && timer===null && el('draft').value==='测试中' && !confirmed"){ok,_ in
                        guard ok as? Bool == true else {exit(1)}
                        print("Real timer preserved draft without submission")
                        self.width([375,768,900])
                    }
                }
            }
        }
    }
    func width(_ values:[Int]){
        guard let w=values.first else {exit(0)}
        browser.setFrameSize(NSSize(width:w,height:760))
        DispatchQueue.main.asyncAfter(deadline:.now()+0.15){
            browser.evaluateJavaScript("[innerWidth,document.documentElement.scrollWidth]"){v,e in
                print(v as Any)
                guard let sizes=v as? [Int],sizes == [w,w] else {exit(1)}
                self.width(Array(values.dropFirst()))
            }
        }
    }
}
let delegate=Check()
browser.navigationDelegate=delegate
browser.loadHTMLString(page,baseURL:nil)
DispatchQueue.main.asyncAfter(deadline:.now()+25){exit(2)}
app.run()
