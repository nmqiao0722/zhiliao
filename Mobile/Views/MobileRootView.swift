import SwiftUI

enum MobileSection: String, CaseIterable, Identifiable {
    case home, chats, review, growth, settings
    var id: String { rawValue }
    var title: String {
        switch self { case .home: "智了"; case .chats: "会话"; case .review: "待回复"; case .growth: "成长"; case .settings: "设置" }
    }
    var symbol: String {
        switch self { case .home: "sparkle"; case .chats: "bubble.left.and.bubble.right"; case .review: "tray"; case .growth: "leaf"; case .settings: "slider.horizontal.3" }
    }
}

struct MobileRootView: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var cicada: CicadaModel
    @EnvironmentObject private var workspace: ReplyWorkspace
    @EnvironmentObject private var draftRevisions: MobileDraftRevisions
    @Environment(\.horizontalSizeClass) private var sizeClass
    @State private var columnVisibility: NavigationSplitViewVisibility = .all
    @SceneStorage("mobile.v03.section") private var selectedRaw = MobileSection.home.rawValue
    private var selection: Binding<MobileSection> {
        Binding(get: { MobileSection(rawValue: selectedRaw) ?? .home }, set: {
            recordMobileUITestEvent("navigation=\($0.rawValue)")
            selectedRaw = $0.rawValue
        })
    }
    private var isWide: Bool { sizeClass == .regular && UIDevice.current.userInterfaceIdiom == .pad }
    var body: some View {
        Group {
            if isWide {
                NavigationSplitView(columnVisibility: $columnVisibility) {
                    List(MobileSection.allCases) { section in
                        Button { selection.wrappedValue = section } label: {
                            Label(section.title, systemImage: section.symbol)
                                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                                .contentShape(Rectangle())
                        }.buttonStyle(.plain)
                            .foregroundStyle(selection.wrappedValue == section ? MobileTheme.gold : .primary)
                            .listRowBackground(selection.wrappedValue == section ? MobileTheme.gold.opacity(0.12) : .clear)
                            .accessibilityAddTraits(selection.wrappedValue == section ? .isSelected : [])
                            .accessibilityIdentifier("nav-" + section.rawValue)
                    }
                    .navigationTitle("智了")
                    .navigationSplitViewColumnWidth(min: 210, ideal: 240, max: 300)
                    .safeAreaInset(edge: .bottom) {
                        Text("你的语气，慢慢长成。")
                            .font(.caption).foregroundStyle(MobileTheme.muted).padding(22)
                    }
                } detail: { NavigationStack { destination(selection.wrappedValue) } }
                .navigationSplitViewStyle(.balanced)
            } else {
                TabView(selection: selection) {
                    ForEach(MobileSection.allCases) { section in
                        NavigationStack { destination(section) }
                            .tabItem { Label(section.title, systemImage: section.symbol) }
                            .tag(section)
                    }
                }
            }
        }
        .background(MobileTheme.background)
        .onAppear {
            recordMobileUITestEvent("root=\(selectedRaw)")
            reconcileMobileDrafts(model: model, workspace: workspace, revisions: draftRevisions)
        }
        .onChange(of: cicada.cards) { _, _ in
            reconcileMobileDrafts(model: model, workspace: workspace, revisions: draftRevisions)
        }
        .onChange(of: cicada.feedback) { _, _ in
            reconcileMobileDrafts(model: model, workspace: workspace, revisions: draftRevisions)
        }
        .overlay(alignment: .top) {
            if let notice = cicada.notice ?? model.notice {
                HStack(alignment: .top) {
                    Text(notice).font(.caption).fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: 8)
                    Button { cicada.notice = nil; model.notice = nil } label: { Image(systemName: "xmark") }
                        .accessibilityLabel("关闭提示").frame(width: 36, height: 36)
                }
                .padding(12).background(.regularMaterial, in: RoundedRectangle(cornerRadius: 16))
                .frame(maxWidth: 600).padding(.horizontal, 18).padding(.top, 8)
                .task(id: notice) {
                    try? await Task.sleep(for: .seconds(3))
                    if !Task.isCancelled {
                        if cicada.notice == notice { cicada.notice = nil }
                        if model.notice == notice { model.notice = nil }
                    }
                }
            }
        }
        .sheet(isPresented: Binding(get: { workspace.editingID != nil }, set: { if !$0 { workspace.cancelPendingEditingRequest(); workspace.editingID = nil } })) {
            MobileReplyEditor().presentationDetents([.large])
        }
        .sheet(isPresented: Binding(get: { workspace.feedbackID != nil }, set: { if !$0 { workspace.clearFeedback() } })) {
            MobileFeedbackEditor().presentationDetents([.large])
        }
    }
    @ViewBuilder private func destination(_ section: MobileSection) -> some View {
        switch section {
        case .home: MobileHomeView(openReview: { selection.wrappedValue = .review })
        case .chats: MobileChatsView(openReview: { selection.wrappedValue = .review })
        case .review: MobileReviewView()
        case .growth: MobileGrowthView()
        case .settings: MobileSettingsView()
        }
    }
}

struct MobileHomeView: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var cicada: CicadaModel
    let openReview: () -> Void
    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 24) {
                HStack {
                    Label(model.isDemo ? "离线演示" : "远程服务", systemImage: model.isDemo ? "circle.dotted" : "network")
                        .font(.caption.weight(.medium)).foregroundStyle(MobileTheme.gold)
                    Spacer()
                    Text("v0.3 · 原生移动端").font(.caption2).foregroundStyle(MobileTheme.muted)
                }
                VStack(spacing: 8) {
                    MobilePetView()
                    Text("慢慢熟悉，越来越像你。")
                        .font(.system(.title2, design: .rounded, weight: .semibold))
                    Text(model.running ? "智了正在守候新的来信" : "留一点时间，给自己的语气")
                        .font(.subheadline).foregroundStyle(MobileTheme.muted)
                }.frame(maxWidth: .infinity).padding(.vertical, 12)
                HStack(spacing: 12) {
                    metric("待处理", value: cicada.pendingCount, symbol: "tray")
                    metric("已选联系人", value: model.selectedCount, symbol: "person.2")
                    metric("语气参考", value: cicada.approvedExampleCount, symbol: "leaf")
                }
                VStack(alignment: .leading, spacing: 16) {
                    HStack {
                        Label(model.running ? "正在运行" : "已暂停", systemImage: model.running ? "waveform" : "pause.circle")
                            .font(.headline).accessibilityIdentifier("run-state")
                        Spacer()
                        Button(model.actionTitle) { model.toggleRunning() }
                            .buttonStyle(.borderedProminent).foregroundStyle(.black)
                            .disabled(model.isBusy).accessibilityIdentifier("run-toggle")
                    }
                    Text(model.isDemo ? "所有来信与回复均为虚构示例。离开应用会立即暂停演示，回来后由你重新开始。" : "服务端负责真实收发。手机退出或进入后台不会自动停止远程服务。")
                        .font(.caption).foregroundStyle(MobileTheme.muted).fixedSize(horizontal: false, vertical: true)
                    if model.isDemo {
                        Button { model.startPairDemo(); openReview() } label: {
                            Label("体验两位好友同时来信", systemImage: "sparkles").frame(maxWidth: .infinity)
                        }.buttonStyle(.bordered).accessibilityIdentifier("demo-two-peers")
                    } else {
                        Button { Task { await model.refreshCloud(); await cicada.refresh() } } label: {
                            Label("刷新服务状态", systemImage: "arrow.clockwise")
                        }.disabled(model.isBusy)
                    }
                }.mobileSurface()
                Button(action: openReview) {
                    HStack(spacing: 14) {
                        Image(systemName: "text.bubble").font(.title2)
                        VStack(alignment: .leading, spacing: 4) {
                            Text("每一次回复，都留一点余地").font(.headline)
                            Text("3 秒候选 · 接手编辑 · 慢慢学习你的表达").font(.caption).foregroundStyle(MobileTheme.muted)
                        }
                        Spacer(); Image(systemName: "chevron.right")
                    }.foregroundStyle(MobileTheme.gold).mobileSurface()
                }.buttonStyle(.plain)
                Text(model.isDemo
                    ? "Mac 关闭后持续自动聊，需要独立运行的服务。离线演示无需账号、令牌或微信权限。"
                    : "远程服务负责收发与运行；请在微信核对真实消息与回执。")
                    .font(.caption).foregroundStyle(MobileTheme.muted).fixedSize(horizontal: false, vertical: true)
            }.padding(22).mobilePage()
        }.background(MobileTheme.background).navigationTitle("智了").navigationBarTitleDisplayMode(.inline)
    }
    private func metric(_ label: String, value: Int, symbol: String) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            Image(systemName: symbol).foregroundStyle(MobileTheme.gold)
            Text("\(value)").font(.system(.title, design: .rounded, weight: .medium))
            Text(label).font(.caption2).foregroundStyle(MobileTheme.muted)
        }.frame(maxWidth: .infinity, alignment: .leading).padding(14)
            .background(MobileTheme.surface, in: RoundedRectangle(cornerRadius: 18))
    }
}
