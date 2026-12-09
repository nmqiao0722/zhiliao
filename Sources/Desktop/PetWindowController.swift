import AppKit
import SwiftUI

enum PetWindowGeometry {
    static func clamped(_ rect: NSRect, to visible: NSRect, inset: CGFloat = 8) -> NSRect {
        PetPlacement.clamped(rect, to: visible, inset: inset)
    }
    static func replyFrame(near pet: NSRect, size: NSSize, visible: NSRect) -> NSRect {
        let x = pet.minX - size.width - 10 >= visible.minX + 8 ? pet.minX - size.width - 10 : pet.maxX + 10
        return clamped(NSRect(x: x, y: pet.midY - size.height / 2, width: size.width, height: size.height), to: visible)
    }
    static func nearestScreen(to point: NSPoint, frames: [NSRect]) -> Int? {
        PetPlacement.nearestScreen(to: point, frames: frames)
    }
}

private final class CompanionPanel: NSPanel {
    override var canBecomeKey: Bool { false }
    override var canBecomeMain: Bool { false }
}

private final class ReplyPanel: NSPanel {
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { false }
}

private final class PetDragView: NSHostingView<AnyView> {
    var onClick: (() -> Void)?
    var onMove: ((NSPoint) -> Void)?
    var onDragEnd: (() -> Void)?
    var statusDescription: (() -> String)?
    var makeShortcutMenu: (() -> NSMenu?)?
    override func hitTest(_ point: NSPoint) -> NSView? { bounds.contains(point) ? self : nil }
    override var acceptsFirstResponder: Bool { false }
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
    override func isAccessibilityElement() -> Bool { true }
    override func accessibilityRole() -> NSAccessibility.Role? { .button }
    override func accessibilityLabel() -> String? { "春秋蝉桌宠，点击展开回复，右键打开快捷菜单，拖动改变位置" }
    override func accessibilityValue() -> Any? { statusDescription?() }
    override func accessibilityChildren() -> [Any]? { [] }
    override func rightMouseDown(with event: NSEvent) {
        guard let menu = makeShortcutMenu?() else { return }
        NSMenu.popUpContextMenu(menu, with: event, for: self)
    }
    override func mouseDown(with event: NSEvent) {
        if event.modifierFlags.contains(.control) {
            rightMouseDown(with: event)
            return
        }
        guard let window else { return }
        let start = window.frame.origin
        // Native window dragging keeps tracking correct across screens and event coalescing.
        window.performDrag(with: event)
        let end = window.frame.origin
        if abs(end.x - start.x) + abs(end.y - start.y) > 3 {
            onMove?(end); onDragEnd?()
        } else { onClick?() }
    }
    override func accessibilityPerformPress() -> Bool { onClick?(); return true }
    override func accessibilityPerformShowMenu() -> Bool {
        guard let menu = makeShortcutMenu?() else { return false }
        return menu.popUp(positioning: nil, at: NSPoint(x: bounds.midX, y: bounds.midY), in: self)
    }
}

@MainActor
final class PetWindowController: NSObject {
    private let pet: NSPanel
    private let reply: ReplyPanel
    private let defaults = UserDefaults.standard
    private let positionKey = "cn.zhiliao.public.preview.pet-position"
    private let petSize = NSSize(width: 156, height: 174)
    private var movingPet = false
    var isReplyVisible: Bool { reply.isVisible }
    var onReplyVisibility: ((Bool) -> Void)?

    init(petView: AnyView, replyView: AnyView, statusDescription: (() -> String)? = nil,
         makeShortcutMenu: (() -> NSMenu?)? = nil) {
        pet = CompanionPanel(contentRect: NSRect(x: 0, y: 0, width: 156, height: 174),
                      styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        reply = ReplyPanel(contentRect: NSRect(x: 0, y: 0, width: 384, height: 550),
                           styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        super.init()
        for panel in [pet, reply] {
            panel.backgroundColor = .clear; panel.isOpaque = false; panel.hasShadow = false
            panel.level = .floating; panel.hidesOnDeactivate = false; panel.isReleasedWhenClosed = false
            panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
            panel.isMovableByWindowBackground = false
            panel.animationBehavior = .none
        }
        pet.title = "春秋蝉桌宠"
        reply.title = "春秋蝉回复气泡"
        reply.becomesKeyOnlyIfNeeded = false
        let drag = PetDragView(rootView: petView)
        drag.statusDescription = statusDescription
        drag.makeShortcutMenu = makeShortcutMenu
        drag.onClick = { [weak self] in self?.toggleReply() }
        drag.onMove = { [weak self] origin in self?.movePet(to: origin) }
        drag.onDragEnd = { [weak self] in self?.savePosition() }
        pet.contentView = drag
        reply.contentView = NSHostingView(rootView: replyView)
        let initial = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1024, height: 768)
        var origin = NSPoint(x: initial.maxX - 176, y: initial.minY + 80)
        if let pair = defaults.array(forKey: positionKey) as? [Double], pair.count == 2,
           pair.allSatisfy(\.isFinite) { origin = NSPoint(x: pair[0], y: pair[1]) }
        movePet(to: origin)
        NotificationCenter.default.addObserver(self, selector: #selector(reflow),
                                               name: NSApplication.didChangeScreenParametersNotification, object: nil)
        NotificationCenter.default.addObserver(self, selector: #selector(petMoved), name: NSWindow.didMoveNotification, object: pet)
    }
    deinit { NotificationCenter.default.removeObserver(self) }
    func show() { reflow(); pet.orderFrontRegardless() }
    func hide() { hideReply(); pet.orderOut(nil) }
    // Opening a candidate is informational; an explicit edit action requests focus.
    func toggleReply() { if reply.isVisible { hideReply() } else { showReply() } }
    func showReply() {
        show(); placeReply(); reply.orderFrontRegardless(); onReplyVisibility?(true)
    }
    func hideReply() { reply.orderOut(nil); onReplyVisibility?(false) }
    func focusReplyForEditing() {
        showReply()
        NSApp.activate(ignoringOtherApps: true)
        reply.makeKeyAndOrderFront(nil)
    }
    func resetPosition() {
        guard let screen = NSScreen.main ?? NSScreen.screens.first else { return }
        movePet(to: PetPlacement.homeFrame(size: petSize, visible: screen.visibleFrame).origin)
        savePosition()
        show()
    }
    func moveToCorner(_ corner: Int) {
        guard let screen = screen(near: NSPoint(x: pet.frame.midX, y: pet.frame.midY)) else { return }
        let visible = screen.visibleFrame
        let left = corner == 0 || corner == 2
        let top = corner >= 2
        movePet(to: NSPoint(x: left ? visible.minX + 20 : visible.maxX - pet.frame.width - 20,
                            y: top ? visible.maxY - pet.frame.height - 20 : visible.minY + 20))
        savePosition()
    }
    private func screen(near point: NSPoint) -> NSScreen? {
        let screens = NSScreen.screens
        return PetWindowGeometry.nearestScreen(to: point, frames: screens.map(\.visibleFrame)).map { screens[$0] }
    }
    private func movePet(to origin: NSPoint) {
        let requested = NSRect(origin: origin, size: petSize)
        guard let frame = PetPlacement.recovered(requested, visibleFrames: NSScreen.screens.map(\.visibleFrame)) else { return }
        movingPet = true
        pet.setFrame(frame, display: true)
        movingPet = false
        if reply.isVisible { placeReply() }
    }
    private func placeReply() {
        guard let screen = screen(near: NSPoint(x: pet.frame.midX, y: pet.frame.midY)) else { return }
        reply.setFrame(PetWindowGeometry.replyFrame(near: pet.frame, size: NSSize(width: 384, height: 550), visible: screen.visibleFrame), display: true)
    }
    private func savePosition() { defaults.set([Double(pet.frame.minX), Double(pet.frame.minY)], forKey: positionKey) }
    @objc private func reflow() { movePet(to: pet.frame.origin); savePosition() }
    @objc private func petMoved() {
        guard !movingPet else { return }
        movePet(to: pet.frame.origin)
        savePosition()
    }
}
