import SwiftUI
import AppKit

enum WorkspaceSection: String, CaseIterable, Identifiable {
    case overview, chats, contacts, replies, growth, prompt, connection
    var id: String { rawValue }
    var title: String {
        switch self {
        case .overview: return "总览"
        case .chats: return "会话"
        case .contacts: return "联系人"
        case .replies: return "回复现场"
        case .growth: return "语气成长"
        case .prompt: return "回复提示词"
        case .connection: return "连接与设置"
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
    var subtitle: String {
        switch self {
        case .overview: return "让回复自然发生，也始终留一点余地给你。"
        case .chats: return "查看联系人与回复，完整会话可在微信核对。"
        case .contacts: return "只回复你选中的人。"
        case .replies: return "查看候选、改一句，或让这一条先不发。"
        case .growth: return "从你认可的表达中，慢慢学会你的语气。"
        case .prompt: return "把你的表达习惯和回复边界写在这里。"
        case .connection: return "连接本机微信，检测收发和管理桌宠。"
        }
    }
}

@MainActor
final class WorkspaceNavigation: ObservableObject {
    @Published var selection: WorkspaceSection = .overview
}

@MainActor
struct MainWorkspaceView: View {
    @ObservedObject var app: AppModel
    @ObservedObject var cicada: CicadaModel
    @ObservedObject var pet: PetPresence
    @ObservedObject var navigation: WorkspaceNavigation
    @ObservedObject var replyUI: ReplyWorkspace
    let showReplyBubble: () -> Void
    let focusEditing: () -> Void

    @State private var contactSearch = ""
    @State private var selectedContactID: String?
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
         replyUI: ReplyWorkspace, showReplyBubble: @escaping () -> Void,
         focusEditing: @escaping () -> Void) {
        self.app = app
        self.cicada = app.cicada
        self.pet = pet
        self.navigation = navigation
        self.replyUI = replyUI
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
    }

    private var sidebar: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: 11) {
                cicadaArt.frame(width: 42, height: 48)
                VStack(alignment: .leading, spacing: 3) {
                    Text("智了").font(.system(size: 23, weight: .semibold))
                    Text("春秋蝉 · 一体版").font(.system(size: 10)).foregroundStyle(PetTheme.muted)
                }
            }.padding(.horizontal, 20).padding(.top, 28).padding(.bottom, 30)
            Text("工作台").font(.system(size: 10, weight: .medium)).foregroundStyle(PetTheme.muted)
                .padding(.horizontal, 25).padding(.bottom, 10)
            ForEach(WorkspaceSection.allCases) { section in
                Button { navigation.selection = section } label: {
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
                    .foregroundStyle(navigation.selection == section ? PetTheme.gold : textColor.opacity(0.72))
                    .padding(.horizontal, 13).frame(height: 41)
                    .background(navigation.selection == section ? PetTheme.gold.opacity(0.10) : .clear,
                                in: RoundedRectangle(cornerRadius: 9))
                    .contentShape(Rectangle())
                }.accessibilityIdentifier("navigation-\(section.rawValue)")
                    .padding(.horizontal, 12).padding(.bottom, 4)
            }
            Spacer(minLength: 20)
            VStack(alignment: .leading, spacing: 13) {
                HStack {
                    Image(systemName: "sparkle").foregroundStyle(PetTheme.gold)
                    Text("桌面春秋蝉").font(.system(size: 12))
                    Spacer()
                    Toggle("显示桌宠", isOn: $pet.enabled).labelsHidden().toggleStyle(.switch).controlSize(.mini)
                        .accessibilityIdentifier("pet-visibility-toggle")
                }
                Button(action: showReplyBubble) {
                    HStack { Text("展开回复气泡"); Spacer(); Image(systemName: "arrow.up.right") }
                        .font(.system(size: 11)).foregroundStyle(PetTheme.muted)
                }
                Divider().overlay(border)
                HStack(spacing: 6) {
                    Circle().fill(app.running ? Color.green.opacity(0.8) : PetTheme.muted).frame(width: 5, height: 5)
                    Text(app.sourceLabel).font(.system(size: 10))
                    Spacer()
                    Text("v0.3").font(.system(size: 10, design: .monospaced))
                }.foregroundStyle(PetTheme.muted)
            }.padding(17).background(.white.opacity(0.025), in: RoundedRectangle(cornerRadius: 12))
                .padding(12)
        }.frame(width: 190).background(Color.black.opacity(0.28))
    }

    private var header: some View {
        HStack(alignment: .top) {
            VStack(alignment: .leading, spacing: 7) {
                Text(navigation.selection.title).font(.system(size: 25, weight: .semibold))
                Text(navigation.selection.subtitle).font(.system(size: 12)).foregroundStyle(PetTheme.muted)
            }
            Spacer(minLength: 12)
            VStack(alignment: .trailing, spacing: 8) {
                HStack(spacing: 6) {
                    Circle().fill(app.cloudConnected ? Color.green.opacity(0.8) : PetTheme.gold).frame(width: 5, height: 5)
                    Text(app.connectionLabel).font(.system(size: 10, weight: .medium))
                }.foregroundStyle(PetTheme.muted).padding(.horizontal, 10).padding(.vertical, 7)
                    .background(.white.opacity(0.035), in: Capsule())
                Button { app.toggleRunning() } label: {
                    Label(app.actionTitle, systemImage: app.running ? "pause.fill" : "play.fill")
                        .font(.system(size: 12, weight: .semibold)).foregroundStyle(background)
                        .padding(.horizontal, 15).padding(.vertical, 9)
                        .background(PetTheme.gold, in: RoundedRectangle(cornerRadius: 8))
                }.disabled(app.isBusy).accessibilityIdentifier("global-toggle-running")
            }
        }.padding(.horizontal, 27).padding(.top, 29).padding(.bottom, 23)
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
                             openPrompt: { navigation.selection = .prompt })
            .id(navigation.selection)
            .padding(.horizontal, 20).padding(.bottom, 18)
        }
    }

    private var overview: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                HStack(spacing: 20) {
                    VStack(alignment: .leading, spacing: 10) {
                        HStack(spacing: 7) {
                            Circle().fill(app.running ? Color.green : PetTheme.gold.opacity(0.7)).frame(width: 6, height: 6)
                            Text(app.starting ? "正在核对微信收发" : (app.running ? "智了正在陪你回复" : (app.localConnected ? "微信已连接，等待启动" : (app.demoVisible ? "先体验智了与春秋蝉" : "连接你的真实微信"))))
                                .font(.system(size: 12, weight: .medium)).foregroundStyle(PetTheme.gold)
                        }
                        Text(app.running ? "留一点时间，选一句像你的。" : "你的语气，你来做主。")
                            .font(.system(size: 24, weight: .medium))
                        Text(app.localConnected ? "直接通过本机微信收发，仅回复已勾选的个人私聊。主界面与桌宠实时共用候选和编辑稿。" : (app.demoVisible ? "当前为本机演示，所有来信和回复都留在这台电脑。" : "保持 Mac 微信已登录。连接后可勾选好友、编辑提示词，再启动自动回复。"))
                            .font(.system(size: 12)).foregroundStyle(PetTheme.muted)
                            .fixedSize(horizontal: false, vertical: true)
                        HStack(spacing: 11) {
                            Button { app.toggleRunning() } label: {
                                Label(app.actionTitle,
                                      systemImage: app.running ? "pause.fill" : "play.fill")
                                    .font(.system(size: 12, weight: .semibold))
                                    .padding(.horizontal, 16).padding(.vertical, 10)
                                    .foregroundStyle(background).background(PetTheme.gold, in: RoundedRectangle(cornerRadius: 8))
                            }.disabled(app.isBusy).accessibilityIdentifier("main-toggle-running")
                            if app.demoVisible {
                                Button { app.startPairDemo() } label: {
                                    Label("体验两人来信", systemImage: "bubble.left.and.bubble.right")
                                        .font(.system(size: 12)).padding(.horizontal, 13).padding(.vertical, 10)
                                        .background(.white.opacity(0.055), in: RoundedRectangle(cornerRadius: 8))
                                }.accessibilityIdentifier("main-simulate-pair")
                            } else {
                                Button("刷新状态") { Task { await app.refreshCloud(); await cicada.refresh() } }
                                    .font(.system(size: 12)).disabled(app.isBusy)
                            }
                        }.padding(.top, 7)
                    }
                    Spacer(minLength: 0)
                    cicadaArt.frame(width: 115, height: 128).shadow(color: PetTheme.gold.opacity(0.12), radius: 24)
                }.padding(23).frame(maxWidth: .infinity, alignment: .leading)
                    .background(LinearGradient(colors: [PetTheme.gold.opacity(0.075), panel], startPoint: .topLeading, endPoint: .bottomTrailing),
                                in: RoundedRectangle(cornerRadius: 15))
                    .overlay(RoundedRectangle(cornerRadius: 15).stroke(border))
                HStack(spacing: 12) {
                    metric("回复联系人", value: "\(app.selectedCount)", suffix: "人", symbol: "person.2", destination: .contacts)
                    metric("待处理候选", value: "\(cicada.pendingCount)", suffix: "条", symbol: "text.bubble", destination: .replies)
                    metric(app.demoVisible ? "模拟已回复" : "已确认回复", value: "\(app.replyCount)", suffix: "条", symbol: "checkmark.bubble", destination: .chats)
                    metric("认可的表达", value: "\(cicada.approvedExampleCount)", suffix: "条", symbol: "leaf", destination: .growth)
                }
                HStack(alignment: .top, spacing: 16) {
                    VStack(alignment: .leading, spacing: 14) {
                        HStack {
                            Text("最近回复").font(.system(size: 14, weight: .semibold))
                            Spacer()
                            Button("查看全部  ›") { navigation.selection = .replies }.font(.system(size: 11)).foregroundStyle(PetTheme.muted)
                        }
                        if cicada.cards.isEmpty {
                            VStack(alignment: .leading, spacing: 8) {
                                Image(systemName: "text.bubble").font(.system(size: 24)).foregroundStyle(PetTheme.gold.opacity(0.7))
                                Text("安静等一条来信").font(.system(size: 13))
                                Text(app.demoVisible ? "点“体验两人来信”，直接查看候选与分条回复。" : "收到勾选好友的新消息后，候选会同时出现在这里和桌面气泡。")
                                    .font(.system(size: 11)).foregroundStyle(PetTheme.muted).lineSpacing(3)
                            }.frame(maxWidth: .infinity, alignment: .leading).padding(.vertical, 11)
                        } else {
                            ForEach(Array(cicada.cards.reversed().prefix(3))) { card in
                                Button { navigation.selection = .replies } label: {
                                    HStack(alignment: .top, spacing: 10) {
                                        avatar(card.contactName, size: 31)
                                        VStack(alignment: .leading, spacing: 4) {
                                            HStack {
                                                Text(card.contactName).font(.system(size: 12, weight: .medium))
                                                Spacer()
                                                Text(app.isDemo && card.state == "sent" ? "已模拟发出" : card.statusLabel)
                                                    .font(.system(size: 10)).foregroundStyle(PetTheme.gold)
                                            }
                                            Text(card.incoming).font(.system(size: 11)).foregroundStyle(PetTheme.muted).lineLimit(1)
                                        }
                                    }.contentShape(Rectangle())
                                }
                            }
                        }
                    }.padding(18).frame(maxWidth: .infinity, alignment: .topLeading)
                        .frame(minHeight: 184).background(panel, in: RoundedRectangle(cornerRadius: 13))
                    VStack(alignment: .leading, spacing: 12) {
                        HStack { Text("桌面陪伴").font(.system(size: 14, weight: .semibold)); Spacer(); Image(systemName: "sparkle").foregroundStyle(PetTheme.gold) }
                        Text("主窗口管理全局，春秋蝉陪在桌面。")
                            .font(.system(size: 12)).fixedSize(horizontal: false, vertical: true)
                        Text("点击桌宠展开候选，拖动调整位置。两处的编辑稿与回复状态实时共用。")
                            .font(.system(size: 11)).foregroundStyle(PetTheme.muted).lineSpacing(4)
                        Spacer(minLength: 3)
                        Toggle("显示桌面春秋蝉", isOn: $pet.enabled).toggleStyle(.switch).controlSize(.small).font(.system(size: 11))
                    }.padding(18).frame(width: 205, alignment: .leading).frame(minHeight: 184)
                        .background(panel, in: RoundedRectangle(cornerRadius: 13))
                }
            }.padding(.horizontal, 26).padding(.bottom, 25)
        }
    }

    private func metric(_ title: String, value: String, suffix: String, symbol: String, destination: WorkspaceSection) -> some View {
        Button { navigation.selection = destination } label: {
            VStack(alignment: .leading, spacing: 12) {
                HStack { Text(title); Spacer(minLength: 1); Image(systemName: symbol).foregroundStyle(PetTheme.gold.opacity(0.65)) }
                    .font(.system(size: 10)).foregroundStyle(PetTheme.muted)
                HStack(alignment: .firstTextBaseline, spacing: 5) {
                    Text(value).font(.system(size: 25, weight: .medium, design: .rounded))
                    Text(suffix).font(.system(size: 10)).foregroundStyle(PetTheme.muted)
                }
            }.padding(15).frame(maxWidth: .infinity, alignment: .leading)
                .background(panel, in: RoundedRectangle(cornerRadius: 12))
        }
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
            if !app.isDemo {
                Text("这里的备注只保留在本次使用中；联系人勾选会保存并立即生效。")
                    .font(.system(size: 11)).foregroundStyle(PetTheme.muted)
            }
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
                                TextField("添加备注：关系、称呼或交流偏好", text: Binding(
                                    get: { app.contact(person.id)?.note ?? "" },
                                    set: { app.updateNote(person.id, $0) }))
                                    .textFieldStyle(.plain).font(.system(size: 11)).foregroundStyle(PetTheme.muted)
                                    .accessibilityLabel("\(person.name)的备注")
                            }.frame(maxWidth: .infinity, alignment: .leading)
                            Toggle("回复\(person.name)", isOn: Binding(get: { app.contact(person.id)?.isSelected ?? false },
                                                                          set: { app.setSelected(person.id, $0) }))
                                .labelsHidden().toggleStyle(.switch).controlSize(.small).disabled(app.isBusy)
                                .accessibilityIdentifier("contact-toggle-\(person.id)")
                        }.padding(15).background(panel, in: RoundedRectangle(cornerRadius: 11))
                    }
                    if filteredContacts.isEmpty { emptyState("没有找到联系人", detail: contactSearch.isEmpty ? "保持微信已登录，在“连接与设置”中连接本机微信后刷新。" : "换一个名字或备注试试。", symbol: "person.crop.circle.badge.questionmark") }
                }
            }
        }.padding(.horizontal, 26).padding(.bottom, 22)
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
                emptyState("完整会话请在微信查看", detail: "这里显示联系人与新回复候选，完整聊天记录请在微信查看。你可以前往“回复现场”选择或修改回复。", symbol: "bubble.left.and.text.bubble.right")
                Button("查看回复现场") { navigation.selection = .replies }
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
