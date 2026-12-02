// Text delivery uses window identity and fresh editor readback, not pixels.
import AppKit
import ApplicationServices
import CoreGraphics
import Foundation

var onFailure: (() -> Void)? = nil
let helperStarted = ProcessInfo.processInfo.systemUptime

struct Anchor: Codable {
    let window_id: Int
    let title: String
    let bounds: [Double]
}
struct Request: Decodable {
    let action: String
    let anchor: Anchor?
    let text: String?
    let previous_text: String?
    let row: Int?
    let delta: Int32?
    let shortcut: String?
    let x: Double?
    let y: Double?
    let target_title: String?
}
func finish(_ value: [String: Any], _ status: Int32 = 0) -> Never {
    let data = try! JSONSerialization.data(withJSONObject: value, options: [.sortedKeys])
    FileHandle.standardOutput.write(data)
    exit(status)
}
func fail(_ reason: String, failureSnapshot: [String: Any]? = nil) -> Never {
    onFailure?()
    var value: [String: Any] = ["ok": false, "reason": reason]
    if let failureSnapshot { value["failure_snapshot"] = failureSnapshot }
    finish(value, 3)
}
let resolvedAXTitle = "WXResolvedAXTitle"
func rawRows() -> [[String: Any]] {
    let pids = Set(NSRunningApplication.runningApplications(withBundleIdentifier: "com.tencent.xinWeChat").map { Int($0.processIdentifier) })
    let current = (CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]] ?? []).filter {
        pids.contains(($0[kCGWindowOwnerPID as String] as? NSNumber)?.intValue ?? -1) &&
        ($0[kCGWindowLayer as String] as? NSNumber)?.intValue == 0
    }
    return current
}
func rows(deadline: TimeInterval? = nil) -> [[String: Any]] {
    fillMissingWindowTitles(rawRows(), deadline: deadline)
}
func frame(_ row: [String: Any]) -> CGRect? {
    guard let value = row[kCGWindowBounds as String] as? [String: Any] else { return nil }
    return CGRect(dictionaryRepresentation: value as CFDictionary)
}
func visibleWindowAt(_ point: CGPoint) -> [String: Any]? {
    let visible = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID)
        as? [[String: Any]] ?? []
    return visible.first {
        ($0[kCGWindowLayer as String] as? NSNumber)?.intValue == 0 && frame($0)?.contains(point) == true
    }
}
func cgTitle(_ row: [String: Any]) -> String { row[kCGWindowName as String] as? String ?? "" }
func title(_ row: [String: Any]) -> String {
    let name = cgTitle(row)
    return name.isEmpty ? row[resolvedAXTitle] as? String ?? "" : name
}
func windowID(_ row: [String: Any]) -> Int { (row[kCGWindowNumber as String] as? NSNumber)?.intValue ?? -1 }
func attr(_ element: AXUIElement, _ name: String) -> CFTypeRef? {
    var value: CFTypeRef?
    guard AXUIElementCopyAttributeValue(element, name as CFString, &value) == .success else { return nil }
    return value
}
func pointSize(_ element: AXUIElement) -> CGRect? {
    guard let p = attr(element, kAXPositionAttribute), let s = attr(element, kAXSizeAttribute),
          CFGetTypeID(p) == AXValueGetTypeID(), CFGetTypeID(s) == AXValueGetTypeID() else { return nil }
    var point = CGPoint.zero, size = CGSize.zero
    AXValueGetValue(p as! AXValue, .cgPoint, &point)
    AXValueGetValue(s as! AXValue, .cgSize, &size)
    return CGRect(origin: point, size: size)
}
// BEGIN PURE AX WINDOW METADATA
func sameFrame(_ a: CGRect, _ b: CGRect) -> Bool {
    abs(a.minX-b.minX)<2 && abs(a.minY-b.minY)<2 && abs(a.width-b.width)<2 && abs(a.height-b.height)<2
}
typealias AXWindowInfo = (bounds: CGRect, name: String, minimized: Bool)

func validatedAXWindowInfo(position: CGPoint?, size: CGSize?, name: String?, minimized: Bool?) -> AXWindowInfo? {
    guard let minimized else { return nil }
    if minimized { return (.zero, "", true) }
    guard let position, let size, let name,
          [position.x, position.y, size.width, size.height].allSatisfy(\.isFinite),
          size.width > 0, size.height > 0 else { return nil }
    return (CGRect(origin: position, size: size), name, false)
}

func uniqueAXWindowTitle(for bounds: CGRect, cgFrames: [CGRect], axWindows: [AXWindowInfo],
                         inventoryComplete: Bool) -> String? {
    guard inventoryComplete, cgFrames.filter({ sameFrame($0, bounds) }).count == 1 else { return nil }
    let candidates = axWindows.filter { !$0.minimized && sameFrame($0.bounds, bounds) }
    guard candidates.count == 1, let match = candidates.first, !match.name.isEmpty,
          cgFrames.filter({ sameFrame($0, match.bounds) }).count == 1 else { return nil }
    return match.name
}

struct FocusedCGHit {
    let windowID: Int
    let ownerPID: Int32
    let bounds: CGRect
    let belongsToFocusedAX: Bool
}

func focusedCGWindowID(ownerPID: Int32, frontmostPID: Int32?, info: AXWindowInfo,
                       inventoryComplete: Bool, focusedAXMatches: Int, titleMatches: Int,
                       hits: [FocusedCGHit], focusUnchanged: Bool) -> Int? {
    guard ownerPID > 0, frontmostPID == ownerPID, inventoryComplete, focusedAXMatches == 1,
          titleMatches == 1, !info.minimized, !info.name.isEmpty,
          info.bounds.width >= 300, info.bounds.height >= 300, focusUnchanged,
          hits.count == 2, let first = hits.first, first.windowID > 0,
          hits.allSatisfy({ $0.belongsToFocusedAX && $0.windowID == first.windowID &&
              $0.ownerPID == ownerPID && sameFrame($0.bounds, info.bounds) }) else { return nil }
    return first.windowID
}

struct CreatedCGWindowInfo {
    let windowID: Int
    let ownerPID: Int32
    let bounds: CGRect?
}

func createdWindowNudgeIndex(beforeCGIDs: [Int], currentCG: [CreatedCGWindowInfo],
                            previousAXMatches: [Int], survivingAXMatches: [Int], focusedAXMatches: [Bool],
                            infos: [AXWindowInfo?], ownerPID: Int32, frontmostPID: Int32?,
                            inventoryComplete: Bool, now: TimeInterval, deadline: TimeInterval) -> Int? {
    guard inventoryComplete, ownerPID > 0, frontmostPID == ownerPID, now < deadline,
          !beforeCGIDs.isEmpty, beforeCGIDs.allSatisfy({ $0 > 0 }),
          Set(beforeCGIDs).count == beforeCGIDs.count,
          Set(currentCG.map(\.windowID)).count == currentCG.count,
          Set(beforeCGIDs).isSubset(of: Set(currentCG.map(\.windowID))),
          currentCG.allSatisfy({ row in
              guard row.windowID > 0, row.ownerPID == ownerPID, let bounds = row.bounds else { return false }
              return [bounds.minX, bounds.minY, bounds.width, bounds.height].allSatisfy(\.isFinite) &&
                  bounds.width > 0 && bounds.height > 0
          }),
          !survivingAXMatches.isEmpty, previousAXMatches.count == survivingAXMatches.count + 1,
          previousAXMatches.count == focusedAXMatches.count, infos.count == previousAXMatches.count,
          previousAXMatches.allSatisfy({ $0 == 0 || $0 == 1 }),
          survivingAXMatches.allSatisfy({ $0 == 1 }),
          infos.allSatisfy({ info in
              guard let info else { return false }
              return info.minimized || info.bounds.width < 300 || info.bounds.height < 300 || !info.name.isEmpty
          }) else { return nil }
    let newCG = currentCG.filter { !Set(beforeCGIDs).contains($0.windowID) }
    let newAX = previousAXMatches.indices.filter { previousAXMatches[$0] == 0 }
    let focused = focusedAXMatches.indices.filter { focusedAXMatches[$0] }
    guard newCG.count == 1, newAX.count == 1, let index = newAX.first,
          focused == [index], let info = infos[index], !info.minimized,
          !["", "微信", "WeChat", "设置", "Settings", "公众号"].contains(info.name),
          info.bounds.width >= 300, info.bounds.height >= 300,
          let cgBounds = newCG[0].bounds, sameFrame(cgBounds, info.bounds),
          infos.compactMap({ $0 }).filter({ !$0.minimized && $0.name == info.name }).count == 1
    else { return nil }
    return index
}

enum ActivationSnapshotResolution: String {
    case ready, pending, changed, unavailable
}
func activationSnapshotResolution(idMatches: Int, ownerMatches: Bool, boundsMatch: Bool,
                                  currentTitle: String, expectedTitle: String, titleMatches: Int,
                                  now: TimeInterval, deadline: TimeInterval) -> ActivationSnapshotResolution {
    guard idMatches == 1, ownerMatches, boundsMatch, titleMatches <= 1 else { return .changed }
    if !currentTitle.isEmpty && currentTitle != expectedTitle { return .changed }
    if now >= deadline { return .unavailable }
    return currentTitle.isEmpty ? .pending : (titleMatches == 1 ? .ready : .changed)
}
// END PURE AX WINDOW METADATA

// BEGIN PURE ACTIVATION READ BUDGET
func activationMetadataBudget(windowCount: Int) -> TimeInterval {
    // Each snapshot can need a complete public AX inventory when Quartz hides titles.
    // Budget for that inventory instead of expiring before candidate lookup starts.
    let count = max(0, min(96, windowCount))
    return min(1.5, max(1.0, 0.5 + Double(count) * 0.18))
}
func titleInventoryDeadline(now: TimeInterval, outerDeadline: TimeInterval?) -> TimeInterval {
    min(now + 0.6, outerDeadline ?? .infinity)
}
// END PURE ACTIVATION READ BUDGET

func fillMissingWindowTitles(_ current: [[String: Any]], deadline outerDeadline: TimeInterval? = nil) -> [[String: Any]] {
    // Quartz can hide kCGWindowName without screen recording permission. Use
    // an exact AX title only for an unambiguous same-PID, same-frame pairing.
    func needsTitle(_ row: [String: Any]) -> Bool {
        guard cgTitle(row).isEmpty, windowID(row) > 0, let bounds = frame(row) else { return false }
        return bounds.width >= 300 && bounds.height >= 300
    }
    guard current.contains(where: needsTitle), AXIsProcessTrusted() else { return current }
    let groups = Dictionary(grouping: current.indices) { index in
        (current[index][kCGWindowOwnerPID as String] as? NSNumber)?.int32Value ?? -1
    }
    AXUIElementSetMessagingTimeout(AXUIElementCreateSystemWide(), 0.12)
    let deadline = titleInventoryDeadline(now: ProcessInfo.processInfo.systemUptime, outerDeadline: outerDeadline)
    var resolved = current
    for (pid, indices) in groups where pid > 0 {
        let missing = indices.filter { needsTitle(current[$0]) }
        guard !missing.isEmpty, ProcessInfo.processInfo.systemUptime < deadline else { continue }
        let app = AXUIElementCreateApplication(pid)
        guard let windows = attr(app, kAXWindowsAttribute) as? [AXUIElement], windows.count <= 96 else { continue }
        var axWindows: [AXWindowInfo] = []
        var complete = true
        for window in windows {
            // An incomplete AX inventory cannot prove that a frame is unique.
            guard ProcessInfo.processInfo.systemUptime < deadline, let info = axWindowInfo(window) else {
                complete = false
                break
            }
            axWindows.append(info)
        }
        guard complete, ProcessInfo.processInfo.systemUptime < deadline else { continue }
        for index in missing {
            guard let cgBounds = frame(current[index]),
                  let name = uniqueAXWindowTitle(for: cgBounds,
                    cgFrames: indices.compactMap { frame(current[$0]) }, axWindows: axWindows,
                    inventoryComplete: complete)
            else { continue }
            resolved[index][resolvedAXTitle] = name
        }
        // Equal frames cannot identify overlapping chats. Only the current
        // focused AX window can gain a title from independent on-screen hits.
        if missing.contains(where: { resolved[$0][resolvedAXTitle] == nil }),
           let focused = focusedWindowTitle(app: app, pid: pid, windows: windows, infos: axWindows,
                                            current: current, inventoryComplete: complete, deadline: deadline),
           let index = missing.first(where: { windowID(current[$0]) == focused.identifier }),
           resolved[index][resolvedAXTitle] == nil {
            resolved[index][resolvedAXTitle] = focused.name
        }
    }
    return resolved
}

func axPoint(_ value: CFTypeRef?) -> CGPoint? {
    guard let value, CFGetTypeID(value) == AXValueGetTypeID(), AXValueGetType(value as! AXValue) == .cgPoint else { return nil }
    var point = CGPoint.zero
    guard AXValueGetValue(value as! AXValue, .cgPoint, &point) else { return nil }
    return point
}
func axSize(_ value: CFTypeRef?) -> CGSize? {
    guard let value, CFGetTypeID(value) == AXValueGetTypeID(), AXValueGetType(value as! AXValue) == .cgSize else { return nil }
    var size = CGSize.zero
    guard AXValueGetValue(value as! AXValue, .cgSize, &size) else { return nil }
    return size
}
func axWindowInfo(_ window: AXUIElement) -> AXWindowInfo? {
    AXUIElementSetMessagingTimeout(window, 0.06)
    let keys = [kAXPositionAttribute, kAXSizeAttribute, kAXTitleAttribute, kAXMinimizedAttribute]
    var raw: CFArray?
    if AXUIElementCopyMultipleAttributeValues(window, keys as CFArray, [], &raw) == .success,
       let values = raw as? [AnyObject], values.count == keys.count,
       let info = validatedAXWindowInfo(position: axPoint(values[0]), size: axSize(values[1]),
                                       name: values[2] as? String, minimized: values[3] as? Bool) {
        return info
    }
    // Qt can reject the batch API while exposing each public attribute. Use
    // the same strict metadata proof for inventory, activation and focus.
    guard let minimized = attr(window, kAXMinimizedAttribute) as? Bool else { return nil }
    if minimized { return validatedAXWindowInfo(position: nil, size: nil, name: nil, minimized: true) }
    return validatedAXWindowInfo(position: axPoint(attr(window, kAXPositionAttribute)),
                                 size: axSize(attr(window, kAXSizeAttribute)),
                                 name: attr(window, kAXTitleAttribute) as? String, minimized: minimized)
}

func createdWindowForNudge(app: AXUIElement, pid: pid_t, beforeCGIDs: [Int], beforeAX: [AXUIElement],
                           current: [[String: Any]], deadline: TimeInterval)
    -> (item: AXUIElement, info: AXWindowInfo, windowID: Int, infos: [AXWindowInfo])? {
    let applications = NSRunningApplication.runningApplications(withBundleIdentifier: "com.tencent.xinWeChat")
    guard applications.count == 1, applications.first?.processIdentifier == pid,
          !beforeAX.isEmpty, beforeAX.count <= 96,
          ProcessInfo.processInfo.systemUptime < deadline,
          let windows = attr(app, kAXWindowsAttribute) as? [AXUIElement], windows.count <= 96,
          let value = attr(app, kAXFocusedWindowAttribute), CFGetTypeID(value) == AXUIElementGetTypeID()
    else { return nil }
    let focused = value as! AXUIElement
    let infos = windows.map(axWindowInfo)
    let singlePID = windows.allSatisfy { window in
        var owner: pid_t = 0
        return AXUIElementGetPid(window, &owner) == .success && owner == pid
    }
    let cg = current.map { row in CreatedCGWindowInfo(windowID: windowID(row),
        ownerPID: (row[kCGWindowOwnerPID as String] as? NSNumber)?.int32Value ?? -1, bounds: frame(row)) }
    guard let index = createdWindowNudgeIndex(beforeCGIDs: beforeCGIDs, currentCG: cg,
        previousAXMatches: windows.map { window in beforeAX.filter { CFEqual($0, window) }.count },
        survivingAXMatches: beforeAX.map { old in windows.filter { CFEqual($0, old) }.count },
        focusedAXMatches: windows.map { CFEqual($0, focused) }, infos: infos, ownerPID: pid,
        frontmostPID: NSWorkspace.shared.frontmostApplication?.processIdentifier,
        inventoryComplete: singlePID, now: ProcessInfo.processInfo.systemUptime, deadline: deadline),
          let info = infos[index],
          let refreshed = attr(app, kAXFocusedWindowAttribute), CFGetTypeID(refreshed) == AXUIElementGetTypeID(),
          CFEqual(refreshed, windows[index]) else { return nil }
    let createdID = cg.first { !Set(beforeCGIDs).contains($0.windowID) }!.windowID
    return (windows[index], info, createdID, infos.compactMap { $0 })
}

// The caller proves the AX identity. Only its public, settable position may
// change; focus, size and text are untouched. Final CG/AX mapping is separate.
func separateOverlappingAXWindow(_ item: AXUIElement, expected: AXWindowInfo, current: [[String: Any]],
                                 deadline: TimeInterval, stillOwned: () -> Bool) -> AXWindowInfo {
    let overlapping = current.filter { frame($0).map { sameFrame($0, expected.bounds) } == true }
    var positionSettable = DarwinBoolean(false)
    guard ProcessInfo.processInfo.systemUptime < deadline, overlapping.count > 1,
          AXUIElementIsAttributeSettable(item, kAXPositionAttribute as CFString, &positionSettable) == .success,
          positionSettable.boolValue else { return expected }
    var display = CGDirectDisplayID(0)
    var displayCount: UInt32 = 0
    let centre = CGPoint(x: expected.bounds.midX, y: expected.bounds.midY)
    guard CGGetDisplaysWithPoint(centre, 1, &display, &displayCount) == .success, displayCount == 1
    else { return expected }
    let displayBounds = CGDisplayBounds(display)
    let offsets: [(CGFloat, CGFloat)] = [(24, 0), (-24, 0), (0, 24), (0, -24)]
    guard let moved = offsets.map({ expected.bounds.offsetBy(dx: $0.0, dy: $0.1) }).first(where: { candidate in
        displayBounds.contains(candidate) && !current.contains { frame($0).map { sameFrame($0, candidate) } == true }
    }), stillOwned(), let before = axWindowInfo(item), before.name == expected.name, !before.minimized,
       sameFrame(before.bounds, expected.bounds), ProcessInfo.processInfo.systemUptime < deadline
    else { return expected }
    var origin = moved.origin
    guard let point = AXValueCreate(.cgPoint, &origin),
          AXUIElementSetAttributeValue(item, kAXPositionAttribute as CFString, point) == .success
    else { return expected }
    let movedBy = min(deadline, ProcessInfo.processInfo.systemUptime + 0.35)
    while ProcessInfo.processInfo.systemUptime < movedBy {
        if let info = axWindowInfo(item), info.name == expected.name, !info.minimized,
           sameFrame(info.bounds, moved) { return info }
        RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.025))
    }
    return expected
}

func hitBelongsToWindow(_ point: CGPoint, window: AXUIElement, pid: pid_t) -> Bool {
    let system = AXUIElementCreateSystemWide()
    AXUIElementSetMessagingTimeout(system, 0.06)
    var result: AXUIElement?
    guard AXUIElementCopyElementAtPosition(system, Float(point.x), Float(point.y), &result) == .success,
          let hit = result else { return false }
    var hitPID: pid_t = 0
    guard AXUIElementGetPid(hit, &hitPID) == .success, hitPID == pid else { return false }
    if CFEqual(hit, window) { return true }
    AXUIElementSetMessagingTimeout(hit, 0.06)
    guard let containing = attr(hit, kAXWindowAttribute), CFGetTypeID(containing) == AXUIElementGetTypeID()
    else { return false }
    return CFEqual(containing, window)
}

func focusedWindowTitle(app: AXUIElement, pid: pid_t, windows: [AXUIElement], infos: [AXWindowInfo],
                        current: [[String: Any]], inventoryComplete: Bool,
                        deadline: TimeInterval) -> (identifier: Int, name: String)? {
    guard inventoryComplete, windows.count == infos.count,
          NSWorkspace.shared.frontmostApplication?.processIdentifier == pid,
          ProcessInfo.processInfo.systemUptime < deadline,
          let value = attr(app, kAXFocusedWindowAttribute), CFGetTypeID(value) == AXUIElementGetTypeID()
    else { return nil }
    let focused = value as! AXUIElement
    let matches = windows.indices.filter { CFEqual(windows[$0], focused) }
    guard matches.count == 1, let index = matches.first else { return nil }
    let info = infos[index]
    let titleMatches = infos.filter { !$0.minimized && $0.name == info.name }.count
    guard !info.minimized, !info.name.isEmpty, titleMatches == 1,
          info.bounds.width >= 300, info.bounds.height >= 300 else { return nil }
    let points = [CGPoint(x: info.bounds.midX, y: info.bounds.minY+14),
                  CGPoint(x: info.bounds.minX+info.bounds.width*0.55, y: info.bounds.minY+info.bounds.height*0.84)]
    var hits: [FocusedCGHit] = []
    for point in points {
        guard ProcessInfo.processInfo.systemUptime < deadline,
              let before = visibleWindowAt(point), let bounds = frame(before),
              let owner = before[kCGWindowOwnerPID as String] as? NSNumber,
              owner.int32Value == pid, sameFrame(bounds, info.bounds),
              hitBelongsToWindow(point, window: focused, pid: pid),
              let after = visibleWindowAt(point), windowID(after) == windowID(before),
              (after[kCGWindowOwnerPID as String] as? NSNumber)?.int32Value == pid,
              frame(after).map({ sameFrame($0, info.bounds) }) == true else { return nil }
        hits.append(FocusedCGHit(windowID: windowID(before), ownerPID: pid, bounds: bounds,
                                 belongsToFocusedAX: true))
    }
    guard let refreshed = attr(app, kAXFocusedWindowAttribute), CFGetTypeID(refreshed) == AXUIElementGetTypeID(),
          CFEqual(refreshed, focused), let freshInfo = axWindowInfo(focused),
          freshInfo.name == info.name, !freshInfo.minimized, sameFrame(freshInfo.bounds, info.bounds),
          let freshWindows = attr(app, kAXWindowsAttribute) as? [AXUIElement],
          freshWindows.count == windows.count,
          windows.allSatisfy({ old in freshWindows.filter { CFEqual($0, old) }.count == 1 }),
          ProcessInfo.processInfo.systemUptime < deadline,
          let identifier = focusedCGWindowID(ownerPID: pid,
              frontmostPID: NSWorkspace.shared.frontmostApplication?.processIdentifier, info: freshInfo,
              inventoryComplete: inventoryComplete, focusedAXMatches: matches.count, titleMatches: titleMatches,
              hits: hits, focusUnchanged: true),
          current.contains(where: { windowID($0) == identifier &&
              ($0[kCGWindowOwnerPID as String] as? NSNumber)?.int32Value == pid &&
              frame($0).map({ sameFrame($0, info.bounds) }) == true }) else { return nil }
    return (identifier, info.name)
}

// BEGIN PURE WINDOW FAILURE SNAPSHOT
enum WindowSnapshotStage: String {
    case windowCheck = "window_check"
    case activateInitial = "activate_initial_snapshot"
    case activateLookup = "activate_after_application_snapshot"
    case activateBeforeRaise = "activate_before_raise_snapshot"
    case activateWaitFocus = "activate_after_raise_wait_snapshot"
    case activateFinalFocus = "activate_final_focus_snapshot"
    case startupAfterActivate = "startup_after_activate_snapshot"
    case startupSidebarInventory = "startup_sidebar_inventory_snapshot"
    case startupBeforeRowHit = "startup_before_row_hit_snapshot"
    case startupBeforeRowClick = "startup_before_row_click_snapshot"
    case startupBeforeScroll = "startup_before_scroll_snapshot"
}
struct WindowSnapshotEntry {
    let identifier: Int
    let name: String
    let bounds: CGRect?
}
func snapshotTitleKind(_ name: String) -> String {
    if ["微信", "WeChat"].contains(name) { return "main" }
    if name == "文件传输助手" { return "filehelper" }
    return name.isEmpty ? "empty" : "other_chat"
}
func snapshotBounds(_ bounds: CGRect?) -> Any {
    guard let bounds else { return NSNull() }
    let numbers = [bounds.minX, bounds.minY, bounds.width, bounds.height]
    guard numbers.allSatisfy({ $0.isFinite && abs($0) <= 100000 }) else { return NSNull() }
    return numbers
}
func windowFailureSnapshot(expected: WindowSnapshotEntry, current: [WindowSnapshotEntry],
                           action: String, stage: WindowSnapshotStage, elapsedMilliseconds: Int) -> [String: Any] {
    let allowedActions: Set<String> = ["activate", "verify", "open-filehelper", "open-filehelper-point",
        "startup-scroll", "close-created", "close-idle", "open-row", "scroll", "scroll-top",
        "prepare", "send", "clear-owned"]
    func entry(_ row: WindowSnapshotEntry) -> [String: Any] {
        ["window_id": row.identifier, "title_kind": snapshotTitleKind(row.name), "bounds": snapshotBounds(row.bounds)]
    }
    func boundsMatch(_ row: WindowSnapshotEntry) -> Bool {
        guard let expectedBounds = expected.bounds, let currentBounds = row.bounds else { return false }
        return sameFrame(expectedBounds, currentBounds)
    }
    var matches: [String: Int] = [:]
    matches["id"] = current.filter { $0.identifier == expected.identifier }.count
    matches["title"] = current.filter { $0.name == expected.name }.count
    matches["bounds"] = current.filter(boundsMatch).count
    matches["id_title"] = current.filter { $0.identifier == expected.identifier && $0.name == expected.name }.count
    matches["id_bounds"] = current.filter { $0.identifier == expected.identifier && boundsMatch($0) }.count
    matches["exact"] = current.filter { $0.identifier == expected.identifier && $0.name == expected.name && boundsMatch($0) }.count
    let output: [String: Any] = ["version": 1, "action": allowedActions.contains(action) ? action : "other_action",
        "stage": stage.rawValue, "elapsed_ms": max(0, min(600000, elapsedMilliseconds)),
        "expected": entry(expected), "current": current.prefix(96).map(entry),
        "window_count": current.count, "omitted_count": max(0, current.count-96), "matches": matches]
    return output
}
// END PURE WINDOW FAILURE SNAPSHOT
var windowSnapshotStage = WindowSnapshotStage.windowCheck

// This diagnostic reads window metadata only. It never reads a child, editor,
// message body or chat row, and never activates a window or posts an event.
func diagnosticTitle(_ name: String) -> [String: Any] {
    if ["微信", "WeChat"].contains(name) { return ["title": name, "title_kind": "main"] }
    if name == "文件传输助手" { return ["title": name, "title_kind": "filehelper"] }
    return ["title": name.isEmpty ? "" : "[other_chat]", "title_kind": name.isEmpty ? "empty" : "other_chat"]
}
func diagnosticBounds(_ rect: CGRect?) -> Any {
    guard let rect else { return NSNull() }
    return [rect.minX, rect.minY, rect.width, rect.height]
}
func diagnosticAttribute(_ element: AXUIElement, _ name: String) -> (CFTypeRef?, AXError) {
    var value: CFTypeRef?
    let error = AXUIElementCopyAttributeValue(element, name as CFString, &value)
    return (value, error)
}
func diagnosticValueError(_ value: AnyObject) -> Any {
    guard CFGetTypeID(value) == AXValueGetTypeID(), AXValueGetType(value as! AXValue) == .axError else { return NSNull() }
    var error = AXError.success
    guard AXValueGetValue(value as! AXValue, .axError, &error) else { return NSNull() }
    return error.rawValue
}
func diagnosticWindow(_ window: AXUIElement, index: Int) -> [String: Any] {
    AXUIElementSetMessagingTimeout(window, 0.25)
    let attributes = [kAXPositionAttribute, kAXSizeAttribute, kAXTitleAttribute, kAXMinimizedAttribute]
    var singles: [String: Any] = [:]
    for key in attributes {
        let (value, error) = diagnosticAttribute(window, key)
        var report: [String: Any] = ["error": error.rawValue, "has_value": value != nil]
        var settable = DarwinBoolean(false)
        let settableError = AXUIElementIsAttributeSettable(window, key as CFString, &settable)
        report["settable_error"] = settableError.rawValue
        report["settable"] = settableError == .success && settable.boolValue
        if let value { report["cf_type_id"] = CFGetTypeID(value) }
        singles[key] = report
    }
    let singleName = attr(window, kAXTitleAttribute) as? String ?? ""
    let singleRect = pointSize(window)
    var single: [String: Any] = ["bounds": diagnosticBounds(singleRect), "attribute_status": singles]
    single.merge(diagnosticTitle(singleName)) { _, new in new }

    var raw: CFArray?
    let multipleError = AXUIElementCopyMultipleAttributeValues(window, attributes as CFArray, [], &raw)
    let values = raw as? [AnyObject] ?? []
    var perAttribute: [String: Any] = [:]
    for (key, value) in zip(attributes, values) {
        perAttribute[key] = ["cf_type_id": CFGetTypeID(value), "value_error": diagnosticValueError(value)]
    }
    let info = axWindowInfo(window)
    var multiple: [String: Any] = ["copy_error": multipleError.rawValue, "value_count": values.count,
                                   "attribute_status": perAttribute, "available": info != nil,
                                   "bounds": diagnosticBounds(info?.bounds)]
    multiple.merge(diagnosticTitle(info?.name ?? "")) { _, new in new }
    if let info { multiple["minimized"] = info.minimized }
    return ["index": index, "single_point_size": single, "multiple_ax_window_info": multiple,
            "preferred_metadata": "multiple_ax_window_info"]
}
func anchorDiagnostics() -> Never {
    let running = NSRunningApplication.runningApplications(withBundleIdentifier: "com.tencent.xinWeChat")
    let pids = running.map { Int($0.processIdentifier) }
    guard running.count == 1, let process = running.first, process.processIdentifier > 0 else {
        finish(["ok": false, "reason": "wechat_process_ambiguous", "wechat_process_count": running.count,
                "wechat_pids": pids, "trusted": AXIsProcessTrusted()])
    }
    let pid = process.processIdentifier
    let application = AXUIElementCreateApplication(pid)
    AXUIElementSetMessagingTimeout(application, 0.25)
    let inventory = (CGWindowListCopyWindowInfo([.optionAll, .excludeDesktopElements], kCGNullWindowID)
        as? [[String: Any]] ?? []).filter {
            ($0[kCGWindowOwnerPID as String] as? NSNumber)?.int32Value == pid
        }
    let (rawWindows, windowsError) = diagnosticAttribute(application, kAXWindowsAttribute)
    let windows = rawWindows as? [AXUIElement] ?? []
    let axReports = windows.prefix(96).enumerated().map { diagnosticWindow($0.element, index: $0.offset) }
    // Keep original names internally for exact pairing; only approved system
    // window names are emitted by diagnosticTitle above and below.
    let singleInfo = windows.prefix(96).map { (name: attr($0, kAXTitleAttribute) as? String ?? "", bounds: pointSize($0)) }
    let multiInfo = windows.prefix(96).map { axWindowInfo($0) }
    let cgReports: [[String: Any]] = inventory.prefix(128).map { row in
        let bounds = frame(row)
        let multiFrames = multiInfo.compactMap { $0 }.filter { candidate in
            !candidate.minimized && bounds.map { sameFrame(candidate.bounds, $0) } == true
        }
        let rawName = cgTitle(row)
        let resolvedName = !rawName.isEmpty ? rawName : multiFrames.count == 1 ? multiFrames[0].name : ""
        let singleCount = singleInfo.filter { candidate in
            candidate.name == resolvedName && !resolvedName.isEmpty &&
            candidate.bounds.flatMap { a in bounds.map { sameFrame(a, $0) } } == true
        }.count
        let multiCount = multiFrames.filter { $0.name == resolvedName && !resolvedName.isEmpty }.count
        var report: [String: Any] = ["window_id": windowID(row), "bounds": diagnosticBounds(bounds),
                                    "layer": (row[kCGWindowLayer as String] as? NSNumber)?.intValue ?? -1,
                                    "on_screen": (row[kCGWindowIsOnscreen as String] as? NSNumber)?.boolValue ?? false,
                                    "cg_title": diagnosticTitle(rawName), "resolved_title": diagnosticTitle(resolvedName),
                                    "resolved_title_source": !rawName.isEmpty ? "cg" : multiFrames.count == 1 ? "unique_multiple_attribute_frame" : "unresolved",
                                    "single_anchor_candidate_count": singleCount,
                                    "multiple_anchor_candidate_count": multiCount,
                                    "multiple_frame_candidate_count": multiFrames.count]
        report["single_anchor_match"] = singleCount == 0 ? "zero" : singleCount == 1 ? "unique" : "multiple"
        report["multiple_anchor_match"] = multiCount == 0 ? "zero" : multiCount == 1 ? "unique" : "multiple"
        return report
    }
    let (focused, focusedError) = diagnosticAttribute(application, kAXFocusedWindowAttribute)
    var focus: [String: Any] = ["copy_error": focusedError.rawValue, "has_value": focused != nil]
    if let focused, CFGetTypeID(focused) == AXUIElementGetTypeID() {
        focus["inventory_object_matches"] = windows.filter { CFEqual($0, focused) }.count
        focus["window"] = diagnosticWindow(focused as! AXUIElement, index: -1)
    }
    finish(["ok": true, "action": "anchor-diagnostics", "trusted": AXIsProcessTrusted(),
            "wechat_pid": Int(pid), "wechat_process_count": running.count,
            "cg_windows": cgReports, "cg_window_count": inventory.count,
            "cg_omitted": max(0, inventory.count - 128),
            "ax_windows_error": windowsError.rawValue, "ax_window_count": windows.count,
            "ax_omitted": max(0, windows.count - 96), "ax_windows": axReports,
            "focused_window": focus])
}
func key(_ code: CGKeyCode, _ flags: CGEventFlags = []) {
    for down in [true, false] {
        let event = CGEvent(keyboardEventSource: nil, virtualKey: code, keyDown: down)
        event?.flags = flags
        event?.post(tap: .cghidEventTap)
        Thread.sleep(forTimeInterval: 0.008)
    }
}
func click(_ point: CGPoint, twice: Bool = false) {
    CGWarpMouseCursorPosition(point)
    for count in 1...(twice ? 2 : 1) {
        for kind in [CGEventType.leftMouseDown, .leftMouseUp] {
            let event = CGEvent(mouseEventSource: nil, mouseType: kind, mouseCursorPosition: point, mouseButton: .left)
            event?.setIntegerValueField(.mouseEventClickState, value: Int64(count))
            event?.post(tap: .cghidEventTap)
            Thread.sleep(forTimeInterval: 0.015)
        }
    }
}
let request: Request
do { request = try JSONDecoder().decode(Request.self, from: FileHandle.standardInput.readDataToEndOfFile()) }
catch { fail("invalid_request") }
if request.action == "anchor-diagnostics" {
    anchorDiagnostics()
}
if request.action == "check-accessibility" {
    finish(["ok": true, "trusted": AXIsProcessTrusted()])
}
if request.action == "focus-existing" {
    // Look up an existing native window, never a contact search or editor.
    // Its AX identity is the locator; a fresh native ID is returned only
    // after focus and the on-screen window mapping have both been proved.
    guard AXIsProcessTrusted(), let target = request.target_title,
          !target.isEmpty, target.utf8.count <= 4096,
          !["微信", "WeChat", "设置", "Settings", "公众号"].contains(target),
          request.anchor == nil, request.text == nil, request.previous_text == nil,
          request.row == nil, request.delta == nil, request.shortcut == nil,
          request.x == nil, request.y == nil else { fail("existing_window_scope_invalid") }
    let applications = NSRunningApplication.runningApplications(withBundleIdentifier: "com.tencent.xinWeChat")
    guard applications.count == 1, let process = applications.first else { fail("wechat_process_ambiguous") }
    let pid = process.processIdentifier
    let app = AXUIElementCreateApplication(pid)
    AXUIElementSetMessagingTimeout(app, 0.08)
    let deadline = ProcessInfo.processInfo.systemUptime + 1.25
    if NSWorkspace.shared.frontmostApplication?.processIdentifier != pid {
        _ = process.activate(options: [])
        AXUIElementSetAttributeValue(app, kAXFrontmostAttribute as CFString, kCFBooleanTrue)
    }
    var selected: AXUIElement?
    var selectedInfo: AXWindowInfo?
    while ProcessInfo.processInfo.systemUptime < deadline {
        if let windows = attr(app, kAXWindowsAttribute) as? [AXUIElement], !windows.isEmpty, windows.count <= 96 {
            let infos = windows.map(axWindowInfo)
            if infos.allSatisfy({ candidate in
                guard let info = candidate else { return false }
                return info.minimized || info.bounds.width < 300 || info.bounds.height < 300 || !info.name.isEmpty
            }) {
                let named = windows.indices.filter { infos[$0]!.name == target && !infos[$0]!.minimized }
                if named.count > 1 { fail("detached_target_ambiguous") }
                guard let index = named.first else { finish(["ok": true, "found": false]) }
                selected = windows[index]
                selectedInfo = infos[index]!
                break
            }
        }
        RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.025))
    }
    guard let item = selected, var expected = selectedInfo,
          expected.bounds.width >= 300, expected.bounds.height >= 300,
          NSWorkspace.shared.frontmostApplication?.processIdentifier == pid else { fail("existing_window_inventory_unavailable") }
    AXUIElementSetAttributeValue(item, kAXMainAttribute as CFString, kCFBooleanTrue)
    AXUIElementSetAttributeValue(app, kAXFocusedWindowAttribute as CFString, item)
    AXUIElementSetAttributeValue(item, kAXFocusedAttribute as CFString, kCFBooleanTrue)
    AXUIElementPerformAction(item, kAXRaiseAction as CFString)
    // Two native chats can occupy the exact same rectangle. If the existing
    // target exposes a settable position, separate this uniquely named AX
    // window slightly, then prove the resulting one-to-one frame mapping.
    // This changes no text and never moves a window selected by coordinates.
    expected = separateOverlappingAXWindow(item, expected: expected, current: rawRows(), deadline: deadline,
                                           stillOwned: { true })
    while ProcessInfo.processInfo.systemUptime < deadline {
        guard let fresh = axWindowInfo(item) else {
            RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.025))
            continue
        }
        guard !fresh.minimized, sameFrame(fresh.bounds, expected.bounds),
              fresh.name.isEmpty || fresh.name == target else { fail("detached_target_changed") }
        if fresh.name.isEmpty {
            RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.025))
            continue
        }
        if let value = attr(app, kAXFocusedWindowAttribute), CFGetTypeID(value) == AXUIElementGetTypeID(),
           CFEqual(value, item), NSWorkspace.shared.frontmostApplication?.processIdentifier == pid {
            let inventory = rows()
            let named = inventory.filter { title($0) == target }
            if named.count > 1 { fail("detached_target_ambiguous") }
            if let row = named.first, let bounds = frame(row), sameFrame(bounds, expected.bounds),
               let windows = attr(app, kAXWindowsAttribute) as? [AXUIElement] {
                let infos = windows.map(axWindowInfo)
                let strictInfos = infos.compactMap { $0 }
                let uniqueFrame = uniqueAXWindowTitle(for: bounds,
                    cgFrames: inventory.compactMap(frame), axWindows: strictInfos,
                    inventoryComplete: infos.count == strictInfos.count) == target
                let focused = uniqueFrame ? nil : focusedWindowTitle(app: app, pid: pid, windows: windows,
                    infos: strictInfos, current: inventory, inventoryComplete: infos.count == strictInfos.count,
                    deadline: deadline)
                if infos.allSatisfy({ $0 != nil }),
                   uniqueFrame || (focused?.identifier == windowID(row) && focused?.name == target) {
                    finish(["ok": true, "found": true,
                        "anchor": ["window_id": windowID(row), "title": target,
                                   "bounds": [bounds.minX, bounds.minY, bounds.width, bounds.height]]])
                }
            }
        }
        RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.025))
    }
    fail("existing_window_focus_unavailable")
}
if request.action == "maintenance-ready" {
    let events: [CGEventType] = [.mouseMoved, .leftMouseDown, .rightMouseDown, .keyDown]
    let idle = events.map { CGEventSource.secondsSinceLastEventType(.hidSystemState, eventType: $0) }.min() ?? 0
    finish(["ok": true, "ready": idle >= 5 && NSWorkspace.shared.frontmostApplication?.bundleIdentifier == "com.tencent.xinWeChat"])
}
if request.action == "windows" || request.action == "startup-windows" {
    let current = rows()
    let windows: [[String: Any]] = current.compactMap { row in
        guard let rect = frame(row), rect.width >= 300, rect.height >= 300 else { return nil }
        return ["window_id": windowID(row), "title": title(row), "bounds": [rect.minX, rect.minY, rect.width, rect.height]]
    }
    if request.action == "startup-windows", !AXIsProcessTrusted() {
        let names = windows.compactMap { $0["title"] as? String }
        if names.contains(""), !names.contains(where: { ["微信", "WeChat", "文件传输助手"].contains($0) }) {
            fail("startup_accessibility_denied")
        }
    }
    finish(["ok": true, "windows": windows])
}
guard let anchor = request.anchor, anchor.window_id > 0, !anchor.title.isEmpty,
      anchor.bounds.count == 4, anchor.bounds.allSatisfy({ $0.isFinite && abs($0) < 100000 }),
      anchor.bounds[2] >= 300, anchor.bounds[3] >= 300 else { fail("invalid_anchor") }
let rect = CGRect(x: anchor.bounds[0], y: anchor.bounds[1], width: anchor.bounds[2], height: anchor.bounds[3])
func failWindowSnapshot(_ reason: String, current: [[String: Any]]) -> Never {
    let snapshot = windowFailureSnapshot(
        expected: WindowSnapshotEntry(identifier: anchor.window_id, name: anchor.title, bounds: rect),
        current: current.map { WindowSnapshotEntry(identifier: windowID($0), name: title($0), bounds: frame($0)) },
        action: request.action, stage: windowSnapshotStage,
        elapsedMilliseconds: Int(max(0, min(600, ProcessInfo.processInfo.systemUptime-helperStarted))*1000))
    fail(reason, failureSnapshot: snapshot)
}
func windowSnapshot() -> (row: [String: Any], stack: [[String: Any]]) {
    // Opening a Qt chat can briefly invalidate its accessibility metadata in
    // the next helper process as well. Retry reads only, while ID/PID/frame
    // remain pinned. No action may use the pending (untitled) sample.
    let applications = NSRunningApplication.runningApplications(withBundleIdentifier: "com.tencent.xinWeChat")
    guard applications.count == 1, let pid = applications.first?.processIdentifier else {
        failWindowSnapshot("detached_target_changed", current: rows())
    }
    let deadline = ProcessInfo.processInfo.systemUptime + 0.65
    while true {
        let current = rows()
        let matches = current.filter { windowID($0) == anchor.window_id }
        let row = matches.first
        switch activationSnapshotResolution(idMatches: matches.count,
            ownerMatches: row.flatMap { $0[kCGWindowOwnerPID as String] as? NSNumber }?.int32Value == pid,
            boundsMatch: row.flatMap(frame).map({ sameFrame($0, rect) }) == true,
            currentTitle: row.map(title) ?? "", expectedTitle: anchor.title,
            titleMatches: current.filter { title($0) == anchor.title }.count,
            now: ProcessInfo.processInfo.systemUptime, deadline: deadline) {
        case .ready: return (row!, current)
        case .changed: failWindowSnapshot("detached_target_changed", current: current)
        case .unavailable: failWindowSnapshot("detached_metadata_unavailable", current: current)
        case .pending: RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.025))
        }
    }
}

// Activation uses its own total deadline. Pending reads never authorize input;
// native identity, owner and frame still must match on every sample.
func activationWindowSnapshot(pid: pid_t, deadline: TimeInterval) -> (row: [String: Any], stack: [[String: Any]])? {
    let current = rows(deadline: deadline)
    let matching = current.filter { windowID($0) == anchor.window_id }
    let row = matching.first
    let resolution = activationSnapshotResolution(idMatches: matching.count,
        ownerMatches: row.flatMap { $0[kCGWindowOwnerPID as String] as? NSNumber }?.int32Value == pid,
        boundsMatch: row.flatMap(frame).map({ sameFrame($0, rect) }) == true,
        currentTitle: row.map(title) ?? "", expectedTitle: anchor.title,
        titleMatches: current.filter { title($0) == anchor.title }.count,
        now: ProcessInfo.processInfo.systemUptime, deadline: deadline)
    switch resolution {
    case .ready: return (row!, current)
    case .pending: return nil
    case .changed: failWindowSnapshot("detached_target_changed", current: current)
    case .unavailable: failWindowSnapshot("detached_ax_unavailable", current: current)
    }
}

enum FocusProof: String {
    case ready
    case application = "detached_focus_application"
    case windowOrder = "detached_focus_window_order"
    case accessibility = "detached_focus_accessibility"
}

func focusProof(_ row: [String: Any], _ stack: [[String: Any]]) -> FocusProof {
    let pid = (row[kCGWindowOwnerPID as String] as! NSNumber).int32Value
    guard NSWorkspace.shared.frontmostApplication?.processIdentifier == pid else { return .application }
    // Ignore small WeChat tool windows in the stack. The exact AX focus below
    // and a separate point hit test still protect the actual keyboard/click.
    let topChat = stack.first { frame($0).map { $0.width >= 300 && $0.height >= 300 } == true }
    guard topChat.map(windowID) == anchor.window_id else { return .windowOrder }
    let application = AXUIElementCreateApplication(pid)
    guard let focused = attr(application, kAXFocusedWindowAttribute), CFGetTypeID(focused) == AXUIElementGetTypeID(),
          let info = axWindowInfo(focused as! AXUIElement), !info.minimized,
          info.name == anchor.title, sameFrame(info.bounds, rect) else { return .accessibility }
    return .ready
}

func exactWindow(_ needFront: Bool = true) -> [String: Any] {
    let (row, stack) = windowSnapshot()
    if needFront && focusProof(row, stack) != .ready { fail("detached_focus_changed") }
    return row
}

func topWindowAt(_ point: CGPoint) -> Int? {
    visibleWindowAt(point).map(windowID)
}

func waitForFocus(_ seconds: TimeInterval, allowTitleClick: Bool, expectedPID: pid_t) -> FocusProof {
    let deadline = ProcessInfo.processInfo.systemUptime + seconds
    let bar = CGPoint(x: rect.midX, y: rect.minY+14)
    var clicked = false
    var proof: FocusProof
    repeat {
        windowSnapshotStage = .activateWaitFocus
        guard let (row, stack) = activationWindowSnapshot(pid: expectedPID, deadline: deadline) else {
            RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.025))
            continue
        }
        proof = focusProof(row, stack)
        // Qt can report an AX window before its native input focus settles.
        // A title-bar click is allowed only on the verified exposed window.
        if allowTitleClick, !clicked, proof != .application, topWindowAt(bar) == anchor.window_id {
            click(bar)
            clicked = true
        } else if proof == .ready {
            return .ready
        }
        RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.025))
    } while ProcessInfo.processInfo.systemUptime < deadline
    windowSnapshotStage = .activateFinalFocus
    guard let (row, stack) = activationWindowSnapshot(pid: expectedPID, deadline: deadline) else {
        fail("detached_ax_unavailable")
    }
    return focusProof(row, stack)
}

// BEGIN PURE AX ANCHOR RESOLUTION
enum AXAnchorResolution: String {
    case retry, ready, ambiguous, unavailable
}
func axAnchorResolution(candidateCount: Int, inventoryComplete: Bool,
                        now: TimeInterval, deadline: TimeInterval) -> AXAnchorResolution {
    if candidateCount > 1 { return .ambiguous }
    if now >= deadline { return .unavailable }
    if candidateCount == 1 && inventoryComplete { return .ready }
    return .retry
}
// END PURE AX ANCHOR RESOLUTION

func activateAnchor() {
    let deadline = ProcessInfo.processInfo.systemUptime + activationMetadataBudget(windowCount: rawRows().count)
    let processes = NSRunningApplication.runningApplications(withBundleIdentifier: "com.tencent.xinWeChat")
    guard processes.count == 1, let process = processes.first else {
        failWindowSnapshot("detached_target_changed", current: rows())
    }
    let pid = process.processIdentifier
    windowSnapshotStage = .activateInitial
    _ = activationWindowSnapshot(pid: pid, deadline: deadline)
    let app = AXUIElementCreateApplication(pid)
    AXUIElementSetMessagingTimeout(app, 0.08)
    // Qt may not publish complete AX window metadata until its application is
    // active. Activation changes no editor contents and precedes candidate lookup.
    if NSWorkspace.shared.frontmostApplication?.processIdentifier != pid {
        NSRunningApplication(processIdentifier: pid)?.activate(options: [])
        AXUIElementSetAttributeValue(app, kAXFrontmostAttribute as CFString, kCFBooleanTrue)
    }
    var selected: AXUIElement?
    anchorLookup: while true {
        // Never wait against an obsolete CG identity/title/frame.
        windowSnapshotStage = .activateLookup
        guard activationWindowSnapshot(pid: pid, deadline: deadline) != nil else {
            RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.025))
            continue
        }
        let windows = attr(app, kAXWindowsAttribute) as? [AXUIElement]
        var complete = windows != nil && !(windows?.isEmpty ?? true) && (windows?.count ?? 0) <= 96
        var candidates: [AXUIElement] = []
        var namedCount = 0
        for window in (windows ?? []).prefix(96) {
            guard ProcessInfo.processInfo.systemUptime < deadline else { complete = false; break }
            AXUIElementSetMessagingTimeout(window, 0.06)
            if let info = axWindowInfo(window) {
                if !info.minimized && info.name == anchor.title { namedCount += 1 }
                if !info.minimized && info.name == anchor.title && sameFrame(info.bounds, rect) {
                    candidates.append(window)
                }
            } else {
                complete = false
            }
            if namedCount > 1 || candidates.count > 1 { fail("detached_ax_ambiguous") }
        }
        switch axAnchorResolution(candidateCount: candidates.count, inventoryComplete: complete,
                                  now: ProcessInfo.processInfo.systemUptime, deadline: deadline) {
        case .ready:
            guard let item = candidates.first else { fail("detached_ax_unavailable") }
            windowSnapshotStage = .activateBeforeRaise
            guard activationWindowSnapshot(pid: pid, deadline: deadline) != nil else {
                RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.025))
                continue anchorLookup
            }
            // A metadata gap may recur after candidate lookup. Reconfirm the
            // exact AX object before raising; pending never performs an action.
            guard let freshInfo = axWindowInfo(item) else { continue anchorLookup }
            if !freshInfo.name.isEmpty && freshInfo.name != anchor.title {
                failWindowSnapshot("detached_target_changed", current: rows())
            }
            guard !freshInfo.minimized, sameFrame(freshInfo.bounds, rect) else {
                failWindowSnapshot("detached_target_changed", current: rows())
            }
            guard freshInfo.name == anchor.title else {
                RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.025))
                continue anchorLookup
            }
            guard ProcessInfo.processInfo.systemUptime < deadline else { fail("detached_ax_unavailable") }
            selected = item
            break anchorLookup
        case .ambiguous: fail("detached_ax_ambiguous")
        case .unavailable: fail("detached_ax_unavailable")
        case .retry:
            RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.025))
        }
    }
    guard let item = selected else { fail("detached_ax_unavailable") }
    AXUIElementSetAttributeValue(item, kAXMainAttribute as CFString, kCFBooleanTrue)
    AXUIElementPerformAction(item, kAXRaiseAction as CFString)
    AXUIElementSetAttributeValue(item, kAXFocusedAttribute as CFString, kCFBooleanTrue)
    let proof = waitForFocus(0.65, allowTitleClick: true, expectedPID: pid)
    if proof != .ready { fail(proof.rawValue) }
}
if request.action == "activate" {
    activateAnchor()
    finish(["ok": true])
}
if request.action == "open-filehelper" {
    // Startup navigation only. This action has no clipboard or keyboard path.
    // WeChat exposes virtualized sidebar cells as session_item_<display name>.
    guard ["微信", "WeChat"].contains(anchor.title), request.text == nil, request.previous_text == nil,
          request.row == nil, request.delta == nil, request.shortcut == nil else { fail("startup_sidebar_unavailable") }
    guard AXIsProcessTrusted() else { fail("startup_accessibility_denied") }
    AXUIElementSetMessagingTimeout(AXUIElementCreateSystemWide(), 0.12)
    let deadline = ProcessInfo.processInfo.systemUptime + 6
    activateAnchor()
    windowSnapshotStage = .startupAfterActivate
    let main = exactWindow()
    guard let pid = (main[kCGWindowOwnerPID as String] as? NSNumber)?.int32Value else { fail("startup_sidebar_unavailable") }
    let app = AXUIElementCreateApplication(pid)
    let helper = "文件传输助手"
    let exactIdentifier = "session_item_" + helper
    let stableIdentifier = "session_item_filehelper"

    struct SidebarRow {
        let element: AXUIElement
        let identifier: String
        let bounds: CGRect
        var centre: CGPoint { CGPoint(x: bounds.midX, y: bounds.midY) }
    }

    func sidebarBounds(_ bounds: CGRect) -> Bool {
        bounds.width >= 24 && bounds.height >= 14 && bounds.height <= 160 &&
        bounds.minX >= rect.minX && bounds.maxX <= rect.minX + rect.width * 0.64 &&
        bounds.midX >= rect.minX + 30 && bounds.midY >= rect.minY + 45 && bounds.midY <= rect.maxY - 8
    }

    func focusedSidebarRows() -> [SidebarRow] {
        windowSnapshotStage = .startupSidebarInventory
        _ = exactWindow()
        guard let value = attr(app, kAXFocusedWindowAttribute), CFGetTypeID(value) == AXUIElementGetTypeID() else {
            fail("startup_sidebar_unavailable")
        }
        let window = value as! AXUIElement
        guard (attr(window, kAXTitleAttribute) as? String) == anchor.title,
              pointSize(window).map({ sameFrame($0, rect) }) == true else { fail("detached_focus_changed") }
        var pending = [(window, 0)]
        var visited = Set<CFHashCode>()
        var sidebar: [SidebarRow] = []
        while let (element, depth) = pending.popLast() {
            guard ProcessInfo.processInfo.systemUptime < deadline, visited.count < 320 else {
                fail("startup_filehelper_lookup_timeout")
            }
            guard visited.insert(CFHash(element)).inserted else { continue }
            let identifier = attr(element, kAXIdentifierAttribute) as? String ?? ""
            if identifier.hasPrefix("session_item_") {
                if let bounds = pointSize(element), sidebarBounds(bounds) {
                    sidebar.append(SidebarRow(element: element, identifier: identifier, bounds: bounds))
                }
                continue
            }
            // Skip the message pane and never retrieve titles from unrelated rows.
            if identifier == "chat_message_list" || depth >= 20 { continue }
            if let children = attr(element, kAXChildrenAttribute) as? [AXUIElement] {
                guard children.count <= 240, pending.count + children.count <= 400 else { fail("startup_filehelper_lookup_timeout") }
                pending.append(contentsOf: children.reversed().map { ($0, depth + 1) })
            }
        }
        return sidebar.sorted { $0.bounds.midY < $1.bounds.midY }
    }

    func isHelper(_ row: SidebarRow) -> Bool {
        guard row.identifier == exactIdentifier || row.identifier == stableIdentifier else { return false }
        let fullTitle = attr(row.element, kAXTitleAttribute) as? String
        if let fullTitle, !fullTitle.isEmpty {
            return (fullTitle.split(omittingEmptySubsequences: false, whereSeparator: \.isNewline).first ?? "") == helper
        }
        // A display-name row can prove the exact name by ID alone. For the
        // stable alias require title evidence to distinguish a same-named peer.
        return row.identifier == exactIdentifier
    }

    func pointIsInRow(_ row: SidebarRow) -> Bool {
        let point = row.centre
        var hit: AXUIElement?
        guard AXUIElementCopyElementAtPosition(app, Float(point.x), Float(point.y), &hit) == .success else { return false }
        for _ in 0..<8 {
            guard let hitElement = hit else { return false }
            if CFEqual(hitElement, row.element) {
                return (attr(row.element, kAXIdentifierAttribute) as? String) == row.identifier &&
                    pointSize(row.element).map({ sameFrame($0, row.bounds) }) == true
            }
            guard let parent = attr(hitElement, kAXParentAttribute), CFGetTypeID(parent) == AXUIElementGetTypeID() else { return false }
            hit = (parent as! AXUIElement)
        }
        return false
    }

    func openIfVisible(_ sidebar: [SidebarRow]) {
        let named = sidebar.filter { $0.identifier == exactIdentifier || $0.identifier == stableIdentifier }
        let matches = named.filter(isHelper)
        if matches.count > 1 { fail("startup_sidebar_ambiguous") }
        guard let match = matches.first else { return }
        windowSnapshotStage = .startupBeforeRowHit
        _ = exactWindow()
        guard pointIsInRow(match), isHelper(match), ProcessInfo.processInfo.systemUptime < deadline else {
            fail("startup_sidebar_changed")
        }
        windowSnapshotStage = .startupBeforeRowClick
        _ = exactWindow()
        click(match.centre, twice: true)
        let openedBy = min(deadline, ProcessInfo.processInfo.systemUptime + 0.7)
        repeat {
            let children = rows().filter { title($0) == helper }
            if children.count > 1 { fail("startup_sidebar_ambiguous") }
            if let child = children.first, windowID(child) != anchor.window_id,
               (child[kCGWindowOwnerPID as String] as? NSNumber)?.int32Value == pid,
               let bounds = frame(child), bounds.width >= 300, bounds.height >= 300 {
                finish(["ok": true, "settled": true])
            }
            Thread.sleep(forTimeInterval: 0.025)
        } while ProcessInfo.processInfo.systemUptime < openedBy
        fail("startup_filehelper_not_opened")
    }

    func wheel(_ sidebar: [SidebarRow], toTop: Bool) {
        windowSnapshotStage = .startupBeforeScroll
        _ = exactWindow()
        // Scroll at an AX-hit-tested session cell, never at a guessed sidebar
        // coordinate. Use an overlapping viewport step when descending.
        let middle = sidebar.count / 2
        let options = Array(sidebar.dropFirst(middle).prefix(3)) + Array(sidebar.prefix(3))
        guard let probe = options.first(where: pointIsInRow) else { fail("startup_sidebar_unavailable") }
        let low = sidebar.first?.bounds.minY ?? probe.bounds.minY
        let high = sidebar.last?.bounds.maxY ?? probe.bounds.maxY
        let pixels = Int32(max(35, min(rect.height * 0.60, (high - low) * 0.66)))
        var remaining = toTop ? Int32(72) : pixels
        while remaining > 0 {
            guard ProcessInfo.processInfo.systemUptime < deadline else { fail("startup_filehelper_lookup_timeout") }
            guard NSWorkspace.shared.frontmostApplication?.processIdentifier == pid else { fail("detached_focus_changed") }
            let step = toTop ? Int32(1) : min(100, remaining)
            guard let event = CGEvent(scrollWheelEvent2Source: nil, units: toTop ? .line : .pixel,
                                      wheelCount: 1, wheel1: toTop ? 1200 : -step, wheel2: 0, wheel3: 0) else {
                fail("startup_sidebar_unavailable")
            }
            event.location = probe.centre
            event.post(tap: .cghidEventTap)
            remaining -= step
            Thread.sleep(forTimeInterval: toTop ? 0.006 : 0.012)
        }
        Thread.sleep(forTimeInterval: 0.12)
    }

    var sidebar = focusedSidebarRows()
    openIfVisible(sidebar)
    wheel(sidebar, toTop: true)
    var previous: [String] = []
    var unchanged = 0
    for page in 0..<9 {
        sidebar = focusedSidebarRows()
        openIfVisible(sidebar)
        let signature = sidebar.map { "\($0.identifier)@\(Int($0.bounds.midY))" }
        unchanged = signature == previous ? unchanged + 1 : 0
        if unchanged >= 2 || page == 8 { break }
        previous = signature
        wheel(sidebar, toTop: false)
    }
    fail("startup_sidebar_not_found")
}
if request.action == "open-filehelper-point" || request.action == "startup-scroll" {
    guard ["微信", "WeChat"].contains(anchor.title), let x = request.x, let y = request.y,
          (0.065...0.50).contains(x), (0.085...0.985).contains(y),
          request.text == nil, request.previous_text == nil, request.shortcut == nil, request.row == nil
    else { fail("startup_sidebar_unavailable") }
    let point = CGPoint(x: rect.minX + x * rect.width, y: rect.minY + y * rect.height)
    _ = exactWindow()
    guard topWindowAt(point) == anchor.window_id else { fail("startup_sidebar_changed") }
    if request.action == "open-filehelper-point" {
        guard request.delta == nil else { fail("startup_sidebar_unavailable") }
        click(point, twice: true)
    } else {
        guard let delta = request.delta, delta == 1200 || (-800 ... -35).contains(delta) else {
            fail("startup_sidebar_unavailable")
        }
        let toTop = delta == 1200
        var remaining = toTop ? Int32(72) : -delta
        while remaining > 0 {
            guard NSWorkspace.shared.frontmostApplication?.bundleIdentifier == "com.tencent.xinWeChat" else {
                fail("detached_focus_changed")
            }
            let step = toTop ? Int32(1) : min(100, remaining)
            guard let event = CGEvent(scrollWheelEvent2Source: nil, units: toTop ? .line : .pixel,
                                      wheelCount: 1, wheel1: toTop ? 1200 : -step, wheel2: 0, wheel3: 0)
            else { fail("startup_sidebar_unavailable") }
            event.location = point
            event.post(tap: .cghidEventTap)
            remaining -= step
            Thread.sleep(forTimeInterval: toTop ? 0.006 : 0.012)
        }
    }
    finish(["ok": true])
}
_ = exactWindow()
if request.action == "verify" { finish(["ok": true]) }
if request.action == "close-created" || request.action == "close-idle" {
    guard !["微信", "WeChat", "设置"].contains(anchor.title) else { fail("close_scope_invalid") }
    let row = exactWindow()
    let app = AXUIElementCreateApplication((row[kCGWindowOwnerPID as String] as! NSNumber).int32Value)
    if request.action == "close-idle" {
        click(CGPoint(x: rect.minX+rect.width*0.55, y: rect.minY+rect.height*0.84))
        _ = exactWindow()
        guard let value = attr(app, kAXFocusedUIElementAttribute), CFGetTypeID(value) == AXUIElementGetTypeID() else { fail("detached_idle_unproven") }
        let editor = value as! AXUIElement
        guard let role = attr(editor, kAXRoleAttribute) as? String,
              [kAXTextAreaRole, kAXTextFieldRole].contains(role),
              let text = attr(editor, kAXValueAttribute) as? String, text.isEmpty,
              (attr(editor, kAXChildrenAttribute) as? [AXUIElement] ?? []).isEmpty else { fail("detached_idle_user_draft") }
        _ = exactWindow()
    }
    let candidates = (attr(app, kAXWindowsAttribute) as? [AXUIElement] ?? []).filter {
        (attr($0, kAXTitleAttribute) as? String) == anchor.title && pointSize($0).map({sameFrame($0, rect)}) == true
    }
    guard candidates.count == 1, let item = candidates.first,
          let button = attr(item, kAXCloseButtonAttribute), CFGetTypeID(button) == AXUIElementGetTypeID() else { fail("close_view_unavailable") }
    let closeButton = button as! AXUIElement
    let closeFrame = pointSize(closeButton)
    AXUIElementSetMessagingTimeout(closeButton, 0.25)
    let pressed = AXUIElementPerformAction(closeButton, kAXPressAction as CFString)
    func waitGone() -> Bool {
        let deadline = Date().addingTimeInterval(0.6)
        repeat {
            if !rows().contains(where: { windowID($0) == anchor.window_id }) { return true }
            Thread.sleep(forTimeInterval: 0.01)
        } while Date() < deadline
        return false
    }
    if waitGone() { finish(["ok": true, "closed": true]) }
    if pressed != .success, let closeFrame,
       closeFrame.width > 0, closeFrame.height > 0, closeFrame.width <= 64, closeFrame.height <= 64,
       rect.contains(CGPoint(x: closeFrame.midX, y: closeFrame.midY)), closeFrame.midY < rect.minY+50 {
        // Use the observed native close control when Qt rejects AXPress. The
        // exact window/focus proof is repeated before this bounded fallback.
        _ = exactWindow()
        click(CGPoint(x: closeFrame.midX, y: closeFrame.midY))
        if waitGone() { finish(["ok": true, "closed": true]) }
    }
    fail("close_view_unavailable")
}
if request.action == "open-row" {
    guard ["微信", "WeChat"].contains(anchor.title), let index = request.row, index >= 0,
          83 + Double(index)*65 < rect.height-15 else { fail("sidebar_row_invalid") }
    let beforeRows = rawRows()
    let beforeIDs = beforeRows.map(windowID)
    let before = Set(beforeIDs)
    var newWindowApp: AXUIElement?
    var newWindowPID: pid_t?
    var beforeAX: [AXUIElement] = []
    let applications = NSRunningApplication.runningApplications(withBundleIdentifier: "com.tencent.xinWeChat")
    if AXIsProcessTrusted(), applications.count == 1, let process = applications.first,
       beforeRows.filter({ windowID($0) == anchor.window_id &&
           ($0[kCGWindowOwnerPID as String] as? NSNumber)?.int32Value == process.processIdentifier }).count == 1 {
        let app = AXUIElementCreateApplication(process.processIdentifier)
        AXUIElementSetMessagingTimeout(app, 0.08)
        if let windows = attr(app, kAXWindowsAttribute) as? [AXUIElement], !windows.isEmpty, windows.count <= 96 {
            newWindowApp = app
            newWindowPID = process.processIdentifier
            beforeAX = windows
        }
    }
    click(CGPoint(x: rect.minX + min(180, rect.width*0.22), y: rect.minY+83+Double(index)*65), twice: true)
    let deadline = ProcessInfo.processInfo.systemUptime + 0.8
    var nudgeAttempted = false
    var lastID: Int?
    var lastTitle: String?
    var lastFrame: CGRect?
    var stableSince = ProcessInfo.processInfo.systemUptime
    repeat {
        var rawCurrent = rawRows()
        let newIDs = rawCurrent.filter { !before.contains(windowID($0)) }.map(windowID)
        if newIDs.count > 1 { finish(["ok": true, "settled": false]) }
        if !nudgeAttempted, let app = newWindowApp, let pid = newWindowPID,
           let created = createdWindowForNudge(app: app, pid: pid, beforeCGIDs: beforeIDs,
               beforeAX: beforeAX, current: rawCurrent, deadline: deadline) {
            // Only this click's unique new, focused AX object may move. Re-read
            // the complete identity proof immediately before changing position.
            nudgeAttempted = true
            _ = separateOverlappingAXWindow(created.item, expected: created.info, current: rawCurrent,
                deadline: deadline, stillOwned: {
                    guard let fresh = createdWindowForNudge(app: app, pid: pid, beforeCGIDs: beforeIDs,
                        beforeAX: beforeAX, current: rawRows(), deadline: deadline) else { return false }
                    return fresh.windowID == created.windowID && CFEqual(fresh.item, created.item) &&
                        fresh.info.name == created.info.name && sameFrame(fresh.info.bounds, created.info.bounds)
                })
            rawCurrent = rawRows()
        }
        let current = fillMissingWindowTitles(rawCurrent)
        let created = current.filter { row in
            guard let bounds = frame(row) else { return false }
            return !before.contains(windowID(row)) && !title(row).isEmpty && bounds.width >= 300 && bounds.height >= 300
        }
        if created.count > 1 { finish(["ok": true, "settled": false]) }
        let existing = newIDs.isEmpty ? current.first.flatMap { row -> [String: Any]? in
            guard windowID(row) != anchor.window_id,
                  !["", "微信", "WeChat", "设置"].contains(title(row)),
                  let bounds = frame(row), bounds.width >= 300, bounds.height >= 300 else { return nil }
            return row
        } : nil
        let candidate = created.first ?? existing
        if let candidate, let bounds = frame(candidate) {
            let same = lastID == windowID(candidate) && lastTitle == title(candidate) && lastFrame.map {
                abs($0.minX-bounds.minX) < 0.5 && abs($0.minY-bounds.minY) < 0.5 &&
                abs($0.width-bounds.width) < 0.5 && abs($0.height-bounds.height) < 0.5
            } == true
            if !same { stableSince = ProcessInfo.processInfo.systemUptime }
            lastID = windowID(candidate)
            lastTitle = title(candidate)
            lastFrame = bounds
            if same && ProcessInfo.processInfo.systemUptime-stableSince >= 0.08 {
                if !before.contains(windowID(candidate)) {
                    guard let app = newWindowApp, let pid = newWindowPID,
                          let fresh = createdWindowForNudge(app: app, pid: pid, beforeCGIDs: beforeIDs,
                              beforeAX: beforeAX, current: rawCurrent, deadline: deadline),
                          fresh.windowID == windowID(candidate), fresh.info.name == title(candidate),
                          uniqueAXWindowTitle(for: bounds, cgFrames: current.compactMap(frame),
                              axWindows: fresh.infos, inventoryComplete: true) == title(candidate)
                    else {
                        Thread.sleep(forTimeInterval: 0.015)
                        continue
                    }
                }
                finish(["ok": true, "settled": true])
            }
        } else {
            lastID = nil
            lastTitle = nil
            lastFrame = nil
            stableSince = ProcessInfo.processInfo.systemUptime
        }
        Thread.sleep(forTimeInterval: 0.015)
    } while ProcessInfo.processInfo.systemUptime < deadline
    finish(["ok": true, "settled": false])
}
if request.action == "scroll" {
    guard ["微信", "WeChat"].contains(anchor.title), let delta = request.delta, abs(Int64(delta)) <= 2000 else { fail("sidebar_scroll_invalid") }
    let point = CGPoint(x: rect.minX + min(180, rect.width*0.22), y: rect.midY)
    CGWarpMouseCursorPosition(point)
    var remaining = delta
    while remaining != 0 {
        let step = max(-100, min(100, remaining))
        let event = CGEvent(scrollWheelEvent2Source: nil, units: .pixel, wheelCount: 1, wheel1: step, wheel2: 0, wheel3: 0)
        event?.location = point; event?.post(tap: .cghidEventTap)
        remaining -= step
        Thread.sleep(forTimeInterval: 0.01)
    }
    finish(["ok": true])
}
if request.action == "scroll-top" {
    guard ["微信", "WeChat"].contains(anchor.title) else { fail("sidebar_scroll_invalid") }
    let point = CGPoint(x: rect.minX + min(180, rect.width*0.22), y: rect.midY)
    CGWarpMouseCursorPosition(point)
    // Qt clamps a single wheel event. A bounded burst reaches the start even
    // with a long pinned section; only cold discovery pays this cost.
    for _ in 0..<120 {
        let event = CGEvent(scrollWheelEvent2Source: nil, units: .line, wheelCount: 1, wheel1: 1200, wheel2: 0, wheel3: 0)
        event?.location = point; event?.post(tap: .cghidEventTap)
        Thread.sleep(forTimeInterval: 0.008)
    }
    finish(["ok": true])
}
guard ["prepare", "send", "clear-owned"].contains(request.action), !["微信", "WeChat"].contains(anchor.title),
      let text = request.text, !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
      text.utf8.count <= 12000 else { fail("invalid_text_action") }
let pasteboard = NSPasteboard.general
let saved = (pasteboard.pasteboardItems ?? []).map { item in
    Dictionary(uniqueKeysWithValues: item.types.compactMap { type in item.data(forType: type).map { (type, $0) } })
}
func restoreClipboard() {
    pasteboard.clearContents()
    let items: [NSPasteboardItem] = saved.map { values in
        let item = NSPasteboardItem()
        for (type, data) in values { item.setData(data, forType: type) }
        return item
    }
    pasteboard.writeObjects(items)
}
onFailure = restoreClipboard
func stopEditor(_ reason: String) -> Never { fail(reason) }
func readEditor() -> String? {
    let sentinel = "wxbot-input-" + UUID().uuidString
    pasteboard.clearContents(); pasteboard.setString(sentinel, forType: .string)
    key(0, .maskCommand); key(8, .maskCommand)
    let deadline = Date().addingTimeInterval(0.22)
    var value = pasteboard.string(forType: .string)
    while value == sentinel && Date() < deadline {
        Thread.sleep(forTimeInterval: 0.015)
        value = pasteboard.string(forType: .string)
    }
    key(124)
    if value == sentinel { return "" }
    return value
}
if request.action == "clear-owned" {
    let editor = CGPoint(x: rect.minX+rect.width*0.55, y: rect.minY+rect.height*0.84)
    guard topWindowAt(editor) == anchor.window_id else { stopEditor("detached_focus_changed") }
    click(editor)
    guard readEditor() == text else { stopEditor("detached_user_draft") }
    _ = exactWindow()
    key(0, .maskCommand); key(51)
    restoreClipboard()
    finish(["ok": true])
}
if request.action == "prepare" {
    let editor = CGPoint(x: rect.minX+rect.width*0.55, y: rect.minY+rect.height*0.84)
    guard topWindowAt(editor) == anchor.window_id else { stopEditor("detached_focus_changed") }
    click(editor)
    _ = exactWindow()
    guard let existing = readEditor() else { stopEditor("detached_nontext_draft") }
    if !existing.isEmpty && existing != text && existing != request.previous_text { stopEditor("detached_user_draft") }
    if existing != text {
        _ = exactWindow()
        pasteboard.clearContents(); pasteboard.setString(text, forType: .string)
        if !existing.isEmpty { key(0, .maskCommand) }
        key(9, .maskCommand)
        Thread.sleep(forTimeInterval: 0.06)
    }
    guard readEditor() == text else { stopEditor("detached_input_mismatch") }
    _ = exactWindow()
    restoreClipboard()
    finish(["ok": true, "input_matched": true, "inserted": existing != text])
}
guard request.shortcut == "enter" || request.shortcut == "command-enter" else { stopEditor("send_shortcut_unconfirmed") }
guard readEditor() == text else { stopEditor("detached_input_mismatch") }
_ = exactWindow()
// This is the sole send action. No fallback key/button and no blind resend.
key(36, request.shortcut == "command-enter" ? .maskCommand : [])
restoreClipboard()
finish(["ok": true, "attempted": true])
