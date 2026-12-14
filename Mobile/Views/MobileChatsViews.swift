import SwiftUI

struct MobileChatsView: View {
    @EnvironmentObject private var model: AppModel
    @State private var search = ""
    private var rows: [Person] { model.contacts.filter { search.isEmpty || $0.name.localizedCaseInsensitiveContains(search) } }
    var body: some View {
        List {
            Section {
                Text(model.isDemo ? "虚构联系人 · 勾选后仅参与本机演示" : "服务端联系人 · 勾选后参与自动回复")
                    .font(.caption).foregroundStyle(MobileTheme.muted)
            }
            ForEach(rows) { person in
                HStack(spacing: 12) {
                    Toggle(isOn: Binding(get: { model.contact(person.id)?.isSelected ?? false }, set: { model.setSelected(person.id, $0) })) {
                        EmptyView()
                    }.labelsHidden().toggleStyle(.switch).fixedSize()
                        .accessibilityLabel("选择" + person.name).accessibilityIdentifier("contact-select-" + person.id)
                    NavigationLink {
                        MobileChatDetailView(contactID: person.id)
                    } label: {
                        HStack(spacing: 12) {
                            MobileAvatar(person: person)
                            VStack(alignment: .leading, spacing: 5) {
                                Text(person.name).font(.headline)
                                Text(model.lastMessage(person.id)).font(.caption).foregroundStyle(MobileTheme.muted).lineLimit(2)
                            }
                        }.padding(.vertical, 6)
                    }.accessibilityIdentifier("contact-open-" + person.id)
                }
            }
        }.scrollContentBackground(.hidden).background(MobileTheme.background)
            .navigationTitle("会话").searchable(text: $search, prompt: "搜索联系人")
            .overlay { if model.contacts.isEmpty { ContentUnavailableView("还没有联系人", systemImage: "person.2", description: Text("连接服务后刷新名单，或回到离线演示。")) } }
    }
}

struct MobileChatDetailView: View {
    @EnvironmentObject private var model: AppModel
    let contactID: String
    @State private var showsPracticeComposer = false
    @State private var opensPracticeAfterDismissal = false
    @State private var showsPractice = false
    @FocusState private var focused: Bool
    private var draft: Binding<String> {
        Binding(get: { model.draft(for: contactID) }, set: { model.updateDraft($0, for: contactID) })
    }
    var body: some View {
        VStack(spacing: 0) {
            if let person = model.contact(contactID) {
                ScrollViewReader { proxy in
                    ScrollView {
                        LazyVStack(alignment: .leading, spacing: 16) {
                            HStack(spacing: 12) {
                                MobileAvatar(person: person)
                                VStack(alignment: .leading, spacing: 4) {
                                    Text(person.name).font(.headline)
                                    Text(person.isSelected ? "已参与回复" : "未参与回复").font(.caption).foregroundStyle(MobileTheme.muted)
                                }
                                Spacer()
                            }.mobileSurface()
                            VStack(alignment: .leading, spacing: 2) {
                                NavigationLink {
                                    MobileReviewView(peer: person.id)
                                } label: {
                                    Label("查看此人的回复", systemImage: "tray").frame(minHeight: 44)
                                }.accessibilityIdentifier("contact-replies-" + person.id)
                                NavigationLink {
                                    MobileGrowthView(peer: person.id)
                                } label: {
                                    Label("联系人的表达", systemImage: "leaf").frame(minHeight: 44)
                                }.accessibilityIdentifier("contact-expressions-" + person.id)
                                if model.demoVisible && person.isSelected {
                                    Button {
                                        showsPracticeComposer = true
                                    } label: {
                                        Label("练习回复", systemImage: "play.circle").frame(minHeight: 44)
                                    }.disabled(model.isBusy)
                                        .accessibilityIdentifier("contact-practice-" + person.id)
                                }
                            }.mobileSurface()
                            if model.isDemo {
                                Text("以下为虚构演示会话").font(.caption).foregroundStyle(MobileTheme.muted).frame(maxWidth: .infinity)
                                ForEach(model.thread(contactID)) { message in
                                    HStack {
                                        if message.isOutgoing { Spacer(minLength: 42) }
                                        Text(message.text).font(.body).textSelection(.enabled)
                                            .padding(14).background(message.isOutgoing ? MobileTheme.gold.opacity(0.14) : MobileTheme.surface,
                                                in: RoundedRectangle(cornerRadius: 17))
                                        if !message.isOutgoing { Spacer(minLength: 42) }
                                    }.id(message.id)
                                }
                            } else {
                                ContentUnavailableView("完整会话请在微信核对", systemImage: "bubble.left.and.bubble.right", description: Text("移动端展示服务状态与候选决策，不代替微信的聊天历史。"))
                            }
                        }.padding(20).mobilePage()
                    }.onChange(of: model.messages.count) { _, _ in
                        if let last = model.thread(contactID).last { withAnimation { proxy.scrollTo(last.id, anchor: .bottom) } }
                    }
                }
                if model.isDemo {
                    HStack(alignment: .bottom, spacing: 12) {
                        TextField("模拟对方发来一条消息", text: draft, axis: .vertical)
                            .lineLimit(1...4).padding(12).background(MobileTheme.surface, in: RoundedRectangle(cornerRadius: 16))
                            .focused($focused).accessibilityIdentifier("chat-composer")
                        Button {
                            model.sendDemo(draft.wrappedValue, to: contactID); focused = false
                        } label: { Image(systemName: "arrow.up").frame(width: 40, height: 40) }
                            .buttonStyle(.borderedProminent).foregroundStyle(.black)
                            .disabled(draft.wrappedValue.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                            .accessibilityLabel("加入模拟来信")
                    }.padding(16).background(.bar)
                }
            }
        }.background(MobileTheme.background).navigationTitle(model.contact(contactID)?.name ?? "会话")
            .navigationBarTitleDisplayMode(.inline)
            .sheet(isPresented: $showsPracticeComposer, onDismiss: openPreparedPractice) {
                MobileContactPracticeView(contactID: contactID) {
                    opensPracticeAfterDismissal = true
                    showsPracticeComposer = false
                }
                .presentationDetents([.medium, .large])
                .presentationDragIndicator(.visible)
            }
            .navigationDestination(isPresented: $showsPractice) { MobileReviewView(peer: contactID) }
    }

    private func openPreparedPractice() {
        guard opensPracticeAfterDismissal else { return }
        opensPracticeAfterDismissal = false
        if model.demoVisible, model.contact(contactID)?.isSelected == true { showsPractice = true }
    }
}

private struct MobileContactPracticeView: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var cicada: CicadaModel
    @Environment(\.dismiss) private var dismiss
    let contactID: String
    let onStarted: () -> Void
    @State private var incoming = ""
    @State private var error: String?

    private var canStart: Bool {
        model.demoVisible && !model.isBusy && model.contact(contactID)?.isSelected == true
    }
    private var normalizedIncoming: String { incoming.trimmingCharacters(in: .whitespacesAndNewlines) }
    private var characterCount: Int { normalizedIncoming.unicodeScalars.count }
    private var hasPending: Bool { cicada.cards.contains { $0.peer == contactID && $0.isPending } }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    if let person = model.contact(contactID) {
                        Text(person.name).font(.subheadline).foregroundStyle(MobileTheme.muted)
                    }
                    Label("模拟来信 · 无倒计时", systemImage: "bubble.left")
                        .font(.subheadline.weight(.medium))
                    TextEditor(text: $incoming)
                        .scrollContentBackground(.hidden)
                        .frame(minHeight: 96)
                        .padding(8)
                        .background(MobileTheme.surface, in: RoundedRectangle(cornerRadius: 14))
                        .accessibilityLabel("自定义模拟来信")
                        .accessibilityIdentifier("practice-incoming")
                    Text("\(characterCount) / 2000 字")
                        .font(.caption).monospacedDigit()
                        .foregroundStyle(characterCount > 2000 ? .orange : MobileTheme.muted)
                    if let error {
                        Text(error).font(.callout).foregroundStyle(.orange)
                            .accessibilityIdentifier("practice-error")
                    }
                    ViewThatFits {
                        HStack(spacing: 14) { practiceActions }
                        VStack(alignment: .leading, spacing: 14) { practiceActions }
                    }
                }.padding(22).mobilePage()
            }
            .scrollDismissesKeyboard(.interactively)
            .navigationTitle("练习回复")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("关闭") { dismiss() }
                }
            }
            .background(MobileTheme.background)
        }
    }

    @ViewBuilder
    private var practiceActions: some View {
        Button(hasPending ? "查看已有回复" : "用示例") { start(incoming: nil) }
            .buttonStyle(.bordered).disabled(!canStart)
            .accessibilityIdentifier("practice-use-example")
        Button("开始练习") { start(incoming: normalizedIncoming) }
            .buttonStyle(.borderedProminent).foregroundStyle(.black)
            .disabled(!canStart || characterCount == 0 || characterCount > 2000)
            .accessibilityIdentifier("practice-start")
    }

    private func start(incoming: String?) {
        guard canStart else { return }
        if model.startContactPractice(contactID, incoming: incoming) {
            onStarted()
        } else {
            error = model.notice ?? "暂时无法开始练习，来信内容仍保留。"
        }
    }
}
