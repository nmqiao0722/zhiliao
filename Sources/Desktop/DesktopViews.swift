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

struct DesktopPetView: View {
    @ObservedObject var model: CicadaModel
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    var body: some View {
        TimelineView(.animation(minimumInterval: reduceMotion ? 1 : (model.pendingCount > 0 ? 1 / 24 : 1 / 12))) { context in
            let t = context.date.timeIntervalSinceReferenceDate
            let floating = reduceMotion ? 0 : sin(t * (model.pendingCount > 0 ? 4.5 : 1.5))
            ZStack(alignment: .topTrailing) {
                if let sprite = PetArt.full {
                    ZStack {
                        if let body = PetArt.body, let back = PetArt.back, let front = PetArt.front {
                            Image(nsImage: body).resizable().scaledToFit()
                            Image(nsImage: back).resizable().scaledToFit()
                                .rotation3DEffect(.degrees(reduceMotion ? 0 : sin(t * (model.pendingCount > 0 ? 18 : 3)) * (model.pendingCount > 0 ? 12 : 2)),
                                                  axis: (x: 0, y: 1, z: 0), anchor: UnitPoint(x: 0.43, y: 0.25), perspective: 0.12)
                            Image(nsImage: front).resizable().scaledToFit()
                                .rotation3DEffect(.degrees(reduceMotion ? 0 : sin(t * (model.pendingCount > 0 ? 18 : 3) + 0.3) * (model.pendingCount > 0 ? -12 : -2)),
                                                  axis: (x: 0, y: 1, z: 0), anchor: UnitPoint(x: 0.56, y: 0.26), perspective: 0.12)
                        } else { Image(nsImage: sprite).resizable().scaledToFit() }
                    }
                        .padding(10)
                        .rotationEffect(.degrees(floating * (model.pendingCount > 0 ? 3 : 1)))
                        .offset(y: floating * 3)
                        .shadow(color: PetTheme.gold.opacity(model.pendingCount > 0 ? 0.35 : 0.10), radius: 7)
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
                Text(model.pendingCount > 0 ? "有话等你看" : "春秋蝉")
                    .font(.system(size: 11, weight: .medium))
                    .foregroundStyle(PetTheme.gold)
                    .padding(.horizontal, 9).padding(.vertical, 4)
                    .background(.black.opacity(0.7), in: Capsule())
            }
        }
        .accessibilityLabel("春秋蝉桌宠，点击展开回复，拖动改变位置")
        .accessibilityValue(model.pendingCount > 0 ? "\(model.pendingCount) 条待处理" : "等待来信")
    }
}

struct DesktopReplyView: View {
    @ObservedObject var app: AppModel
    @ObservedObject var model: CicadaModel
    @ObservedObject var workspace: ReplyWorkspace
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

    var initialSection: Int? = nil
    var embedded = false
    var openWorkspace: (() -> Void)? = nil
    var navigateSection: ((Int) -> Void)? = nil
    var openPrompt: (() -> Void)? = nil

    private func selectSection(_ value: Int) {
        section = value
        if embedded { navigateSection?(value) }
    }

    private var active: [CicadaCard] {
        model.cards.filter { ["ready", "editing", "paused", "submitting"].contains($0.state) }
    }
    private var recent: [CicadaCard] {
        Array(model.cards.filter { ["sent", "cancelled", "error"].contains($0.state) }.reversed().prefix(3))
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
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    if section == 0 {
                        if let id = editingID, let card = model.cards.first(where: { $0.id == id }) {
                            editPane(card)
                        } else {
                            if active.isEmpty && recent.isEmpty {
                                VStack(alignment: .leading, spacing: 12) {
                                    Text("把回复放到桌面上").font(.title3.weight(.medium))
                                    Text("候选就绪后留 3 秒给你选择\n不操作就按默认回复继续\n点编辑，会先暂停这条的倒计时")
                                        .foregroundStyle(PetTheme.muted).lineSpacing(6)
                                    Text("拖动知了移动位置，点击知了收放气泡")
                                        .font(.caption).foregroundStyle(PetTheme.gold)
                                }.padding(.vertical, 14)
                            }
                            ForEach(active + recent) { card in cardView(card) }
                        }
                    } else if section == 1 { growthPane }
                    else { settingsPane }
                }.frame(maxWidth: .infinity, alignment: .leading)
            }
            .frame(maxHeight: .infinity)
            Divider().overlay(PetTheme.gold.opacity(0.22))
            HStack {
                Button {
                    app.toggleRunning()
                } label: {
                    Label(app.actionTitle,
                          systemImage: app.running ? "pause.fill" : "play.fill")
                }.disabled(app.isBusy)
                Spacer()
                if app.demoVisible {
                    Button("两人来信") { selectSection(0); app.startPairDemo() }
                } else {
                    Button("刷新") { Task { await app.refreshCloud(); await model.refresh() } }
                }
            }.font(.subheadline.weight(.medium))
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
            workspace.reconcile(cards: model.cards)
        }
        .onChange(of: initialSection) { _, value in if let value { section = value } }
        .onChange(of: model.cards) { _, cards in
            workspace.reconcile(cards: cards)
        }
    }

    private func cardView(_ card: CicadaCard) -> some View {
        VStack(alignment: .leading, spacing: 9) {
            HStack {
                Text(card.contactName).font(.headline)
                Spacer()
                TimelineView(.periodic(from: .now, by: 0.2)) { _ in
                    Text(card.state == "ready" ? "\(model.secondsRemaining(for: card)) 秒后默认" :
                         (app.isDemo && card.state == "sent" ? "已模拟发出" : card.statusLabel))
                    .font(.caption).foregroundStyle(PetTheme.gold)
                }
            }
            Text(card.incoming).font(.subheadline).fixedSize(horizontal: false, vertical: true)
                .foregroundStyle(PetTheme.muted).textSelection(.enabled)
            if ["ready", "editing", "paused"].contains(card.state) {
                HStack {
                    Button(card.state == "editing" ? "继续编辑" : "我改一句") { beginEdit(card) }
                        .accessibilityIdentifier("edit-\(card.id)")
                        .disabled(!model.running || model.isBusy(for: card.id) || card.state == "paused")
                    Spacer()
                    Button("这条不发") { Task { await model.cancel(cardID: card.id) } }
                        .accessibilityIdentifier("cancel-\(card.id)")
                        .disabled(model.isBusy(for: card.id))
                }.font(.caption.weight(.medium)).foregroundStyle(PetTheme.gold)
                ForEach(Array(card.candidates.enumerated()), id: \.element.id) { index, candidate in
                    Button {
                        Task { await model.choose(cardID: card.id, candidateID: candidate.id) }
                    } label: {
                        HStack(alignment: .top, spacing: 9) {
                            Image(systemName: card.selectedID == candidate.id ? "checkmark.circle.fill" : "circle")
                                .foregroundStyle(PetTheme.gold)
                            VStack(alignment: .leading, spacing: 4) {
                                Text(index == 0 ? "默认回复" : "换个说法")
                                    .font(.caption2).foregroundStyle(PetTheme.muted)
                                ForEach(Array(candidate.messages.enumerated()), id: \.offset) { _, text in
                                    Text(text).font(.subheadline).fixedSize(horizontal: false, vertical: true)
                                }
                            }
                            Spacer(minLength: 0)
                        }.padding(10).frame(maxWidth: .infinity, alignment: .leading)
                            .background(PetTheme.gold.opacity(card.selectedID == candidate.id ? 0.12 : 0.04), in: RoundedRectangle(cornerRadius: 12))
                    }
                    .accessibilityLabel("发送方案 \(index + 1)：\(candidate.messages.joined(separator: "，"))")
                    .disabled(!model.running || !card.isActionable || model.isBusy(for: card.id))
                }
            } else {
                ForEach(Array(card.chosenMessages.enumerated()), id: \.offset) { _, text in
                    Text(text).font(.subheadline).padding(8).background(PetTheme.gold.opacity(0.10), in: RoundedRectangle(cornerRadius: 9))
                }
                if !card.error.isEmpty { Text(card.error).font(.caption).foregroundStyle(.orange) }
                if ["sent", "cancelled", "error"].contains(card.state) {
                    Button("这句像不像我") {
                        feedbackID = card.id; rewrite = ""; approved = false; general = false
                        selectSection(1); requestEditingFocus()
                    }.font(.caption).foregroundStyle(PetTheme.gold)
                        .accessibilityIdentifier("feedback-\(card.id)")
                }
            }
        }.padding(12).background(.white.opacity(0.035), in: RoundedRectangle(cornerRadius: 15))
    }

    private func beginEdit(_ card: CicadaCard) {
        Task { @MainActor in
            if await model.beginEditing(cardID: card.id) {
                let current = model.cards.first { $0.id == card.id } ?? card
                editText = editDrafts[card.id] ?? (current.chosenMessages.isEmpty
                            ? current.candidates.first(where: { $0.id == current.selectedID })?.messages ?? []
                            : current.chosenMessages).joined(separator: "\n")
                editingID = card.id
                requestEditingFocus()
            }
        }
    }

    private func editPane(_ card: CicadaCard) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("给 \(card.contactName)").font(.headline)
                Spacer()
                Button("返回候选") { editingID = nil }
            }
            Label("这条自动发送已暂停", systemImage: "pause.circle").font(.caption).foregroundStyle(PetTheme.gold)
            Text(card.incoming).font(.subheadline).foregroundStyle(PetTheme.muted)
            TextEditor(text: Binding(get: { editText }, set: { editText = $0; editDrafts[card.id] = $0 }))
                .font(.body).scrollContentBackground(.hidden)
                .frame(minHeight: 160).padding(8).background(.white.opacity(0.05), in: RoundedRectangle(cornerRadius: 10))
                .accessibilityLabel("编辑回复，每行一条")
            Text("每行一条，最多三条。收起气泡也不会恢复倒计时。")
                .font(.caption).foregroundStyle(PetTheme.muted)
            if app.demoVisible {
                Text("演示改稿自动保存在本机，重开后可点“继续编辑”找回。")
                    .font(.caption2).foregroundStyle(PetTheme.muted)
            }
            HStack {
                Button("这条不发") { Task { await model.cancel(cardID: card.id); editingID = nil } }
                Spacer()
                Button("确认发送") {
                    Task { if await model.submitEdit(cardID: card.id, messages: lines(editText)) {
                        editingID = nil; editDrafts.removeValue(forKey: card.id)
                    } }
                }.disabled(!model.running || model.isBusy(for: card.id))
                    .foregroundStyle(PetTheme.gold)
            }
        }
    }

    @ViewBuilder private var growthPane: some View {
        if let id = feedbackID, let card = model.cards.first(where: { $0.id == id }) {
            VStack(alignment: .leading, spacing: 10) {
                HStack { Text("改一句，更像你").font(.headline); Spacer(); Button("返回") { feedbackID = nil } }
                Text("\(card.contactName)：\(card.incoming)").font(.caption).foregroundStyle(PetTheme.muted)
                Picker("问题", selection: $workspace.tag) {
                    ForEach(["not_me", "too_preachy", "too_long", "repetitive", "good"], id: \.self) { key in
                        Text(CicadaFeedback.tagLabels[key] ?? key).tag(key)
                    }
                }
                TextEditor(text: $workspace.rewrite).frame(minHeight: 115).scrollContentBackground(.hidden)
                    .padding(8).background(.white.opacity(0.05), in: RoundedRectangle(cornerRadius: 10))
                    .accessibilityLabel("本人认可的改稿，每行一条")
                Toggle("作为通用表达参考", isOn: $workspace.general).font(.caption)
                Toggle(rewrite.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                       ? "确认只记录问题，不学习模型原话" : "这是我认可的说法，可用于后续参考", isOn: $workspace.approved)
                    .font(.caption)
                Button("保存反馈") {
                    Task {
                        let value = rewrite.trimmingCharacters(in: .whitespacesAndNewlines)
                        if await model.recordFeedback(cardID: id, tag: tag, rewrite: value.isEmpty ? [] : lines(value),
                                                      scope: general ? "general" : "peer", approved: approved) {
                            feedbackID = nil
                        }
                    }
                }.disabled(!approved || model.isBusy(for: id)).foregroundStyle(PetTheme.gold)
            }
        } else {
            Text("\(model.approvedExampleCount) 条已认可的表达").font(.headline)
            Text("只参考你明确认可的改稿，不把自动回复当作你的风格。")
                .font(.caption).foregroundStyle(PetTheme.muted)
            ForEach(Array(model.feedback.reversed())) { row in
                VStack(alignment: .leading, spacing: 7) {
                    Text("\(row.tagLabel) · \(row.scope == "general" ? "通用" : "仅这个联系人")").font(.caption).foregroundStyle(PetTheme.gold)
                    ForEach(Array(row.rewrite.enumerated()), id: \.offset) { _, text in Text(text).font(.subheadline) }
                    Button("撤回这条参考") { Task { _ = await model.removeFeedback(id: row.id) } }
                        .font(.caption).disabled(model.isBusy(for: row.id))
                }.padding(12).frame(maxWidth: .infinity, alignment: .leading)
                    .background(.white.opacity(0.035), in: RoundedRectangle(cornerRadius: 12))
            }
            if model.feedback.isEmpty { Text("从已发回复的“这句像不像我”开始") .font(.subheadline).padding(.top, 12) }
        }
    }

    private var settingsPane: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("主界面与桌宠共用一个智了").font(.headline)
            Text("拖动知了调整位置，右上角关闭只收起气泡。主界面可以显示或隐藏桌宠，退出智了会一起关闭。")
                .font(.caption).foregroundStyle(PetTheme.muted)
            Divider()
            Text("本机微信").font(.subheadline.weight(.medium))
            Text(app.connectionLabel).font(.caption).foregroundStyle(PetTheme.gold)
            if let verifiedAt = app.filehelperVerifiedAt {
                HStack(spacing: 6) {
                    Image(systemName: "checkmark.seal.fill")
                    Text("文件助手已实发并核对同账号回执")
                    Text(verifiedAt, style: .time).monospacedDigit()
                }.font(.caption).foregroundStyle(.green)
            }
            if app.localConnected {
                Text("微信需保持登录，Mac 需开机。启动后只处理勾选好友的新私聊；已读和免打扰不影响回复。")
                    .font(.caption).foregroundStyle(PetTheme.muted)
                HStack {
                    Button("刷新微信状态") { Task { await app.refreshCloud() } }
                    Spacer()
                    Button("检测收发") { Task { await app.testLocalConnection() } }
                        .disabled(app.running || app.starting)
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
            if let code = app.localCode, !code.isEmpty {
                Text("诊断编号：\(code)").font(.caption2).foregroundStyle(PetTheme.muted).textSelection(.enabled)
            }
            ForEach(Array(app.localProgress.enumerated()), id: \.offset) { _, row in
                HStack(alignment: .top, spacing: 8) {
                    Text(Date(timeIntervalSince1970: row.time), style: .time).monospacedDigit()
                    Text(row.message).fixedSize(horizontal: false, vertical: true)
                }.font(.caption2).foregroundStyle(PetTheme.muted)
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

    private func lines(_ value: String) -> [String] {
        value.components(separatedBy: .newlines).map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }.filter { !$0.isEmpty }
    }
}
