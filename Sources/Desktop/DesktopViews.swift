import SwiftUI
import AppKit

enum PetTheme {
    static let gold = Color(red: 0.87, green: 0.72, blue: 0.43)
    static let muted = Color(red: 0.65, green: 0.63, blue: 0.57)
    static let surface = Color(red: 0.075, green: 0.071, blue: 0.058)
}

private enum PetArt {
    static func load(_ name: String) -> NSImage? {
        Bundle.main.url(forResource: name, withExtension: "png").flatMap(NSImage.init(contentsOf:))
    }
    static let full = load("cicada-pet")
    static let body = load("cicada-body")
    static let back = load("cicada-wing-back")
    static let front = load("cicada-wing-front")
}

@MainActor
struct DesktopPetView: View {
    @ObservedObject var model: CicadaModel
    @ObservedObject var presence: PetPresence
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var still: Bool { reduceMotion || presence.quietMotion }
    private var status: Status { Self.status(for: model) }

    private enum Status {
        case ready, waiting, working, check, idle, resting
        var label: String {
            switch self {
            case .ready: return "候选就绪"
            case .waiting: return "等待处理"
            case .working: return "正在处理"
            case .check: return "需要核对"
            case .idle: return "等待来信"
            case .resting: return "陪伴中"
            }
        }
        var symbol: String {
            switch self {
            case .ready: return "text.bubble.fill"
            case .waiting, .working: return "hourglass"
            case .check: return "exclamationmark.circle.fill"
            case .idle, .resting: return "leaf.fill"
            }
        }
        var tint: Color { self == .check ? .orange : PetTheme.gold }
    }

    private static func status(for model: CicadaModel) -> Status {
        if model.cards.contains(where: { $0.state == "error" }) { return .check }
        if model.cards.contains(where: { $0.isActionable }) { return .ready }
        if model.isBusy || model.cards.contains(where: { $0.state == "submitting" }) { return .working }
        if model.cards.contains(where: { $0.state == "paused" }) { return .waiting }
        return model.running ? .idle : .resting
    }

    static func statusDescription(for model: CicadaModel) -> String {
        let label = status(for: model).label
        return model.pendingCount > 0 ? "\(label)，\(model.pendingCount) 条待处理" : label
    }

    var body: some View {
        TimelineView(.animation(minimumInterval: status == .ready ? 1 / 24 : 1 / 12, paused: still)) { context in
            let t = context.date.timeIntervalSinceReferenceDate
            let active = status == .ready
            let floating = still ? 0 : sin(t * (active ? 4.5 : 1.5))
            ZStack(alignment: .topTrailing) {
                if let sprite = PetArt.full {
                    ZStack {
                        if let body = PetArt.body, let back = PetArt.back, let front = PetArt.front {
                            Image(nsImage: body).resizable().scaledToFit()
                            Image(nsImage: back).resizable().scaledToFit()
                                .rotation3DEffect(.degrees(still ? 0 : sin(t * (active ? 18 : 3)) * (active ? 12 : 2)),
                                                  axis: (x: 0, y: 1, z: 0), anchor: UnitPoint(x: 0.43, y: 0.25), perspective: 0.12)
                            Image(nsImage: front).resizable().scaledToFit()
                                .rotation3DEffect(.degrees(still ? 0 : sin(t * (active ? 18 : 3) + 0.3) * (active ? -12 : -2)),
                                                  axis: (x: 0, y: 1, z: 0), anchor: UnitPoint(x: 0.56, y: 0.26), perspective: 0.12)
                        } else { Image(nsImage: sprite).resizable().scaledToFit() }
                    }
                        .padding(10)
                        .rotationEffect(.degrees(floating * (active ? 3 : 1)))
                        .offset(y: floating * 3)
                        .shadow(color: status.tint.opacity(active ? 0.35 : 0.10), radius: 7)
                }
                if model.pendingCount > 0 {
                    Text("\(model.pendingCount)")
                        .font(.system(size: 12, weight: .semibold, design: .rounded))
                        .foregroundStyle(.black).padding(7)
                        .background(PetTheme.gold, in: Circle())
                        .padding(.top, 14).padding(.trailing, 10)
                }
            }
            .overlay(alignment: .bottom) {
                Label(status.label, systemImage: status.symbol)
                    .font(.system(size: 11, weight: .medium))
                    .foregroundStyle(status.tint)
                    .padding(.horizontal, 9).padding(.vertical, 4)
                    .background(.black.opacity(0.7), in: Capsule())
            }
        }
        .accessibilityLabel("春秋蝉桌宠，点击展开回复，拖动改变位置")
        .accessibilityValue(Self.statusDescription(for: model))
    }
}

struct DesktopReplyView: View {
    @ObservedObject var app: AppModel
    @ObservedObject var model: CicadaModel
    @ObservedObject var workspace: ReplyWorkspace
    @ObservedObject var pet: PetPresence
    let dismiss: () -> Void
    let requestEditingFocus: () -> Void
    @State private var section = 0
    private var editingID: String? { get { workspace.editingID } nonmutating set { workspace.editingID = newValue } }
    private var editText: String { get { workspace.editText } nonmutating set { workspace.editText = newValue } }
    private var editDrafts: [String: String] { get { workspace.editDrafts } nonmutating set { workspace.editDrafts = newValue } }
    private var feedbackID: String? { get { workspace.feedbackID } nonmutating set { workspace.feedbackID = newValue } }
    private var rewrite: String { get { workspace.rewrite } nonmutating set { workspace.rewrite = newValue } }
    private var tag: String { get { workspace.tag } nonmutating set { workspace.tag = newValue } }
    private var general: Bool { get { workspace.general } nonmutating set { workspace.general = newValue } }
    private var approved: Bool { get { workspace.approved } nonmutating set { workspace.approved = newValue } }
    @State private var server = ""
    @State private var token = ""
    @State private var contactSearch = ""
    @State private var copiedRecord: (id: String, revision: Int)?

    var initialSection: Int? = nil
    var embedded = false
    var openWorkspace: (() -> Void)? = nil
    var navigateSection: ((Int) -> Void)? = nil
    var openPrompt: (() -> Void)? = nil
    var replyScope: Binding<ReplyQueueScope> = .constant(.pending)
    var replySearch: Binding<String> = .constant("")
    var replyPeerID: Binding<String?> = .constant(nil)
    var expressionScope: Binding<ExpressionLibraryScope>? = nil

    private func selectSection(_ value: Int) {
        section = value
        if embedded { navigateSection?(value) }
    }

    private var editingCard: CicadaCard? {
        guard let id = editingID else { return nil }
        return model.cards.first { $0.id == id }
    }

    private var localSendInProgress: Bool {
        model.isLocal && model.cards.contains { $0.state == "submitting" }
    }

    private var replyRows: [CicadaCard] {
        if embedded {
            let scope = replyScope.wrappedValue == .practice && !app.demoVisible ? .pending : replyScope.wrappedValue
            return ReplyQueue.rows(cards: model.cards, scope: scope,
                                   search: replySearch.wrappedValue, peer: replyPeerID.wrappedValue,
                                   editDrafts: workspace.editDrafts)
        }
        let pending = ReplyQueue.rows(cards: model.cards, scope: .pending)
        let recent = ReplyQueue.rows(cards: model.cards, scope: .history).prefix(3)
        return pending + Array(recent)
    }
    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            if !embedded {
            HStack {
                VStack(alignment: .leading, spacing: 3) {
                    Text("春秋蝉").font(.system(size: 19, weight: .semibold))
                    Text(app.sourceLabel)
                        .font(.caption).foregroundStyle(PetTheme.muted)
                }
                Spacer()
                if let openWorkspace {
                    Button(action: openWorkspace) { Image(systemName: "macwindow").frame(width: 24, height: 24) }
                        .accessibilityLabel("打开智了主界面")
                }
                Button(action: dismiss) { Image(systemName: "xmark").frame(width: 24, height: 24) }
                    .keyboardShortcut(.cancelAction)
                    .help("收起气泡，桌宠继续保留").accessibilityLabel("收起回复气泡")
            }
            Picker("页面", selection: $section) {
                Text("回复现场").tag(0)
                Text("语气成长").tag(1)
                Text("设置").tag(2)
            }.pickerStyle(.segmented).labelsHidden()
            }
            if !embedded, let notice = model.notice ?? app.notice {
                HStack(alignment: .top, spacing: 5) {
                    Text(notice).font(.caption).lineLimit(3)
                    Spacer(minLength: 0)
                    Button { model.notice = nil; app.notice = nil } label: { Image(systemName: "xmark") }
                        .accessibilityLabel("关闭提示")
                }.foregroundStyle(PetTheme.gold)
            }
            if embedded && section == 0 && editingCard == nil { queueControls }
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    if section == 0 {
                        if let card = editingCard {
                            editPane(card)
                        } else {
                            let rows = replyRows
                            if rows.isEmpty { emptyQueue }
                            LazyVStack(alignment: .leading, spacing: 12) {
                                ForEach(rows) { card in cardView(card) }
                            }
                        }
                    } else if section == 1 { growthPane }
                    else { settingsPane }
                }.frame(maxWidth: .infinity, alignment: .leading)
            }
            .frame(maxHeight: .infinity)
            if !embedded || section == 0 {
                Divider().overlay(PetTheme.gold.opacity(0.22))
                HStack {
                    if !embedded {
                        Button {
                            app.toggleRunning()
                        } label: {
                            Label(app.actionTitle,
                                  systemImage: app.running ? "pause.fill" : "play.fill")
                        }.disabled(app.isBusy)
                    }
                    Spacer()
                    if app.demoVisible {
                        Button("两人来信") {
                            clearQueueFilters()
                            selectSection(0)
                            app.startPairDemo()
                        }
                            .disabled(app.isBusy)
                    } else {
                        Button("刷新") { Task { await app.refreshCloud(); await model.refresh() } }
                    }
                }.font(.subheadline.weight(.medium))
            }
        }
        .padding(18)
        .foregroundStyle(Color(red: 0.96, green: 0.93, blue: 0.85))
        .tint(PetTheme.gold)
        .buttonStyle(.plain)
        .background(PetTheme.surface.opacity(0.98), in: RoundedRectangle(cornerRadius: 22))
        .overlay(RoundedRectangle(cornerRadius: 22).stroke(PetTheme.gold.opacity(0.35), lineWidth: 1))
        .padding(6)
        .preferredColorScheme(.dark)
        .onAppear {
            if let initialSection { section = initialSection }
            reconcilePracticeScope()
            workspace.reconcile(cards: model.cards, feedback: model.feedback)
        }
        .onChange(of: app.demoVisible) { _, _ in reconcilePracticeScope() }
        .onChange(of: initialSection) { _, value in if let value { section = value } }
        .onChange(of: model.cards) { _, cards in
            workspace.reconcile(cards: cards, feedback: model.feedback)
        }
        .onChange(of: model.feedback) { _, rows in workspace.reconcile(cards: model.cards, feedback: rows) }
    }

    private var queueControls: some View {
        VStack(alignment: .leading, spacing: 9) {
            HStack(spacing: 12) {
                Picker("查看范围", selection: replyScope) {
                    ForEach(ReplyQueueScope.available(inDemo: app.demoVisible)) { scope in Text(scope.title).tag(scope) }
                }.pickerStyle(.segmented).labelsHidden().frame(maxWidth: app.demoVisible ? 330 : 225)
                    .accessibilityIdentifier("reply-queue-scope")
                HStack(spacing: 7) {
                    Image(systemName: "magnifyingglass").foregroundStyle(PetTheme.muted)
                    TextField("搜索联系人、来信或回复", text: replySearch)
                        .textFieldStyle(.plain).accessibilityIdentifier("reply-queue-search")
                    if !replySearch.wrappedValue.isEmpty {
                        Button { replySearch.wrappedValue = "" } label: {
                            Image(systemName: "xmark.circle.fill").foregroundStyle(PetTheme.muted)
                        }.accessibilityLabel("清除回复搜索").accessibilityIdentifier("reply-search-clear")
                    }
                }.font(.caption).padding(7).background(.white.opacity(0.05), in: RoundedRectangle(cornerRadius: 7))
            }
            if let peerID = replyPeerID.wrappedValue {
                let name = app.contact(peerID)?.name ?? model.cards.first { $0.peer == peerID }?.contactName ?? "此前的联系人"
                HStack(spacing: 7) {
                    Label(name, systemImage: "person").lineLimit(1)
                        .accessibilityIdentifier("reply-contact-filter")
                    Button { replyPeerID.wrappedValue = nil } label: {
                        Image(systemName: "xmark.circle.fill")
                    }.accessibilityLabel("清除回复联系人筛选").accessibilityIdentifier("reply-contact-clear")
                }.font(.caption).foregroundStyle(PetTheme.gold).padding(.horizontal, 9).padding(.vertical, 5)
                    .background(PetTheme.gold.opacity(0.12), in: Capsule())
            }
            if app.demoVisible && replyScope.wrappedValue == .practice {
                Button {
                    if let source = app.nextSavedPractice(from: replyRows) { replayPractice(source) }
                } label: {
                    Label("练下一条", systemImage: "play.circle")
                }
                .buttonStyle(.bordered)
                .disabled(app.isBusy || app.nextSavedPractice(from: replyRows) == nil)
                .accessibilityIdentifier("practice-next")
            }
        }
    }

    private var emptyQueue: some View {
        VStack(alignment: .leading, spacing: 7) {
            Text(emptyQueueTitle).font(.title3.weight(.medium))
            if app.demoVisible && replyScope.wrappedValue == .pending && !hasQueueFilter {
                Text("点「两人来信」可以加入模拟消息。")
                    .font(.caption).foregroundStyle(PetTheme.muted)
            }
            if app.demoVisible && replyScope.wrappedValue == .practice && !hasQueueFilter {
                Text("在「历史」里把值得再练的模拟回复加入清单。")
                    .font(.caption).foregroundStyle(PetTheme.muted)
            }
        }.padding(.vertical, 14)
    }

    private var hasQueueFilter: Bool {
        replyPeerID.wrappedValue != nil || !replySearch.wrappedValue.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    private var emptyQueueTitle: String {
        if hasQueueFilter { return "没有匹配的回复" }
        switch replyScope.wrappedValue {
        case .pending: return "暂无待回复"
        case .history: return "暂无回复历史"
        case .failed: return "暂无失败回复"
        case .practice: return "练习清单为空"
        }
    }

    private func reconcilePracticeScope() {
        if !app.demoVisible && replyScope.wrappedValue == .practice { replyScope.wrappedValue = .pending }
    }

    private func clearQueueFilters() {
        replyScope.wrappedValue = .pending
        replySearch.wrappedValue = ""
        replyPeerID.wrappedValue = nil
    }

    private func cardView(_ card: CicadaCard) -> some View {
        VStack(alignment: .leading, spacing: 9) {
            HStack {
                Text(card.contactName).font(.headline)
                Spacer()
                Group {
                    if card.state == "ready" && model.running {
                        TimelineView(.periodic(from: .now, by: 0.2)) { _ in
                            Text(model.countdownLabel(for: card))
                        }
                    } else if card.state == "ready" {
                        Text(model.countdownLabel(for: card))
                    } else {
                        Text(card.displayStatus(running: model.running, isDemo: model.isDemo))
                    }
                }
                .font(.caption).foregroundStyle(PetTheme.gold)
            }
            Text(card.incoming).font(.subheadline).fixedSize(horizontal: false, vertical: true)
                .foregroundStyle(PetTheme.muted).textSelection(.enabled)
            if ["ready", "editing", "paused"].contains(card.state) {
                HStack {
                    Button(card.state == "editing" ? "继续编辑" : "我改一句") { beginEdit(card) }
                        .accessibilityIdentifier("edit-\(card.id)")
                        .disabled(model.isBusy(for: card.id) || (card.state != "editing" && !(model.running && card.state == "ready")))
                    Spacer()
                    Button("这条不发") { Task { await model.cancel(cardID: card.id) } }
                        .accessibilityIdentifier("cancel-\(card.id)")
                        .disabled(model.isBusy(for: card.id))
                }.font(.caption.weight(.medium)).foregroundStyle(PetTheme.gold)
                ForEach(Array(card.candidates.enumerated()), id: \.element.id) { index, candidate in
                    candidateView(candidate, for: card, index: index)
                }
            } else {
                if let record = workspace.record(for: card) {
                    recordView(title: record.title, text: record.text, card: card)
                } else if card.state == "submitting" {
                    ForEach(Array(card.chosenMessages.enumerated()), id: \.offset) { _, text in
                        Text(text).font(.subheadline).padding(8).background(PetTheme.gold.opacity(0.10), in: RoundedRectangle(cornerRadius: 9))
                    }
                }
                if !card.error.isEmpty { Text(card.error).font(.caption).foregroundStyle(.orange) }
                if card.state == "error", !model.isDemo {
                    Text("手动补发前，先在微信核对这条回复。")
                        .font(.caption).foregroundStyle(PetTheme.muted)
                }
                if ["sent", "cancelled", "error"].contains(card.state) {
                    HStack(spacing: 16) {
                        Button("这句像不像我") {
                            workspace.openFeedback(id: card.id, cards: model.cards, feedback: model.feedback)
                            selectSection(1); requestEditingFocus()
                        }.accessibilityIdentifier("feedback-\(card.id)")
                        if app.canReplayDemoReply(card) {
                            Button("再练这条") { replayPractice(card) }
                                .disabled(app.isBusy)
                                .accessibilityIdentifier("practice-replay-\(card.id)")
                        }
                        if app.canSavePracticeReply(card) {
                            Button(card.isSavedForPractice ? "移出练习清单" : "加入练习清单") {
                                _ = app.setPracticeSaved(card.id, saved: !card.isSavedForPractice)
                            }.disabled(app.isBusy)
                                .accessibilityIdentifier("practice-bookmark-\(card.id)")
                        }
                    }.font(.caption).foregroundStyle(PetTheme.gold)
                }
            }
        }.padding(12).background(.white.opacity(0.035), in: RoundedRectangle(cornerRadius: 15))
    }

    private func replayPractice(_ card: CicadaCard) {
        guard let replay = app.replayDemoReply(card.id, expectedRevision: card.revision) else { return }
        if embedded && replyScope.wrappedValue != .practice {
            replyScope.wrappedValue = .pending
            replySearch.wrappedValue = ""
        }
        beginEdit(replay)
    }

    private func candidateView(_ candidate: CicadaCandidate, for card: CicadaCard, index: Int) -> some View {
        let isDefault = card.selectedID == candidate.id
        let sendTitle = model.isDemo ? "模拟发送" : "发送这版"
        return VStack(alignment: .leading, spacing: 5) {
            HStack {
                Text(isDefault ? "默认回复" : "备选回复").font(.caption2).foregroundStyle(PetTheme.muted)
                Spacer()
                Button(sendTitle) {
                    Task { await model.choose(cardID: card.id, candidateID: candidate.id, expectedRevision: card.revision) }
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
                .accessibilityLabel("\(sendTitle) · 方案 \(index + 1)")
                .accessibilityIdentifier("send-candidate-\(card.id)-\(candidate.id)")
                .disabled(!model.canSendManually(card) || model.isBusy(for: card.id))
            }
            ForEach(Array(candidate.messages.enumerated()), id: \.offset) { _, text in
                Text(text).font(.subheadline).fixedSize(horizontal: false, vertical: true).textSelection(.enabled)
            }
        }
        .padding(10).frame(maxWidth: .infinity, alignment: .leading)
        .background(PetTheme.gold.opacity(isDefault ? 0.12 : 0.04), in: RoundedRectangle(cornerRadius: 12))
    }

    private func recordView(title: String, text: String, card: CicadaCard) -> some View {
        let copied = copiedRecord?.id == card.id && copiedRecord?.revision == card.revision
        return VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(title).foregroundStyle(PetTheme.muted)
                Spacer()
                Button {
                    guard !localSendInProgress,
                          let current = model.cards.first(where: { $0.id == card.id }),
                          current.peer == card.peer, current.revision == card.revision,
                          workspace.record(for: current) == ReplyRecord(title: title, text: text) else { return }
                    let pasteboard = NSPasteboard.general
                    pasteboard.clearContents()
                    if pasteboard.setString(text, forType: .string) { copiedRecord = (card.id, card.revision) }
                } label: {
                    Label(copied ? "已复制" : "复制内容", systemImage: copied ? "checkmark" : "doc.on.doc")
                }
                .foregroundStyle(PetTheme.gold)
                .disabled(localSendInProgress)
                .accessibilityIdentifier("copy-reply-\(card.id)")
            }.font(.caption)
            Text(text).font(.subheadline).fixedSize(horizontal: false, vertical: true)
        }.padding(8).background(PetTheme.gold.opacity(0.10), in: RoundedRectangle(cornerRadius: 9))
    }

    private func beginEdit(_ card: CicadaCard) {
        let request = workspace.beginEditingRequest()
        Task { @MainActor in
            guard let current = model.cards.first(where: { $0.id == card.id }) else { return }
            let held = current.state == "editing" ? true : await model.beginEditing(cardID: current.id)
            guard held, workspace.ownsEditingRequest(request),
                  let latest = model.cards.first(where: { $0.id == current.id && $0.state == "editing" }) else { return }
            editText = editDrafts[latest.id] ?? (latest.chosenMessages.isEmpty
                        ? latest.candidates.first(where: { $0.id == latest.selectedID })?.messages ?? []
                        : latest.chosenMessages).joined(separator: "\n")
            editingID = latest.id
            requestEditingFocus()
        }
    }

    private func editPane(_ card: CicadaCard) -> some View {
        let draft = ReplyDraft(text: editText)
        return VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("给 \(card.contactName)").font(.headline)
                Spacer()
                Button("返回候选") { workspace.cancelPendingEditingRequest(); editingID = nil }
            }
            Label("这条自动发送已暂停", systemImage: "pause.circle").font(.caption).foregroundStyle(PetTheme.gold)
            Text(card.incoming).font(.subheadline).foregroundStyle(PetTheme.muted)
            if model.isDemo, let previous = card.previousPracticeReply, !previous.isEmpty {
                DisclosureGroup("对照上次回复") {
                    VStack(alignment: .leading, spacing: 6) {
                        ForEach(Array(previous.enumerated()), id: \.offset) { _, message in
                            Text(message).font(.caption).textSelection(.enabled)
                        }
                        Button("用上次回复") {
                            _ = workspace.restoreCandidate(cardID: card.id, messages: previous)
                        }.foregroundStyle(PetTheme.gold)
                            .disabled(model.isBusy(for: card.id))
                            .accessibilityIdentifier("restore-practice-reply")
                    }.padding(.vertical, 7)
                }.font(.caption).accessibilityIdentifier("previous-practice-reply")
            }
            DisclosureGroup("对照原候选") {
                ForEach(card.candidates) { candidate in
                    VStack(alignment: .leading, spacing: 6) {
                        ForEach(Array(candidate.messages.enumerated()), id: \.offset) { _, message in
                            Text(message).font(.caption).textSelection(.enabled)
                        }
                        Button("恢复这版，保留当前改稿") {
                            _ = workspace.restoreCandidate(cardID: card.id, messages: candidate.messages)
                        }.font(.caption).foregroundStyle(PetTheme.gold)
                    }.padding(.vertical, 7)
                }
            }.font(.caption).disabled(model.isBusy(for: card.id))
            if workspace.canUndoCandidateRestore(cardID: card.id) {
                Button("撤销恢复，找回刚才的改稿") { _ = workspace.undoCandidateRestore(cardID: card.id) }
                    .font(.caption).foregroundStyle(PetTheme.gold)
                    .accessibilityIdentifier("undo-candidate-restore")
            }
            TextEditor(text: Binding(get: { editText }, set: { editText = $0; editDrafts[card.id] = $0 }))
                .font(.body).scrollContentBackground(.hidden)
                .frame(minHeight: 160).padding(8).background(.white.opacity(0.05), in: RoundedRectangle(cornerRadius: 10))
                .accessibilityLabel("编辑回复，每行一条")
                .disabled(model.isBusy(for: card.id))
            Text("每行一条，最多三条。收起气泡也不会恢复倒计时。")
                .font(.caption).foregroundStyle(PetTheme.muted)
            if let issue = draft.issue {
                Text(issue).font(.caption).foregroundStyle(.orange)
                    .accessibilityIdentifier("reply-draft-issue")
            } else {
                DisclosureGroup("预览 \(draft.messages.count) 条消息") {
                    VStack(alignment: .leading, spacing: 8) {
                        ForEach(Array(draft.messages.enumerated()), id: \.offset) { index, message in
                            Label(message, systemImage: "\(index + 1).circle")
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }.padding(.vertical, 7)
                }.font(.caption).foregroundStyle(PetTheme.gold)
                    .accessibilityIdentifier("reply-draft-preview")
            }
            if app.demoVisible {
                Text("演示改稿自动保存在本机，重开后可点“继续编辑”找回。")
                    .font(.caption2).foregroundStyle(PetTheme.muted)
            }
            HStack {
                Button("这条不发") {
                    let id = card.id
                    Task {
                        await model.cancel(cardID: id)
                        if editingID == id, model.cards.first(where: { $0.id == id })?.state == "cancelled" {
                            editingID = nil
                        }
                    }
                }.disabled(model.isBusy(for: card.id))
                Spacer()
                Button(model.isDemo && card.isolatedPractice == true ? "模拟提交" : "确认发送") {
                    let id = card.id
                    let submitted = editText
                    let submittedDraft = ReplyDraft(text: submitted)
                    guard submittedDraft.issue == nil else { return }
                    Task { @MainActor in
                        guard editingID == id, editText == submitted,
                              model.cards.first(where: { $0.id == id })?.revision == card.revision else { return }
                        if await model.submitEdit(cardID: id, messages: submittedDraft.messages),
                           editingID == id, editText == submitted {
                            editingID = nil
                        }
                    }
                }.disabled(draft.issue != nil || !model.canSendManually(card) || model.isBusy(for: card.id))
                    .foregroundStyle(PetTheme.gold)
            }
        }
    }

    private var growthPane: some View {
        ExpressionLibraryPanel(app: app, model: model, workspace: workspace,
                               requestEditingFocus: requestEditingFocus,
                               showReplies: {
                                   clearQueueFilters()
                                   replyScope.wrappedValue = .history
                                   selectSection(0)
                               },
                               scopeSelection: expressionScope)
    }

    private var settingsPane: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("桌宠").font(.headline)
            Text("可拖动知了调整位置，退出智了会一起关闭。")
                .font(.caption).foregroundStyle(PetTheme.muted)
            VStack(alignment: .leading, spacing: 4) {
                Toggle("来信时弹出气泡", isOn: $pet.automaticallyShowsReplyBubble)
                    .accessibilityIdentifier("pet-auto-reply-bubble")
                Text("关闭后仍会更新待回复数量，回复照常进行。")
                    .foregroundStyle(PetTheme.muted)
            }.font(.caption)
            Toggle("安静模式", isOn: $pet.quietMotion)
                .font(.caption).accessibilityIdentifier("pet-quiet-mode")
            Button("找回春秋蝉") { pet.findPet() }
                .font(.caption).foregroundStyle(PetTheme.gold)
                .accessibilityIdentifier("pet-find")
            Divider()
            Text("本机微信").font(.subheadline.weight(.medium))
            Text(app.connectionLabel).font(.caption).foregroundStyle(PetTheme.gold)
            if app.localConnected {
                localReceiptStatus
                Text("微信需保持登录，Mac 需开机。启动后只处理勾选好友的新私聊；已读和免打扰不影响回复。")
                    .font(.caption).foregroundStyle(PetTheme.muted)
                HStack {
                    Button("刷新微信状态") { Task { await app.refreshCloud() } }
                    Spacer()
                    Button(app.localReceiptCheck == .checking ? "正在检测…" : "检测收发") {
                        Task { await app.testLocalConnection() }
                    }.disabled(app.running || app.starting || app.localReceiptCheck == .checking)
                        .accessibilityIdentifier("local-test-receipt")
                }.disabled(app.isBusy).foregroundStyle(PetTheme.gold)
                Text("检测仅向文件传输助手发校验码，不给联系人发测试消息。")
                    .font(.caption2).foregroundStyle(PetTheme.muted)
                Button("清理待发与定位缓存") { Task { await app.clearLocalQueue() } }
                    .disabled(app.isBusy).foregroundStyle(PetTheme.gold)
                Button("断开本机微信") { app.disconnect() }
                    .disabled(app.isBusy || app.running || app.starting)
            } else if !app.cloudConnected {
                LocalConnectionSetupView(app: app, showDemo: { selectSection(0) })
            }
            if app.localConnected || app.localReadiness.canConnect {
                Link("打开辅助功能设置", destination: URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility")!)
                    .font(.caption).foregroundStyle(PetTheme.gold)
            }
            if app.localCode?.isEmpty == false || !app.localProgress.isEmpty {
                DisclosureGroup("连接详情") {
                    if let code = app.localCode, !code.isEmpty {
                        Text("诊断编号：\(code)").font(.caption2).foregroundStyle(PetTheme.muted).textSelection(.enabled)
                    }
                    ForEach(Array(app.localProgress.enumerated()), id: \.offset) { _, row in
                        HStack(alignment: .top, spacing: 8) {
                            Text(Date(timeIntervalSince1970: row.time), style: .time).monospacedDigit()
                            Text(row.message).fixedSize(horizontal: false, vertical: true)
                        }.font(.caption2).foregroundStyle(PetTheme.muted)
                    }
                }
            }
            DisclosureGroup("可选：云端服务") {
              if !app.cloudConnected {
                TextField("HTTPS 后台地址", text: $server).textFieldStyle(.roundedBorder)
                SecureField("控制令牌", text: $token).textFieldStyle(.roundedBorder)
                Button("连接后台") {
                    requestEditingFocus()
                    Task {
                        await app.connect(url: server, token: token)
                        if app.cloudConnected { token = "" }
                    }
                }.disabled(app.isBusy).foregroundStyle(PetTheme.gold)
                Text("本机微信无需填写云端地址。仅已部署兼容后台时使用此选项。")
                    .font(.caption).foregroundStyle(PetTheme.muted)
              } else if !app.localConnected {
                Text(app.connectionLabel).font(.subheadline)
                Button("断开，回到隔离演示") { app.disconnect(); token = "" }
              } else {
                Text("当前使用本机微信。先暂停并断开，才可切换其他服务。")
                    .font(.caption).foregroundStyle(PetTheme.muted)
              }
            }
            Divider()
            DisclosureGroup("回复联系人 · 已勾选 \(app.selectedCount) 人") {
                TextField("搜索备注名", text: $contactSearch).textFieldStyle(.roundedBorder)
                ForEach(app.contacts.filter { contactSearch.isEmpty || $0.name.localizedCaseInsensitiveContains(contactSearch) }.prefix(50)) { person in
                    Toggle(person.name, isOn: Binding(get: { app.contact(person.id)?.isSelected ?? false },
                                                      set: { app.setSelected(person.id, $0) }))
                        .disabled(app.isBusy)
                }
                Text("只回复勾选的人；搜索可查找其他联系人。")
                    .font(.caption).foregroundStyle(PetTheme.muted)
            }
            Divider()
            Text("回复提示词").font(.subheadline.weight(.medium))
            Text("主界面与桌宠使用同一份提示词，在统一编辑页修改。")
                .font(.caption).foregroundStyle(PetTheme.muted)
            if let openPrompt {
                Button("打开回复提示词") { openPrompt() }.foregroundStyle(PetTheme.gold)
            }
        }
        .onAppear { requestEditingFocus() }
    }

    @ViewBuilder
    private var localReceiptStatus: some View {
        switch app.localReceiptCheck {
        case .checking:
            Label("等待文件传输助手回执", systemImage: "clock")
                .font(.caption).foregroundStyle(PetTheme.gold)
        case .unconfirmed(let reason):
            VStack(alignment: .leading, spacing: 4) {
                Label("收发结果待核对", systemImage: "exclamationmark.circle").foregroundStyle(.orange)
                Text(reason).foregroundStyle(PetTheme.muted)
                    .fixedSize(horizontal: false, vertical: true).textSelection(.enabled)
            }.font(.caption)
        case .verified(let time):
            verifiedReceipt(at: time)
        case .idle:
            if let time = app.filehelperVerifiedAt {
                verifiedReceipt(at: time)
            } else {
                Label("等待检测收发", systemImage: "checkmark.seal")
                    .font(.caption).foregroundStyle(PetTheme.muted)
            }
        }
    }

    private func verifiedReceipt(at time: Date) -> some View {
        HStack(spacing: 6) {
            Label("文件助手已实发并核对同账号回执", systemImage: "checkmark.seal.fill")
            Text(time, style: .time).monospacedDigit()
        }.font(.caption).foregroundStyle(.green)
    }

}
