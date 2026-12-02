// Read exact WeChat window identity; optionally scroll only its sidebar.
import AppKit
import CoreGraphics
import Foundation
import ApplicationServices
func finish(_ value: [String:Any], _ status: Int32 = 0) -> Never {
    if let data=try? JSONSerialization.data(withJSONObject:value,options:[.sortedKeys]) {FileHandle.standardOutput.write(data)}
    exit(status)
}
if CommandLine.arguments.count == 2, CommandLine.arguments[1] == "windows-json" {
    let pids = Set(NSRunningApplication.runningApplications(withBundleIdentifier:"com.tencent.xinWeChat").map { Int($0.processIdentifier) })
    let raw = CGWindowListCopyWindowInfo([.optionOnScreenOnly,.excludeDesktopElements],kCGNullWindowID) as? [[String:Any]] ?? []
    var windows:[[String:Any]]=[]
    for row in raw {
        guard pids.contains((row[kCGWindowOwnerPID as String] as? NSNumber)?.intValue ?? -1),
              (row[kCGWindowLayer as String] as? NSNumber)?.intValue == 0,
              let id=row[kCGWindowNumber as String] as? NSNumber,
              let value=row[kCGWindowBounds as String] as? [String:Any],
              let rect=CGRect(dictionaryRepresentation:value as CFDictionary),
              rect.width>=300,rect.height>=300 else {continue}
        windows.append(["window_id":id.intValue,"title":row[kCGWindowName as String] as? String ?? "",
                        "bounds":[rect.minX,rect.minY,rect.width,rect.height],
                        "sharing":(row[kCGWindowSharingState as String] as? NSNumber)?.intValue ?? -1])
    }
    finish(["ok":true,"windows":windows])
}
if CommandLine.arguments.count == 2, CommandLine.arguments[1] == "settings-bounds" {
    let pids = Set(NSRunningApplication.runningApplications(withBundleIdentifier:"com.tencent.xinWeChat").map { Int($0.processIdentifier) })
    let rows = CGWindowListCopyWindowInfo([.optionOnScreenOnly,.excludeDesktopElements],kCGNullWindowID) as? [[String:Any]] ?? []
    let settings = rows.filter { row in
        pids.contains((row[kCGWindowOwnerPID as String] as? NSNumber)?.intValue ?? -1) &&
        (row[kCGWindowName as String] as? String) == "设置" &&
        (row[kCGWindowLayer as String] as? NSNumber)?.intValue == 0
    }
    guard settings.count == 1, let row = settings.first,
          let value = row[kCGWindowBounds as String] as? [String:Any],
          let rect = CGRect(dictionaryRepresentation:value as CFDictionary) else {
        finish(["ok":false,"reason":"settings_window_not_unique"],3)
    }
    finish(["ok":true,"bounds":[rect.minX,rect.minY,rect.width,rect.height]])
}
guard CommandLine.arguments.count == 2 || CommandLine.arguments.count == 3,
      let numbers=try? JSONDecoder().decode([Double].self,from:Data(CommandLine.arguments[1].utf8)),
      numbers.count==4, numbers.allSatisfy({$0.isFinite && abs($0)<1_000_000}), numbers[2]>=300, numbers[3]>=300 else {finish(["ok":false,"reason":"invalid_bounds"],2)}
let target=CGRect(x:numbers[0],y:numbers[1],width:numbers[2],height:numbers[3])
let pids=Set(NSRunningApplication.runningApplications(withBundleIdentifier:"com.tencent.xinWeChat").map{Int($0.processIdentifier)})
let raw=CGWindowListCopyWindowInfo([.optionOnScreenOnly,.excludeDesktopElements],kCGNullWindowID) as? [[String:Any]] ?? []
func frame(_ row:[String:Any]) -> CGRect? {
    guard let dict=row[kCGWindowBounds as String] as? [String:Any] else {return nil}
    return CGRect(dictionaryRepresentation:dict as CFDictionary)
}
let own=raw.filter {pids.contains(($0[kCGWindowOwnerPID as String] as? NSNumber)?.intValue ?? -1)}
let matches=own.filter {row in
    guard (row[kCGWindowLayer as String] as? NSNumber)?.intValue==0, let rect=frame(row) else {return false}
    return abs(rect.minX-target.minX)<=2 && abs(rect.minY-target.minY)<=2 && abs(rect.width-target.width)<=2 && abs(rect.height-target.height)<=2
}
guard matches.count==1, let window=matches.first, let id=window[kCGWindowNumber as String] as? NSNumber else {finish(["ok":false,"reason":"window_anchor_lost"],3)}
var foreground=NSWorkspace.shared.frontmostApplication?.bundleIdentifier=="com.tencent.xinWeChat"
// CGWindowListCopyWindowInfo is front-to-back. A larger window behind the
// target is not a screenshot overlay (notably the main window behind Settings).
let anchorOrder = raw.firstIndex { ($0[kCGWindowNumber as String] as? NSNumber) == id } ?? raw.count
let above = raw.prefix(anchorOrder).filter {pids.contains(($0[kCGWindowOwnerPID as String] as? NSNumber)?.intValue ?? -1)}
let overlay=above.contains {row in
    guard (row[kCGWindowAlpha as String] as? NSNumber)?.doubleValue ?? 1 > 0.05,
          (row[kCGWindowNumber as String] as? NSNumber) != id, let rect=frame(row) else {return false}
    return rect.insetBy(dx:-2,dy:-2).contains(target) && rect.width>=target.width && rect.height>=target.height
}
if CommandLine.arguments.count==3 {
    let command=CommandLine.arguments[2]
    if command == "activate" {
        guard !overlay, let app = NSRunningApplication(processIdentifier:(window[kCGWindowOwnerPID as String] as! NSNumber).int32Value) else {
            finish(["ok":false,"reason":"window_anchor_lost"],4)
        }
        app.activate(options:[.activateIgnoringOtherApps])
        let deadline = Date().addingTimeInterval(0.4)
        while Date() < deadline && NSWorkspace.shared.frontmostApplication?.bundleIdentifier != "com.tencent.xinWeChat" {
            RunLoop.current.run(until:Date().addingTimeInterval(0.015))
        }
        foreground = NSWorkspace.shared.frontmostApplication?.bundleIdentifier == "com.tencent.xinWeChat"
        guard foreground else {finish(["ok":false,"reason":"wechat_activation_failed"],4)}
    } else {
    guard foreground else {finish(["ok":false,"reason":"wechat_not_frontmost"],4)}
    let source=CGEventSource(stateID:.combinedSessionState)
    if command.hasPrefix("scroll-at:") {
        let parts=command.split(separator:":")
        guard parts.count==4, let x=Double(parts[1]), let y=Double(parts[2]),
              let delta=Int32(parts[3]), abs(Int64(delta))<=2000,
              target.contains(CGPoint(x:x,y:y)), !overlay else {finish(["ok":false,"reason":"point_unavailable"],4)}
        let point=CGPoint(x:x,y:y)
        CGWarpMouseCursorPosition(point)
        var remaining=delta
        while remaining != 0 {
            let step=max(-100,min(100,remaining))
            let event=CGEvent(scrollWheelEvent2Source:source,units:.pixel,wheelCount:1,wheel1:step,wheel2:0,wheel3:0)
            event?.location=point;event?.post(tap:.cghidEventTap)
            remaining -= step;Thread.sleep(forTimeInterval:0.02)
        }
    } else if command.hasPrefix("click:") || command.hasPrefix("double-click:") {
        let parts=command.split(separator:":")
        guard parts.count==3, let x=Double(parts[1]), let y=Double(parts[2]), target.contains(CGPoint(x:x,y:y)), !overlay else {finish(["ok":false,"reason":"point_unavailable"],4)}
        // Screenshot cancellation can leave the Qt main window non-key even
        // though WeChat is frontmost. Raise/focus only the anchored window.
        let app=AXUIElementCreateApplication((window[kCGWindowOwnerPID as String] as! NSNumber).int32Value)
        var value:CFTypeRef?
        if AXUIElementCopyAttributeValue(app,kAXWindowsAttribute as CFString,&value) == .success,
           let windows=value as? [AXUIElement] {
            for item in windows {
                var p:CFTypeRef?,s:CFTypeRef?
                guard AXUIElementCopyAttributeValue(item,kAXPositionAttribute as CFString,&p) == .success,
                      AXUIElementCopyAttributeValue(item,kAXSizeAttribute as CFString,&s) == .success,
                      let p,let s,CFGetTypeID(p)==AXValueGetTypeID(),CFGetTypeID(s)==AXValueGetTypeID() else {continue}
                var origin=CGPoint.zero,size=CGSize.zero
                AXValueGetValue(p as! AXValue,.cgPoint,&origin);AXValueGetValue(s as! AXValue,.cgSize,&size)
                if abs(origin.x-target.minX)<3 && abs(origin.y-target.minY)<3 && abs(size.width-target.width)<3 && abs(size.height-target.height)<3 {
                    AXUIElementSetAttributeValue(item,kAXMainAttribute as CFString,kCFBooleanTrue)
                    AXUIElementPerformAction(item,kAXRaiseAction as CFString)
                    AXUIElementSetAttributeValue(item,kAXFocusedAttribute as CFString,kCFBooleanTrue)
                    break
                }
            }
        }
        let point=CGPoint(x:x,y:y)
        CGWarpMouseCursorPosition(point)
        CGEvent(mouseEventSource:source,mouseType:.mouseMoved,mouseCursorPosition:point,mouseButton:.left)?.post(tap:.cghidEventTap)
        Thread.sleep(forTimeInterval:0.04)
        for count in 1...(command.hasPrefix("double-click:") ? 2 : 1) {
            for kind in [CGEventType.leftMouseDown,.leftMouseUp] {
                let event=CGEvent(mouseEventSource:source,mouseType:kind,mouseCursorPosition:point,mouseButton:.left)
                event?.setIntegerValueField(.mouseEventClickState,value:Int64(count));event?.post(tap:.cghidEventTap)
                Thread.sleep(forTimeInterval:0.03)
            }
        }
    } else {
        guard let delta=Int32(command),delta != 0,abs(Int64(delta))<=20000 else {finish(["ok":false,"reason":"invalid_scroll"],4)}
        let point=CGPoint(x:target.minX+target.width*0.20,y:target.minY+target.height*0.55)
        CGWarpMouseCursorPosition(point)
        CGEvent(mouseEventSource:source,mouseType:.mouseMoved,mouseCursorPosition:point,mouseButton:.left)?.post(tap:.cghidEventTap)
        if delta>=10000 {
            // Qt clamps one large wheel event. A bounded burst reaches the
            // start instead of assuming that a single event means "top".
            for _ in 0..<120 {
                let event=CGEvent(scrollWheelEvent2Source:source,units:.line,wheelCount:1,wheel1:1200,wheel2:0,wheel3:0)
                event?.location=point;event?.post(tap:.cghidEventTap)
                Thread.sleep(forTimeInterval:0.012)
            }
        } else {
            var remaining=delta
            while remaining != 0 {
                let step=max(-80,min(80,remaining))
                let event=CGEvent(scrollWheelEvent2Source:source,units:.pixel,wheelCount:1,wheel1:step,wheel2:0,wheel3:0)
                event?.location=point;event?.post(tap:.cghidEventTap)
                remaining -= step;Thread.sleep(forTimeInterval:0.025)
            }
        }
    }
    }
}
let sharing=(window[kCGWindowSharingState as String] as? NSNumber)?.intValue ?? -1
finish(["ok":true,"window_id":id.intValue,"sharing":sharing,"foreground":foreground,"capture_active":overlay && sharing==1,"overlay_present":overlay])
