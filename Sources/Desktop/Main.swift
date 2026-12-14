import AppKit
import SwiftUI
import Combine

@MainActor
final class DesktopPetDelegate: NSObject, NSApplicationDelegate {
    private var app: AppModel!
    private let replyUI = ReplyWorkspace()
    private let presence = PetPresence()
    private let navigation = WorkspaceNavigation()
    private let guide = FirstRunGuide()
    private var mainWindow: NSWindow!
    private var windows: PetWindowController!
    private var statusItem: NSStatusItem!
    private var statusPendingItem: NSMenuItem?
    private var displayedPendingCount: Int?
    private var subscriptions = Set<AnyCancellable>()
    private var observedActiveIDs = Set<String>()

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
        let identifier = Bundle.main.bundleIdentifier ?? "com.zhiliao.preview.v010"
        app = AppModel(tokenStore: KeychainTokenStore(service: identifier + ".control"))
        let reply = DesktopReplyView(app: app, model: app.cicada, workspace: replyUI, pet: presence,
                                    dismiss: { [weak self] in self?.windows.hideReply() },
                                    requestEditingFocus: { [weak self] in self?.windows.focusReplyForEditing() },
                                    openWorkspace: { [weak self] in self?.openWorkspace(.replies) },
                                    openPrompt: { [weak self] in self?.openWorkspace(.prompt) })
        windows = PetWindowController(petView: AnyView(DesktopPetView(model: app.cicada, presence: presence)),
                                      replyView: AnyView(reply),
                                      statusDescription: { [weak self] in
                                          guard let self else { return "陪伴中" }
                                          return DesktopPetView.statusDescription(for: self.app.cicada)
                                      },
                                      makeShortcutMenu: { [weak self] in self?.petShortcutMenu() })
        let workspace = MainWorkspaceView(app: app, pet: presence, navigation: navigation, replyUI: replyUI, guide: guide,
                                          showReplyBubble: { [weak self] in self?.expand() },
                                          focusEditing: { [weak self] in self?.showMain() })
        mainWindow = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1060, height: 740),
                              styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        mainWindow.title = identifier == "com.zhiliao.mactest.v010" ? "智了 · 本机测试版" : "智了 · 春秋蝉一体版"
        mainWindow.isReleasedWhenClosed = false
        mainWindow.contentMinSize = NSSize(width: 850, height: 580)
        let mainContent = NSHostingView(rootView: workspace)
        // Let the window own its size. Long prompt content scrolls inside it.
        mainContent.sizingOptions = []
        mainWindow.contentView = mainContent
        mainWindow.center()
        presence.onChange = { [weak self] enabled in
            guard let self else { return }
            if enabled && !self.guide.isPresented { self.windows.show() } else { self.windows.hide() }
        }
        installKeyboardMenu()
        installMenu()
        presence.$quietMotion.receive(on: RunLoop.main).sink { [weak self] _ in
            self?.refreshMotionMenuState()
        }.store(in: &subscriptions)
        NotificationCenter.default.publisher(for: .zhiliaoFindPet, object: presence).sink { [weak self] _ in
            self?.windows.resetPosition()
        }.store(in: &subscriptions)
        guide.$isPresented.dropFirst().receive(on: RunLoop.main).sink { [weak self] presented in
            guard let self else { return }
            if presented {
                self.windows.hideReply()
                self.windows.hide()
            } else if self.presence.enabled {
                self.windows.show()
            }
        }.store(in: &subscriptions)
        if presence.enabled && !guide.isPresented { windows.show() }
        showMain()
        app.cicada.$cards.receive(on: RunLoop.main).sink { [weak self] cards in
            guard let self else { return }
            self.updateStatusPendingCount()
            let current = Set(cards.filter { ["ready", "editing"].contains($0.state) }.map(\.id))
            let incoming = current.subtracting(self.observedActiveIDs)
            self.observedActiveIDs = current
            let usingWorkspace = NSApp.isActive && self.mainWindow.isVisible && !self.mainWindow.isMiniaturized
            if self.presence.enabled && self.presence.automaticallyShowsReplyBubble
                && !self.guide.isPresented && !usingWorkspace && !self.windows.isReplyVisible && !incoming.isEmpty {
                self.windows.showReply()
            }
        }.store(in: &subscriptions)
        app.$cloudConnected.dropFirst().removeDuplicates().sink { [weak self] connected in
            self?.replyUI.useDemo(!connected)
        }.store(in: &subscriptions)
        // The public preview starts offline. Connecting a real account must be
        // an explicit action; a fresh launch never imports a profile or reads keys.
        if CommandLine.arguments.contains("--live") {
            Task { await app.connectLocal() }
        }
    }

    private func installKeyboardMenu() {
        let main = NSMenu()
        let applicationItem = NSMenuItem()
        let application = NSMenu()
        let show = NSMenuItem(title: "显示智了主界面", action: #selector(showMain), keyEquivalent: "1")
        show.target = self; application.addItem(show)
        let pending = NSMenuItem(title: "查看待回复", action: #selector(showPendingReplies), keyEquivalent: "2")
        pending.target = self; application.addItem(pending); application.addItem(.separator())
        let help = NSMenuItem(title: "新手指引", action: #selector(showGuide), keyEquivalent: "")
        help.target = self; application.addItem(help)
        let quitItem = NSMenuItem(title: "退出智了", action: #selector(quit), keyEquivalent: "q")
        quitItem.target = self
        application.addItem(quitItem); applicationItem.submenu = application; main.addItem(applicationItem)
        let editItem = NSMenuItem(); editItem.title = "编辑"
        let edit = NSMenu(title: "编辑")
        for (title, action, key) in [("撤销", "undo:", "z"), ("剪切", "cut:", "x"), ("复制", "copy:", "c"), ("粘贴", "paste:", "v"), ("全选", "selectAll:", "a")] {
            edit.addItem(NSMenuItem(title: title, action: Selector(action), keyEquivalent: key))
        }
        editItem.submenu = edit; main.addItem(editItem)
        let petItem = NSMenuItem(); petItem.title = "春秋蝉"
        let petMenu = NSMenu(title: "春秋蝉")
        for (title, action) in [("显示桌宠", #selector(showPet)), ("隐藏桌宠", #selector(hidePet)), ("展开回复气泡", #selector(expand))] {
            let item = NSMenuItem(title: title, action: action, keyEquivalent: ""); item.target = self; petMenu.addItem(item)
        }
        addMotionItems(to: petMenu)
        let find = NSMenuItem(title: "找回春秋蝉", action: #selector(findPet), keyEquivalent: "")
        find.target = self; petMenu.addItem(find)
        let location = NSMenuItem(); location.title = "桌宠位置"; location.submenu = positionMenu(); petMenu.addItem(location)
        petItem.submenu = petMenu
        main.addItem(petItem)
        NSApp.mainMenu = main
    }

    private func positionMenu() -> NSMenu {
        let menu = NSMenu(title: "桌宠位置")
        for (index, title) in ["左下角", "右下角", "左上角", "右上角"].enumerated() {
            let item = NSMenuItem(title: title, action: #selector(position(_:)), keyEquivalent: "")
            item.target = self; item.tag = index; menu.addItem(item)
        }
        return menu
    }

    private func petShortcutMenu() -> NSMenu {
        let menu = NSMenu(title: "春秋蝉")
        menu.autoenablesItems = false
        @discardableResult
        func add(_ title: String, _ action: Selector) -> NSMenuItem {
            let item = NSMenuItem(title: title, action: action, keyEquivalent: "")
            item.target = self
            menu.addItem(item)
            return item
        }

        add("打开智了", #selector(showMain))
        add(pendingMenuTitle, #selector(showPendingReplies))
        add(windows.isReplyVisible ? "收起回复气泡" : "展开回复气泡", #selector(togglePetReplyBubble))
        let run = add(app.actionTitle, #selector(togglePetReplies))
        run.isEnabled = canTogglePetReplies
        menu.addItem(.separator())
        let quiet = add("安静模式", #selector(togglePetQuietMotion))
        quiet.state = presence.quietMotion ? .on : .off
        let popup = add("来信时弹出气泡", #selector(togglePetAutomaticPopup))
        popup.state = presence.automaticallyShowsReplyBubble ? .on : .off
        let position = NSMenuItem()
        position.title = "移动到"
        position.submenu = positionMenu()
        menu.addItem(position)
        menu.addItem(.separator())
        add("关闭桌宠", #selector(hidePet))
        return menu
    }

    private var canTogglePetReplies: Bool {
        !app.isBusy && (app.running || app.demoVisible || app.cloudConnected)
    }

    private func addMotionItems(to menu: NSMenu) {
        for (index, title) in ["灵动陪伴", "安静陪伴"].enumerated() {
            let item = NSMenuItem(title: title, action: #selector(setMotion(_:)), keyEquivalent: "")
            item.target = self; item.tag = index; menu.addItem(item)
        }
    }

    private func refreshMotionMenuState() {
        func update(_ menu: NSMenu?) {
            for item in menu?.items ?? [] {
                if item.action == #selector(setMotion(_:)) {
                    item.state = (item.tag == 1) == presence.quietMotion ? .on : .off
                }
                if let submenu = item.submenu { update(submenu) }
            }
        }
        update(NSApp.mainMenu); update(statusItem?.menu)
    }

    private func installMenu() {
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        if let url = Bundle.main.url(forResource: "cicada-pet", withExtension: "png"), let image = NSImage(contentsOf: url) {
            image.size = NSSize(width: 19, height: 17)
            image.isTemplate = false
            statusItem.button?.image = image
        }
        let menu = NSMenu()
        @discardableResult
        func add(_ title: String, _ action: Selector, _ key: String = "") -> NSMenuItem {
            let item = NSMenuItem(title: title, action: action, keyEquivalent: key)
            item.target = self; menu.addItem(item)
            return item
        }
        add("显示智了主界面", #selector(showMain))
        statusPendingItem = add(pendingMenuTitle, #selector(showPendingReplies))
        add("展开回复气泡", #selector(expand))
        add("显示桌宠", #selector(showPet))
        add("隐藏桌宠", #selector(hidePet))
        addMotionItems(to: menu)
        add("找回春秋蝉", #selector(findPet))
        let location = NSMenuItem(); location.title = "桌宠位置"; location.submenu = positionMenu(); menu.addItem(location)
        menu.addItem(.separator())
        add("刷新微信连接", #selector(refreshLocal))
        menu.addItem(.separator())
        add("退出智了", #selector(quit), "q")
        statusItem.menu = menu
        updateStatusPendingCount()
    }

    private var pendingMenuTitle: String {
        let count = app.cicada.pendingCount
        return count == 0 ? "查看待回复" : "查看待回复（\(count)）"
    }

    private func updateStatusPendingCount() {
        guard let button = statusItem.button else { return }
        let count = app.cicada.pendingCount
        guard displayedPendingCount != count else { return }
        displayedPendingCount = count
        statusPendingItem?.title = pendingMenuTitle
        statusItem.length = count > 0 ? NSStatusItem.variableLength : NSStatusItem.squareLength
        button.imagePosition = count > 0 ? .imageLeft : .imageOnly
        button.title = count == 0 ? "" : (count > 99 ? "99+" : String(count))
        button.toolTip = count == 0 ? "智了菜单" : "智了菜单，\(count) 条待回复"
        button.setAccessibilityLabel(button.toolTip)
    }

    @objc private func showMain() {
        if mainWindow.isMiniaturized { mainWindow.deminiaturize(nil) }
        mainWindow.makeKeyAndOrderFront(nil); NSApp.activate(ignoringOtherApps: true)
    }
    @objc private func showGuide() { guide.restart(); showMain() }
    @objc private func showPendingReplies() { openWorkspace(.replies) }
    @objc private func expand() { presence.enabled = true; windows.focusReplyForEditing() }
    @objc private func togglePetReplyBubble() {
        guard presence.enabled, !guide.isPresented else { return }
        windows.toggleReply()
    }
    @objc private func togglePetReplies() {
        guard canTogglePetReplies else { return }
        app.toggleRunning()
    }
    @objc private func togglePetQuietMotion() { presence.quietMotion.toggle() }
    @objc private func togglePetAutomaticPopup() { presence.automaticallyShowsReplyBubble.toggle() }
    private func openWorkspace(_ section: WorkspaceSection) {
        if section == .replies { navigation.openReplies() }
        else { navigation.selection = section }
        windows.hideReply()
        showMain()
    }
    @objc private func showPet() { presence.enabled = true; windows.show() }
    @objc private func hidePet() { presence.enabled = false; windows.hide() }
    @objc private func setMotion(_ sender: NSMenuItem) { presence.quietMotion = sender.tag == 1 }
    @objc private func findPet() { presence.findPet() }
    @objc private func position(_ sender: NSMenuItem) { presence.enabled = true; windows.moveToCorner(sender.tag); windows.show() }
    @objc private func demo() {
        guard app.isDemo else { expand(); return }
        if !app.running { app.toggleRunning() }
        app.cicada.simulate()
        if presence.enabled { windows.showReply() }
    }
    @objc private func refreshLocal() {
        Task {
            if app.cloudConnected { await app.refreshCloud() } else { await app.connectLocal() }
        }
    }
    @objc private func quit() { NSApp.terminate(nil) }
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard app?.localConnected == true else { return .terminateNow }
        Task { await app.shutdownLocal(); sender.reply(toApplicationShouldTerminate: true) }
        return .terminateLater
    }
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool { showMain(); return false }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }
}

@main
@MainActor
struct DesktopPetMain {
    static func main() {
        let application = NSApplication.shared
        let delegate = DesktopPetDelegate()
        application.delegate = delegate
        withExtendedLifetime(delegate) { application.run() }
    }
}
