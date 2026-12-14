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
    @EnvironmentObject private var guide: FirstRunGuide
    @Environment(\.horizontalSizeClass) private var sizeClass
    @Environment(\.scenePhase) private var scenePhase
    var opensReviewFixture = false
    @State private var columnVisibility: NavigationSplitViewVisibility = .all
    @State private var hasPreparedReviewFixture = false
    @State private var reviewFixtureSelection = MobileSection.review
    @SceneStorage("mobile.v010.section") private var selectedRaw = MobileSection.home.rawValue
    private var selection: Binding<MobileSection> {
        if opensReviewFixture { return $reviewFixtureSelection }
        return Binding(get: { MobileSection(rawValue: selectedRaw) ?? .home }, set: {
            recordMobileUITestEvent("navigation=\($0.rawValue)")
            selectedRaw = $0.rawValue
        })
    }
    private var isWide: Bool { sizeClass == .regular && UIDevice.current.userInterfaceIdiom == .pad }
    private var showsGuide: Bool {
        !opensReviewFixture && guide.isPresented && workspace.editingID == nil && workspace.feedbackID == nil
    }
    var body: some View {
        Group {
            if showsGuide {
                MobileGuideView(
                    onDemo: {
                        guard model.isDemo && !model.isBusy else { return }
                        guide.complete()
                        guard model.selectedCount > 0 else {
                            selection.wrappedValue = .chats
                            return
                        }
                        model.startPairDemo(holdForPractice: true)
                        selection.wrappedValue = .review
                    },
                    onSetup: { guide.complete(); selection.wrappedValue = .settings },
                    onFinish: { guide.complete(); selection.wrappedValue = .home }
                )
            } else {
                shell
            }
        }
        .background(MobileTheme.background)
        .onAppear {
            recordMobileUITestEvent("root=\(selectedRaw)")
            reconcileMobileDrafts(model: model, workspace: workspace, revisions: draftRevisions)
        }
        .onChange(of: scenePhase, initial: true) { _, phase in
            // Seed the actual review page once, after the test scene becomes active.
            guard opensReviewFixture, !hasPreparedReviewFixture, phase == .active else { return }
            hasPreparedReviewFixture = true
            model.startPairDemo(holdForPractice: true)
        }
        .onChange(of: cicada.cards) { _, _ in
            reconcileMobileDrafts(model: model, workspace: workspace, revisions: draftRevisions)
        }
        .onChange(of: cicada.feedback) { _, _ in
            reconcileMobileDrafts(model: model, workspace: workspace, revisions: draftRevisions)
        }
        .sheet(isPresented: Binding(get: { workspace.editingID != nil }, set: { if !$0 { workspace.cancelPendingEditingRequest(); workspace.editingID = nil } })) {
            MobileReplyEditor().presentationDetents([.large])
        }
        .sheet(isPresented: Binding(get: { workspace.feedbackID != nil }, set: { if !$0 { workspace.clearFeedback() } })) {
            MobileFeedbackEditor().presentationDetents([.large])
        }
    }

    private var shell: some View {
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
        .safeAreaInset(edge: .top, spacing: 0) {
            if let notice = cicada.notice ?? model.notice {
                HStack(alignment: .top) {
                    Text(notice).font(.caption).fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: 8)
                    Button { cicada.notice = nil; model.notice = nil } label: { Image(systemName: "xmark") }
                        .accessibilityLabel("关闭提示").frame(width: 44, height: 44)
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
    }
    @ViewBuilder private func destination(_ section: MobileSection) -> some View {
        switch section {
        case .home: MobileHomeView(openReview: { selection.wrappedValue = .review }, openChats: { selection.wrappedValue = .chats })
        case .chats: MobileChatsView()
        case .review: MobileReviewView()
        case .growth: MobileGrowthView()
        case .settings: MobileSettingsView()
        }
    }
}

struct MobileHomeView: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var cicada: CicadaModel
    @EnvironmentObject private var guide: FirstRunGuide
    let openReview: () -> Void
    let openChats: () -> Void
    private var nextPending: CicadaCard? {
        ReplyQueue.rows(cards: cicada.cards, scope: .pending).first
    }
    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 22) {
                HStack(spacing: 18) {
                    MobilePetView(size: 76).accessibilityHidden(true)
                    VStack(alignment: .leading, spacing: 7) {
                        Text(model.running ? "正在运行" : "已暂停")
                            .font(.title2.weight(.semibold)).accessibilityIdentifier("run-state")
                        Label(model.isDemo ? "离线演示 · 不发送微信消息" : "已连接服务", systemImage: model.isDemo ? "circle.dotted" : "network")
                            .font(.caption).foregroundStyle(MobileTheme.muted)
                    }
                    Spacer(minLength: 0)
                }.padding(.top, 8)

                if model.isDemo && !model.running {
                    Button {
                        guard model.isDemo && !model.isBusy else { return }
                        guard model.selectedCount > 0 else { openChats(); return }
                        if cicada.pendingCount > 0 { model.toggleRunning() }
                        else { model.startPairDemo() }
                        openReview()
                    } label: {
                        Label(demoActionTitle, systemImage: "sparkles")
                            .font(.headline)
                            .frame(maxWidth: .infinity, minHeight: 44)
                    }.buttonStyle(.borderedProminent).foregroundStyle(.black)
                        .disabled(model.isBusy).accessibilityIdentifier("demo-two-peers")
                } else {
                    Button { model.toggleRunning() } label: {
                        Label(model.actionTitle, systemImage: model.running ? "pause.fill" : "play.fill")
                            .font(.headline).frame(maxWidth: .infinity, minHeight: 44)
                    }.buttonStyle(.borderedProminent).foregroundStyle(.black)
                        .disabled(model.isBusy).accessibilityIdentifier("run-toggle")
                }

                VStack(spacing: 0) {
                    Button(action: openReview) {
                        HStack(spacing: 14) {
                            Image(systemName: "tray").foregroundStyle(MobileTheme.gold).frame(width: 24)
                            VStack(alignment: .leading, spacing: 5) {
                                Text("待回复").font(.subheadline.weight(.medium))
                                if let card = nextPending {
                                    Text(card.contactName + " · " + card.incoming)
                                        .font(.caption).foregroundStyle(MobileTheme.muted).lineLimit(2)
                                }
                            }
                            Spacer(minLength: 8)
                            Text("\(cicada.pendingCount)").font(.subheadline).monospacedDigit()
                            Image(systemName: "chevron.right").font(.caption2).foregroundStyle(MobileTheme.muted)
                        }.frame(minHeight: 52).contentShape(Rectangle())
                    }.buttonStyle(.plain).accessibilityIdentifier("home-open-review")
                    Divider().overlay(MobileTheme.gold.opacity(0.10)).padding(.vertical, 8)
                    Button(action: openChats) {
                        HStack(spacing: 14) {
                            Image(systemName: "person.2").foregroundStyle(MobileTheme.gold).frame(width: 24)
                            Text("联系人").font(.subheadline.weight(.medium))
                            Spacer(minLength: 8)
                            Text("\(model.selectedCount) 人已选").font(.subheadline).foregroundStyle(MobileTheme.muted)
                            Image(systemName: "chevron.right").font(.caption2).foregroundStyle(MobileTheme.muted)
                        }.frame(minHeight: 44).contentShape(Rectangle())
                    }.buttonStyle(.plain).accessibilityIdentifier("home-open-chats")
                }.mobileSurface()

                if !model.isDemo {
                    Button { Task { await model.refreshCloud(); await cicada.refresh() } } label: {
                        Label("刷新状态", systemImage: "arrow.clockwise").frame(minHeight: 44)
                    }.font(.subheadline).disabled(model.isBusy)
                }
            }.padding(22).frame(maxWidth: 640).frame(maxWidth: .infinity, alignment: .top)
        }.background(MobileTheme.background).navigationTitle("智了").navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("帮助", systemImage: "questionmark.circle") { guide.restart() }
                        .labelStyle(.titleAndIcon).frame(minHeight: 44)
                        .accessibilityIdentifier("home-help")
                }
            }
    }

    private var demoActionTitle: String {
        if model.selectedCount == 0 { return "选择演示联系人" }
        if cicada.pendingCount > 0 { return "继续演示" }
        return model.selectedCount == 1 ? "体验一人来信" : "体验两人来信"
    }
}
