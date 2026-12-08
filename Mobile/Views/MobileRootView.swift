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
    @State private var columnVisibility: NavigationSplitViewVisibility = .all
    @SceneStorage("mobile.v04.section") private var selectedRaw = MobileSection.home.rawValue
    private var selection: Binding<MobileSection> {
        Binding(get: { MobileSection(rawValue: selectedRaw) ?? .home }, set: {
            recordMobileUITestEvent("navigation=\($0.rawValue)")
            selectedRaw = $0.rawValue
        })
    }
    private var isWide: Bool { sizeClass == .regular && UIDevice.current.userInterfaceIdiom == .pad }
    private var showsGuide: Bool {
        guide.isPresented && workspace.editingID == nil && workspace.feedbackID == nil
    }
    var body: some View {
        ZStack {
            shell
                .allowsHitTesting(!showsGuide)
                .accessibilityHidden(showsGuide)
            if showsGuide {
                MobileGuideView(
                    onDemo: {
                        guard model.isDemo && !model.isBusy else { return }
                        guide.complete()
                        model.startPairDemo()
                        selection.wrappedValue = .review
                    },
                    onSetup: { guide.complete(); selection.wrappedValue = .settings },
                    onFinish: { guide.complete(); selection.wrappedValue = .home }
                )
                .zIndex(1)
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
    }
    @ViewBuilder private func destination(_ section: MobileSection) -> some View {
        switch section {
        case .home: MobileHomeView(openReview: { selection.wrappedValue = .review }, openChats: { selection.wrappedValue = .chats })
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
    let openChats: () -> Void
    private var latestPending: CicadaCard? {
        cicada.cards.reversed().first { ["ready", "editing", "paused", "submitting"].contains($0.state) }
    }
    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 24) {
                HStack(spacing: 18) {
                    MobilePetView(size: 76).accessibilityHidden(true)
                    VStack(alignment: .leading, spacing: 7) {
                        Text(model.running ? "正在运行" : "已暂停")
                            .font(.title2.weight(.semibold)).accessibilityIdentifier("run-state")
                        Label(model.isDemo ? "离线演示" : "已连接服务", systemImage: model.isDemo ? "circle.dotted" : "network")
                            .font(.caption).foregroundStyle(MobileTheme.muted)
                    }
                    Spacer(minLength: 0)
                }.padding(.top, 8)

                Button { model.toggleRunning() } label: {
                    Label(model.actionTitle, systemImage: model.running ? "pause.fill" : "play.fill")
                        .font(.headline).frame(maxWidth: .infinity, minHeight: 44)
                }.buttonStyle(.borderedProminent).foregroundStyle(.black)
                    .disabled(model.isBusy).accessibilityIdentifier("run-toggle")

                HStack(spacing: 20) {
                    HStack(alignment: .firstTextBaseline, spacing: 7) {
                        Text("\(cicada.pendingCount)").font(.title3.weight(.semibold)).monospacedDigit()
                        Text("待回复").font(.subheadline).foregroundStyle(MobileTheme.muted)
                    }
                    Spacer(minLength: 0)
                    Button(action: openChats) {
                        HStack(alignment: .firstTextBaseline, spacing: 7) {
                            Text("\(model.selectedCount)").font(.title3.weight(.semibold)).monospacedDigit()
                            Text("位联系人").font(.subheadline).foregroundStyle(MobileTheme.muted)
                            Image(systemName: "chevron.right").font(.caption2).foregroundStyle(MobileTheme.muted)
                        }.frame(minHeight: 44)
                    }.buttonStyle(.plain).accessibilityIdentifier("home-open-chats")
                }.padding(.vertical, 2)

                Divider().overlay(MobileTheme.gold.opacity(0.10))

                Button(action: openReview) {
                    VStack(alignment: .leading, spacing: 12) {
                        HStack {
                            Text("待回复").font(.headline)
                            Spacer()
                            Image(systemName: "chevron.right").font(.caption).foregroundStyle(MobileTheme.muted)
                        }
                        if let card = latestPending {
                            Text(card.contactName).font(.subheadline.weight(.medium))
                            Text(card.incoming).font(.subheadline).foregroundStyle(MobileTheme.muted).lineLimit(2)
                        } else {
                            Text("还没有待处理的回复").font(.subheadline).foregroundStyle(MobileTheme.muted)
                        }
                    }.foregroundStyle(.primary).frame(maxWidth: .infinity, alignment: .leading)
                        .mobileSurface()
                }.buttonStyle(.plain).accessibilityIdentifier("home-open-review")

                if model.isDemo {
                    Button {
                        guard model.isDemo && !model.isBusy else { return }
                        model.startPairDemo(); openReview()
                    } label: {
                        Label("体验两人来信", systemImage: "sparkles")
                            .frame(maxWidth: .infinity, minHeight: 44)
                    }.buttonStyle(.bordered).disabled(model.isBusy).accessibilityIdentifier("demo-two-peers")
                    Text("演示不会发送微信消息")
                        .font(.caption).foregroundStyle(MobileTheme.muted).frame(maxWidth: .infinity)
                } else {
                    Button { Task { await model.refreshCloud(); await cicada.refresh() } } label: {
                        Label("刷新状态", systemImage: "arrow.clockwise").frame(minHeight: 44)
                    }.font(.subheadline).disabled(model.isBusy)
                }
            }.padding(22).frame(maxWidth: 640).frame(maxWidth: .infinity, alignment: .top)
        }.background(MobileTheme.background).navigationTitle("智了").navigationBarTitleDisplayMode(.inline)
    }
}
