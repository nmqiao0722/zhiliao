import SwiftUI
import AppKit

enum WorkspaceSection: String, CaseIterable, Identifiable {
    case overview, chats, contacts, replies, growth, prompt, connection
    var id: String { rawValue }
    var title: String {
        switch self {
        case .overview: return "首页"
        case .chats: return "会话"
        case .contacts: return "联系人"
        case .replies: return "待回复"
        case .growth: return "表达库"
        case .prompt: return "提示词"
        case .connection: return "设置"
        }
    }
    var symbol: String {
        switch self {
        case .overview: return "square.grid.2x2"
        case .chats: return "bubble.left.and.bubble.right"
        case .contacts: return "person.2"
        case .replies: return "text.bubble"
        case .growth: return "leaf"
        case .prompt: return "text.alignleft"
        case .connection: return "slider.horizontal.3"
        }
    }
}

@MainActor
final class WorkspaceNavigation: ObservableObject {
    @Published var selection: WorkspaceSection = .overview
    @Published var replyScope: ReplyQueueScope = .pending
    @Published var replySearch = ""
    @Published var replyPeerID: String?
    @Published var expressionScope: ExpressionLibraryScope = .all

    func openReplies(peerID: String? = nil, scope: ReplyQueueScope = .pending) {
        replyScope = scope
        replySearch = ""
        replyPeerID = peerID
        selection = .replies
    }

    func openExpressions(peerID: String? = nil) {
        expressionScope = peerID.map(ExpressionLibraryScope.peer) ?? .all
        selection = .growth
    }

    func resetFilters() {
        replyScope = .pending
        replySearch = ""
        replyPeerID = nil
        expressionScope = .all
    }
}

@MainActor
struct MainWorkspaceView: View {
    @ObservedObject var app: AppModel
    @ObservedObject var cicada: CicadaModel
    @ObservedObject var pet: PetPresence
    @ObservedObject var navigation: WorkspaceNavigation
    @ObservedObject var replyUI: ReplyWorkspace
    @ObservedObject var guide: FirstRunGuide
    let showReplyBubble: () -> Void
    let focusEditing: () -> Void

    @State private var contactSearch = ""
    @State private var selectedContactID: String?
    @State private var practicePerson: Person?
    @State private var promptText = ""
    @State private var loadedPrompt = ""
    @State private var promptContext: PromptEditContext?
    @State private var preservedPromptDraft: String?
    @State private var savingPrompt = false

    private let background = Color(red: 0.047, green: 0.047, blue: 0.043)
    private let panel = Color(red: 0.085, green: 0.083, blue: 0.073)
    private let textColor = Color(red: 0.94, green: 0.92, blue: 0.86)
    private let border = PetTheme.gold.opacity(0.13)

    init(app: AppModel, pet: PetPresence, navigation: WorkspaceNavigation,
         replyUI: ReplyWorkspace, guide: FirstRunGuide, showReplyBubble: @escaping () -> Void,
         focusEditing: @escaping () -> Void) {
        self.app = app
        self.cicada = app.cicada
        self.pet = pet
        self.navigation = navigation
        self.replyUI = replyUI
        self.guide = guide
        self.showReplyBubble = showReplyBubble
        self.focusEditing = focusEditing
    }

    var body: some View {
        HStack(spacing: 0) {
            sidebar
            Rectangle().fill(border).frame(width: 1)
            VStack(alignment: .leading, spacing: 0) {
                header
                if let notice = cicada.notice ?? app.notice {
                    HStack(alignment: .top, spacing: 10) {
                        Image(systemName: "info.circle")
                        Text(notice).font(.system(size: 12)).fixedSize(horizontal: false, vertical: true)
                        Spacer(minLength: 0)
                        Button { app.notice = nil; cicada.notice = nil } label: { Image(systemName: "xmark") }
                            .accessibilityLabel("关闭提示")
                    }
                    .foregroundStyle(PetTheme.gold).padding(12)
                    .background(PetTheme.gold.opacity(0.065), in: RoundedRectangle(cornerRadius: 10))
                    .padding(.horizontal, 26).padding(.bottom, 14)
                }
                screenBody
            }.frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        }
        .foregroundStyle(textColor).tint(PetTheme.gold).buttonStyle(.plain)
        .background(background).preferredColorScheme(.dark)
        .frame(minWidth: 850, minHeight: 580)
        .onAppear { syncPrompt(); ensureContactSelection() }
        .onChange(of: app.promptEditContext) { _, _ in syncPrompt() }
        .onChange(of: app.contacts.map(\.id)) { _, _ in ensureContactSelection() }
        .onChange(of: app.cloudConnected) { _, _ in navigation.resetFilters() }
        .sheet(isPresented: Binding(get: { guide.isPresented }, set: { if !$0 { guide.complete() } })) {
            DesktopFirstRunGuideView(guide: guide, canPractice: app.demoVisible, isBusy: app.isBusy,
                                    onDemo: {
                                        guard app.demoVisible && !app.isBusy else { return }
                                        guide.complete()
                                        openDemo(holdForPractice: true)
                                    },
                                    onSetup: { guide.complete(); navigation.selection = .connection })
        }
        .sheet(item: $practicePerson) { person in
            DesktopPracticeComposer(app: app, cicada: cicada, person: person) {
                practicePerson = nil
                navigation.openReplies(peerID: person.id)
            }
        }
    }

    private var sidebar: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: 10) {
                cicadaArt.frame(width: 31, height: 35)
                Text("智了").font(.system(size: 21, weight: .semibold))
            }.padding(.horizontal, 22).padding(.top, 24).padding(.bottom, 27)
            ForEach([WorkspaceSection.overview, .replies, .chats, .contacts]) { section in
                navigationItem(section)
            }
            Divider().overlay(border).padding(.horizontal, 24).padding(.vertical, 14)
            ForEach([WorkspaceSection.growth, .prompt, .connection]) { section in
                navigationItem(section)
            }
            Spacer(minLength: 16)
            HStack(spacing: 9) {
                Image(systemName: "leaf").foregroundStyle(PetTheme.gold)
                Text("小蝉").font(.system(size: 11)).fixedSize()
                Toggle("显示桌宠", isOn: $pet.enabled).labelsHidden().toggleStyle(.switch).controlSize(.mini)
                    .accessibilityIdentifier("pet-visibility-toggle")
                Spacer(minLength: 2)
                Menu {
                    Button("展开回复气泡", action: showReplyBubble)
                    Button("找回小蝉") { pet.findPet() }
                    Toggle("来信时弹出气泡", isOn: $pet.automaticallyShowsReplyBubble)
                        .accessibilityIdentifier("pet-auto-reply-bubble-menu")
                    Toggle("安静陪伴", isOn: $pet.quietMotion)
                } label: { Image(systemName: "ellipsis").frame(width: 24, height: 24) }
                    .menuStyle(.borderlessButton).menuIndicator(.hidden)
                    .accessibilityLabel("小蝉选项")
            }.padding(.horizontal, 24).padding(.bottom, 13)
            HStack {
                Button { guide.restart() } label: {
                    Label("使用指引", systemImage: "questionmark.circle")
                        .font(.system(size: 12)).padding(.vertical, 5).contentShape(Rectangle())
                }.accessibilityIdentifier("guide-reopen")
                Spacer()
                Text("v0.10").font(.system(size: 10, design: .monospaced))
            }.foregroundStyle(PetTheme.muted).padding(.horizontal, 24).padding(.bottom, 20)
        }.frame(width: 176).background(Color.black.opacity(0.23))
    }

    private func navigationItem(_ section: WorkspaceSection) -> some View {
        Button {
            switch section {
            case .replies: navigation.openReplies()
            case .growth: navigation.openExpressions()
            default: navigation.selection = section
            }
        } label: {
            HStack(spacing: 11) {
                Image(systemName: section.symbol).font(.system(size: 14)).frame(width: 20)
                Text(section.title).font(.system(size: 13, weight: navigation.selection == section ? .semibold : .regular))
                Spacer(minLength: 0)
                if section == .replies && cicada.pendingCount > 0 {
                    Text("\(cicada.pendingCount)").font(.system(size: 10, weight: .semibold))
                        .padding(.horizontal, 6).padding(.vertical, 3)
                        .background(PetTheme.gold.opacity(0.15), in: Capsule())
                }
            }
            .foregroundStyle(navigation.selection == section ? PetTheme.gold : textColor.opacity(0.7))
            .padding(.horizontal, 13).frame(height: 40)
            .background(navigation.selection == section ? PetTheme.gold.opacity(0.08) : .clear,
                        in: RoundedRectangle(cornerRadius: 8))
            .contentShape(Rectangle())
        }.accessibilityIdentifier("navigation-\(section.rawValue)")
            .padding(.horizontal, 12).padding(.bottom, 3)
    }

    private var header: some View {
        HStack(spacing: 16) {
            Text(navigation.selection.title).font(.system(size: 23, weight: .semibold))
            Spacer(minLength: 12)
            HStack(spacing: 6) {
                Circle().fill(app.cloudConnected ? Color.green.opacity(0.8) : PetTheme.gold).frame(width: 5, height: 5)
                Text(app.connectionLabel).font(.system(size: 11))
            }.foregroundStyle(PetTheme.muted)
            if navigation.selection != .overview {
                Button { app.toggleRunning() } label: {
                    Label(app.actionTitle, systemImage: app.running ? "pause.fill" : "play.fill")
                        .font(.system(size: 12, weight: .semibold)).foregroundStyle(background)
                        .padding(.horizontal, 14).padding(.vertical, 9)
                        .background(PetTheme.gold, in: RoundedRectangle(cornerRadius: 8))
                }.disabled(app.isBusy).accessibilityIdentifier("global-toggle-running")
            }
        }.padding(.horizontal, 27).padding(.top, 25).padding(.bottom, 23)
    }

    @ViewBuilder private var screenBody: some View {
        switch navigation.selection {
        case .overview: overview
        case .chats: chats
        case .contacts: contacts
        case .prompt: promptEditor
        case .replies, .growth, .connection:
            DesktopReplyView(app: app, model: cicada, workspace: replyUI, pet: pet,
                             dismiss: { navigation.selection = .overview },
                             requestEditingFocus: focusEditing,
                             initialSection: navigation.selection == .growth ? 1 : (navigation.selection == .connection ? 2 : 0),
                             embedded: true,
                             navigateSection: { section in
                                 navigation.selection = section == 1 ? .growth : (section == 2 ? .connection : .replies)
                             },
                             openPrompt: { navigation.selection = .prompt },
                             replyScope: $navigation.replyScope, replySearch: $navigation.replySearch,
                             replyPeerID: $navigation.replyPeerID, expressionScope: $navigation.expressionScope)
            .id(navigation.selection)
            .padding(.horizontal, 20).padding(.bottom, 18)
        }
    }

    private var overview: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                HStack(alignment: .center, spacing: 16) {
                    VStack(alignment: .leading, spacing: 7) {
                        Text(app.starting ? "正在连接" : (app.running ? "正在运行" : "已暂停"))
                            .font(.system(size: 24, weight: .medium))
                            .accessibilityIdentifier("overview-run-state")
                        Text(homeStatusDetail)
                            .font(.system(size: 12)).foregroundStyle(PetTheme.muted)
                    }
                    Spacer(minLength: 12)
                    Button(action: runHomeAction) {
                        Label(homeActionTitle, systemImage: app.running ? "pause.fill" : "play.fill")
                            .font(.system(size: 12, weight: .semibold))
                            .padding(.horizontal, 17).padding(.vertical, 11)
                            .foregroundStyle(background)
                            .background(PetTheme.gold, in: RoundedRectangle(cornerRadius: 8))
                    }.disabled(app.isBusy)
                        .accessibilityIdentifier(homeStartsDemo ? "main-simulate-pair" : "main-toggle-running")
                }.padding(20)
                    .background(panel, in: RoundedRectangle(cornerRadius: 12))
                VStack(alignment: .leading, spacing: 12) {
                    HStack {
                        Text(cicada.pendingCount > 0 ? "待回复 · \(cicada.pendingCount)" : "最近动态")
                            .font(.system(size: 13, weight: .medium))
                        Spacer()
                        if let first = overviewCards.first {
                            Button("查看全部") { navigation.openReplies(scope: replyScope(for: first)) }
                                .font(.system(size: 11)).foregroundStyle(PetTheme.muted)
                        }
                    }
                    Divider().overlay(border)
                    if overviewCards.isEmpty {
                        Text("暂无来信").font(.system(size: 12)).foregroundStyle(PetTheme.muted)
                    } else {
                        ForEach(overviewCards) { card in
                            Button { navigation.openReplies(peerID: card.peer, scope: replyScope(for: card)) } label: {
                                HStack(alignment: .top, spacing: 11) {
                                    avatar(card.contactName, size: 31)
                                    VStack(alignment: .leading, spacing: 5) {
                                        Text(card.contactName).font(.system(size: 12, weight: .medium))
                                        Text(card.incoming).font(.system(size: 11)).foregroundStyle(PetTheme.muted).lineLimit(1)
                                    }
                                    Spacer(minLength: 10)
                                    Text(card.displayStatus(running: app.cicada.running, isDemo: app.cicada.isDemo))
                                        .font(.system(size: 10)).foregroundStyle(PetTheme.gold)
                                }.padding(.vertical, 4).contentShape(Rectangle())
                            }
                        }
                    }
                }
            }.padding(.horizontal, 27).padding(.bottom, 24)
        }
    }

    private var homeStartsDemo: Bool {
        app.demoVisible && !app.running && app.selectedCount > 0 && cicada.pendingCount == 0
    }

    private var homeStatusDetail: String {
        if app.demoVisible { return "演示不会发送微信消息" }
        if app.cloudConnected { return "仅回复已选的 \(app.selectedCount) 位好友" }
        return "可在设置中查看本机微信连接"
    }

    private var homeActionTitle: String {
        guard app.demoVisible && !app.running else { return app.actionTitle }
        if app.selectedCount == 0 { return "选择联系人" }
        if !homeStartsDemo { return "继续演示" }
        return app.selectedCount == 1 ? "体验一人来信" : "体验两人来信"
    }

    private func runHomeAction() {
        guard app.demoVisible && !app.running else { app.toggleRunning(); return }
        if homeStartsDemo {
            openDemo()
        } else if app.selectedCount == 0 {
            navigation.selection = .contacts
        } else {
            app.toggleRunning()
            navigation.openReplies()
        }
    }

    private func openDemo(holdForPractice: Bool = false) {
        guard app.selectedCount > 0 else {
            app.notice = "打开一位模拟联系人的开关，再开始体验。"
            navigation.selection = .contacts
            return
        }
        app.startPairDemo(holdForPractice: holdForPractice)
        navigation.openReplies()
    }

    private func replyScope(for card: CicadaCard) -> ReplyQueueScope {
        switch card.state {
        case "sent", "cancelled": return .history
        case "error": return .failed
        default: return .pending
        }
    }

    private var overviewCards: [CicadaCard] {
        let active = cicada.cards.filter { ["ready", "editing", "paused", "submitting"].contains($0.state) }
        return Array((active.isEmpty ? Array(cicada.cards.reversed()) : active).prefix(3))
    }

    private var filteredContacts: [Person] {
        app.contacts.filter { contactSearch.isEmpty || $0.name.localizedCaseInsensitiveContains(contactSearch) || $0.note.localizedCaseInsensitiveContains(contactSearch) }
    }

    private var contacts: some View {
        VStack(alignment: .leading, spacing: 15) {
            HStack {
                Image(systemName: "magnifyingglass").foregroundStyle(PetTheme.muted)
                TextField("搜索联系人或备注", text: $contactSearch).textFieldStyle(.plain)
                    .accessibilityLabel("搜索联系人")
                Spacer()
                Text("已选 \(app.selectedCount) / \(app.contacts.count)").font(.system(size: 11)).foregroundStyle(PetTheme.gold)
            }.padding(12).background(panel, in: RoundedRectangle(cornerRadius: 10))
            Text(app.isDemo ? "界面备注不参与生成回复。" : "备注仅在本次使用中显示，不参与生成回复。勾选立即生效。")
                .font(.system(size: 11)).foregroundStyle(PetTheme.muted)
            ScrollView {
                LazyVStack(spacing: 9) {
                    ForEach(filteredContacts) { person in
                        HStack(alignment: .top, spacing: 13) {
                            avatar(person.name, size: 37)
                            VStack(alignment: .leading, spacing: 7) {
                                HStack {
                                    Text(person.name).font(.system(size: 13, weight: .medium))
                                    Text(person.tagline).font(.system(size: 10)).foregroundStyle(PetTheme.muted).lineLimit(1)
                                }
                                TextField("添加界面备注", text: Binding(
                                    get: { app.contact(person.id)?.note ?? "" },
                                    set: { app.updateNote(person.id, $0) }))
                                    .textFieldStyle(.plain).font(.system(size: 11)).foregroundStyle(PetTheme.muted)
                                    .accessibilityLabel("\(person.name)的备注")
                            }.frame(maxWidth: .infinity, alignment: .leading)
                            contactActions(person)
                            Toggle("回复\(person.name)", isOn: Binding(get: { app.contact(person.id)?.isSelected ?? false },
                                                                          set: { app.setSelected(person.id, $0) }))
                                .labelsHidden().toggleStyle(.switch).controlSize(.small).disabled(app.isBusy)
                                .accessibilityIdentifier("contact-toggle-\(person.id)")
                        }.padding(15).background(panel, in: RoundedRectangle(cornerRadius: 11))
                    }
                    if filteredContacts.isEmpty { emptyState("没有找到联系人", detail: contactSearch.isEmpty ? "保持微信已登录，在设置中连接后刷新。" : "换一个名字或备注试试。", symbol: "person.crop.circle.badge.questionmark") }
                }
            }
        }.padding(.horizontal, 26).padding(.bottom, 22)
    }

    private func contactActions(_ person: Person) -> some View {
        HStack(spacing: 10) {
            Button("查看回复") { navigation.openReplies(peerID: person.id) }
                .accessibilityIdentifier("contact-replies-\(person.id)")
                .help("查看\(person.name)的回复")
            Button("联系人的表达") { navigation.openExpressions(peerID: person.id) }
                .accessibilityIdentifier("contact-expressions-\(person.id)")
                .help("打开\(person.name)的表达")
            if app.demoVisible && person.isSelected {
                Button("练习回复") {
                    practicePerson = person
                }
                .disabled(app.isBusy)
                .accessibilityIdentifier("contact-practice-\(person.id)")
                .help("练习给\(person.name)回复")
            }
        }.font(.system(size: 11)).foregroundStyle(PetTheme.gold).fixedSize()
    }

    private var selectedPerson: Person? { app.contacts.first { $0.id == selectedContactID } }

    private var chats: some View {
        HStack(spacing: 0) {
            VStack(spacing: 0) {
                HStack {
                    Image(systemName: "magnifyingglass").foregroundStyle(PetTheme.muted)
                    TextField("搜索会话", text: $contactSearch).textFieldStyle(.plain).font(.system(size: 11))
                }.padding(12).background(.white.opacity(0.03)).padding(10)
                ScrollView {
                    LazyVStack(spacing: 4) {
                        ForEach(filteredContacts) { person in
                            Button { selectedContactID = person.id } label: {
                                HStack(alignment: .top, spacing: 9) {
                                    avatar(person.name, size: 32)
                                    VStack(alignment: .leading, spacing: 5) {
                                        HStack {
                                            Text(person.name).font(.system(size: 12, weight: .medium))
                                            Spacer(minLength: 0)
                                            if person.isSelected { Circle().fill(PetTheme.gold).frame(width: 4, height: 4) }
                                        }
                                        Text(app.lastMessage(person.id)).font(.system(size: 10)).foregroundStyle(PetTheme.muted).lineLimit(1)
                                    }
                                }.padding(10).frame(maxWidth: .infinity, alignment: .leading)
                                    .background(selectedContactID == person.id ? PetTheme.gold.opacity(0.09) : .clear, in: RoundedRectangle(cornerRadius: 9))
                            }
                        }
                    }.padding(.horizontal, 8)
                }
            }.frame(width: 210)
            Rectangle().fill(border).frame(width: 1)
            if let person = selectedPerson {
                chatDetail(person)
            } else {
                emptyState("选择一段会话", detail: "从左侧选择联系人。", symbol: "bubble.left.and.bubble.right")
            }
        }.background(panel.opacity(0.7), in: RoundedRectangle(cornerRadius: 13))
            .overlay(RoundedRectangle(cornerRadius: 13).stroke(border))
            .padding(.horizontal, 26).padding(.bottom, 23)
    }

    private func chatDetail(_ person: Person) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                VStack(alignment: .leading, spacing: 5) {
                    Text(person.name).font(.system(size: 14, weight: .semibold))
                    Text(person.isSelected ? "已加入自动回复" : "未加入自动回复").font(.system(size: 10)).foregroundStyle(PetTheme.muted)
                }
                Spacer()
                Text(app.demoVisible ? "演示会话" : "微信个人好友").font(.system(size: 10)).foregroundStyle(PetTheme.gold)
            }.padding(17)
            Divider().overlay(border)
            if app.isDemo {
                ScrollViewReader { proxy in
                    ScrollView {
                        LazyVStack(alignment: .leading, spacing: 14) {
                            if app.thread(person.id).isEmpty {
                                emptyState("还没有模拟来信", detail: "在下方输入一条来信，看看智了会怎样回复。", symbol: "text.bubble")
                            }
                            ForEach(app.thread(person.id)) { message in
                                HStack(alignment: .bottom) {
                                    if message.isOutgoing { Spacer(minLength: 35) }
                                    VStack(alignment: message.isOutgoing ? .trailing : .leading, spacing: 4) {
                                        Text(message.text).font(.system(size: 12)).textSelection(.enabled)
                                            .padding(11).background(message.isOutgoing ? PetTheme.gold.opacity(0.16) : .white.opacity(0.055), in: RoundedRectangle(cornerRadius: 12))
                                        Text(message.date, style: .time).font(.system(size: 9)).foregroundStyle(PetTheme.muted)
                                    }
                                    if !message.isOutgoing { Spacer(minLength: 35) }
                                }.id(message.id)
                            }
                        }.padding(18)
                    }
                    .onChange(of: app.messages.count) { _, _ in
                        if let id = app.thread(person.id).last?.id { withAnimation { proxy.scrollTo(id, anchor: .bottom) } }
                    }
                    .onChange(of: selectedContactID) { _, _ in
                        if let id = app.thread(person.id).last?.id { proxy.scrollTo(id, anchor: .bottom) }
                    }
                }
                Divider().overlay(border)
                HStack(alignment: .bottom, spacing: 10) {
                    TextField("输入一条模拟来信…", text: Binding(get: { app.draft(for: person.id) }, set: { app.updateDraft($0, for: person.id) }), axis: .vertical)
                        .textFieldStyle(.plain).font(.system(size: 12)).lineLimit(1...4)
                        .onSubmit { app.sendDemo(app.draft(for: person.id), to: person.id) }
                        .accessibilityLabel("模拟来信内容")
                    Button { app.sendDemo(app.draft(for: person.id), to: person.id) } label: {
                        Image(systemName: "arrow.up").font(.system(size: 13, weight: .semibold)).frame(width: 29, height: 29)
                            .foregroundStyle(background).background(PetTheme.gold, in: RoundedRectangle(cornerRadius: 8))
                    }.disabled(app.draft(for: person.id).trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                        .accessibilityLabel("加入模拟来信")
                }.padding(15)
                Text("这是一条模拟收到的消息，不会发往微信。")
                    .font(.system(size: 9)).foregroundStyle(PetTheme.muted).padding(.horizontal, 15).padding(.bottom, 12)
            } else {
                emptyState("完整会话请在微信查看", detail: "在微信查看完整记录，或前往待回复选择和改稿。", symbol: "bubble.left.and.text.bubble.right")
                Button("查看待回复") { navigation.openReplies(peerID: person.id) }
                    .font(.system(size: 12)).foregroundStyle(PetTheme.gold).padding(.horizontal, 24).padding(.bottom, 24)
            }
        }.frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }

    private var promptEditor: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Label(app.demoVisible ? "本机演示提示词" : "微信回复提示词", systemImage: "text.alignleft")
                    .font(.system(size: 12, weight: .medium)).foregroundStyle(PetTheme.gold)
                Spacer()
                Text(promptText == loadedPrompt ? "已保存" : "有未保存的修改").font(.system(size: 10)).foregroundStyle(PetTheme.muted)
            }
            if let promptContext, promptContext != app.promptEditContext {
                VStack(alignment: .leading, spacing: 9) {
                    Text("连接或提示词已更新，你的编辑稿仍保留。请核对当前环境后再保存。")
                        .font(.system(size: 11)).foregroundStyle(PetTheme.gold)
                    HStack(spacing: 16) {
                        Button("载入最新内容") { preservedPromptDraft = promptText; loadCurrentPrompt() }
                        Button("保留草稿，使用当前版本") { self.promptContext = app.promptEditContext; loadedPrompt = app.prompt }
                    }.font(.system(size: 11)).disabled(savingPrompt)
                }.padding(13).background(PetTheme.gold.opacity(0.07), in: RoundedRectangle(cornerRadius: 10))
            }
            TextEditor(text: $promptText).font(.system(size: 13)).scrollContentBackground(.hidden)
                .padding(13).background(panel, in: RoundedRectangle(cornerRadius: 12))
                .overlay(RoundedRectangle(cornerRadius: 12).stroke(border))
                .accessibilityLabel("回复提示词编辑器")
                .disabled(savingPrompt)
            HStack(alignment: .top) {
                Text(app.demoVisible ? "演示回复使用固定文本，连接真实微信后由模型执行提示词。" : "保存成功后，从下一次生成开始使用。已有候选不会重新生成。")
                    .font(.system(size: 11)).foregroundStyle(PetTheme.muted).fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 15)
                Button {
                    guard let promptContext else { return }
                    let submittedPrompt = promptText
                    savingPrompt = true
                    Task {
                        if await app.savePrompt(submittedPrompt, context: promptContext) { loadCurrentPrompt() }
                        savingPrompt = false
                    }
                } label: {
                    Text(savingPrompt ? "正在保存…" : "保存提示词").font(.system(size: 12, weight: .semibold))
                        .padding(.horizontal, 17).padding(.vertical, 10)
                        .foregroundStyle(background).background(PetTheme.gold, in: RoundedRectangle(cornerRadius: 8))
                }.disabled(app.isBusy || savingPrompt || promptContext == nil || promptContext != app.promptEditContext)
                    .accessibilityIdentifier("save-main-prompt")
            }
            if let preservedPromptDraft {
                Button("恢复之前未保存的草稿") { promptText = preservedPromptDraft; self.preservedPromptDraft = nil }
                    .font(.system(size: 11)).foregroundStyle(PetTheme.gold)
                    .disabled(savingPrompt)
            }
        }.padding(.horizontal, 26).padding(.bottom, 25)
    }

    private var cicadaArt: some View {
        Group {
            if let url = Bundle.main.url(forResource: "cicada-pet", withExtension: "png"), let image = NSImage(contentsOf: url) {
                Image(nsImage: image).resizable().scaledToFit()
            } else {
                Image(systemName: "leaf").resizable().scaledToFit().foregroundStyle(PetTheme.gold).padding(10)
            }
        }.accessibilityHidden(true)
    }

    private func avatar(_ name: String, size: CGFloat) -> some View {
        Text(String(name.prefix(1))).font(.system(size: size * 0.38, weight: .medium))
            .foregroundStyle(PetTheme.gold).frame(width: size, height: size)
            .background(PetTheme.gold.opacity(0.10), in: RoundedRectangle(cornerRadius: size * 0.27))
    }

    private func emptyState(_ title: String, detail: String, symbol: String) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            Image(systemName: symbol).font(.system(size: 28)).foregroundStyle(PetTheme.gold.opacity(0.65))
            Text(title).font(.system(size: 15, weight: .medium))
            Text(detail).font(.system(size: 12)).foregroundStyle(PetTheme.muted).lineSpacing(4)
        }.padding(24).frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .center)
    }

    private func ensureContactSelection() {
        if !app.contacts.contains(where: { $0.id == selectedContactID }) { selectedContactID = app.contacts.first?.id }
    }

    private func syncPrompt() {
        if promptContext == nil || promptText == loadedPrompt { loadCurrentPrompt() }
    }

    private func loadCurrentPrompt() {
        promptText = app.prompt
        loadedPrompt = app.prompt
        promptContext = app.promptEditContext
    }
}

private struct DesktopPracticeComposer: View {
    @Environment(\.dismiss) private var dismiss
    @ObservedObject var app: AppModel
    @ObservedObject var cicada: CicadaModel
    let person: Person
    let onPrepared: () -> Void
    @State private var incoming = ""
    @State private var issue: String?

    private var cleaned: String { incoming.trimmingCharacters(in: .whitespacesAndNewlines) }
    private var count: Int { cleaned.unicodeScalars.count }
    private var hasPending: Bool { cicada.cards.contains { $0.peer == person.id && $0.isPending } }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("和\(person.name)练习").font(.headline)
            Text("写一句模拟来信，慢慢试怎么回。").font(.subheadline).foregroundStyle(PetTheme.muted)
            TextEditor(text: $incoming)
                .font(.body).scrollContentBackground(.hidden)
                .padding(8).frame(height: 100)
                .background(.white.opacity(0.06), in: RoundedRectangle(cornerRadius: 10))
                .accessibilityLabel("自定义模拟来信")
                .accessibilityIdentifier("practice-incoming")
            Text("\(count) / 2000 字").font(.caption).monospacedDigit()
                .foregroundStyle(count > 2000 ? .orange : PetTheme.muted)
            if let issue {
                Text(issue).font(.caption).foregroundStyle(.orange)
            }
            HStack {
                Button("取消") { dismiss() }.keyboardShortcut(.cancelAction)
                Spacer()
                Button(hasPending ? "查看已有回复" : "用示例") { prepare(nil) }
                    .accessibilityIdentifier("practice-use-example")
                Button("开始练习") { prepare(cleaned) }
                    .keyboardShortcut(.defaultAction)
                    .disabled(count == 0 || count > 2000)
                    .accessibilityIdentifier("practice-start")
            }
            .buttonStyle(.bordered)
            .disabled(app.isBusy)
        }
        .padding(22).frame(width: 440)
        .onChange(of: incoming) { _, _ in issue = nil }
    }

    private func prepare(_ text: String?) {
        if app.startContactPractice(person.id, incoming: text) {
            onPrepared()
        } else {
            issue = app.notice ?? "暂时无法开始练习，来信内容仍保留。"
        }
    }
}
