import SwiftUI

private let opensReviewFixture: Bool = {
    #if DEBUG
    let arguments = ProcessInfo.processInfo.arguments
    return arguments.contains("--ui-testing") && arguments.contains("--ui-review-fixture")
    #else
    return false
    #endif
}()

@main
struct ZhiliaoMobileApp: App {
    @Environment(\.scenePhase) private var scenePhase
    @StateObject private var model: AppModel
    @StateObject private var workspace: ReplyWorkspace
    @StateObject private var promptDraft: MobilePromptDraft
    @StateObject private var draftRevisions: MobileDraftRevisions
    @StateObject private var guide: FirstRunGuide

    init() {
        let defaults = opensReviewFixture
            ? UserDefaults(suiteName: "cn.zhiliao.public.preview.mobile-review-fixture")!
            : .standard
        if ProcessInfo.processInfo.arguments.contains("--reset-demo") {
            try? FileManager.default.removeItem(at: mobileUITestTraceURL)
            for key in defaults.dictionaryRepresentation().keys where key.hasPrefix(AppModel.storagePrefix) {
                defaults.removeObject(forKey: key)
            }
        }
        // UI tests exercise navigation and editing with a stationary synthetic
        // clock. The real three-second boundary is covered by shared Core tests;
        // Simulator/XCTest idle waits must not consume a human's review window.
        let testCicada = ProcessInfo.processInfo.arguments.contains("--ui-testing")
            ? CicadaModel(defaults: defaults, now: { 100 }, automatic: false) : nil
        _model = StateObject(wrappedValue: AppModel(defaults: defaults,
            tokenStore: KeychainTokenStore(service: "com.zhiliao.mobile.preview.v010.control"), cicada: testCicada))
        _workspace = StateObject(wrappedValue: ReplyWorkspace(defaults: defaults))
        _promptDraft = StateObject(wrappedValue: MobilePromptDraft(defaults: defaults))
        _draftRevisions = StateObject(wrappedValue: MobileDraftRevisions(defaults: defaults))
        _guide = StateObject(wrappedValue: FirstRunGuide(defaults: defaults))
    }

    var body: some Scene {
        WindowGroup {
            MobileRootView(opensReviewFixture: opensReviewFixture)
                .environmentObject(model)
                .environmentObject(model.cicada)
                .environmentObject(workspace)
                .environmentObject(promptDraft)
                .environmentObject(draftRevisions)
                .environmentObject(guide)
                .preferredColorScheme(.dark)
                .tint(MobileTheme.gold)
                .onChange(of: scenePhase) { _, phase in
                    recordMobileUITestEvent("scene=\(phase) running=\(model.running)")
                    if phase != .active { model.pauseDemoForBackground() }
                    else if model.cloudConnected {
                        Task { await model.refreshCloud(); await model.cicada.refresh() }
                    }
                }
                .onChange(of: model.isDemo) { _, demo in
                    reconcileMobileDrafts(model: model, workspace: workspace, revisions: draftRevisions)
                    promptDraft.changeSession(isDemo: demo)
                }

        }
    }
}

// Diagnostic events contain state names only, never contacts, text or credentials.
// They are written only by the explicit UI-test fixture and are not published.
private let mobileUITestTraceURL = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("zhiliao-ui-events.txt")
func recordMobileUITestEvent(_ event: String) {
    #if DEBUG
    guard ProcessInfo.processInfo.arguments.contains("--ui-testing") else { return }
    let data = Data((event + "\n").utf8)
    if let handle = try? FileHandle(forWritingTo: mobileUITestTraceURL) {
        defer { try? handle.close() }
        try? handle.seekToEnd(); try? handle.write(contentsOf: data)
    } else { try? data.write(to: mobileUITestTraceURL) }
    #endif
}

/// Only synthetic prompt drafts are persisted. Connected drafts stay in memory.
@MainActor
final class MobilePromptDraft: ObservableObject {
    @Published var text: String { didSet { if isDemo { defaults.set(text, forKey: key) } } }
    @Published var context: PromptEditContext?
    private let defaults: UserDefaults
    private let key = AppModel.storagePrefix + "mobile-prompt-draft"
    private var isDemo = true
    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        text = defaults.string(forKey: key) ?? ""
    }
    func load(from model: AppModel) {
        guard context == nil else { return }
        if text.isEmpty { text = model.prompt }
        context = model.promptEditContext
    }
    func acceptCurrent(_ model: AppModel) { text = model.prompt; context = model.promptEditContext }
    func changeSession(isDemo: Bool) {
        self.isDemo = isDemo
        context = nil
        text = isDemo ? defaults.string(forKey: key) ?? "" : ""
    }
}

/// A draft's version belongs to its card. Only synthetic version metadata is saved;
/// candidate text and draft text remain in the canonical Core models.
@MainActor
final class MobileDraftRevisions: ObservableObject {
    @Published private(set) var revisions: [String: Int]
    private let defaults: UserDefaults
    private let key = AppModel.storagePrefix + "mobile-reply-revisions"
    private var isDemo = true
    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        revisions = defaults.dictionary(forKey: key) as? [String: Int] ?? [:]
    }
    func capture(cardID: String, revision: Int) {
        revisions[cardID] = revision
        persist()
    }
    func reconcile(cards: [CicadaCard]) {
        let held = Set(cards.filter { $0.state == "editing" }.map(\.id))
        let retained = revisions.filter { held.contains($0.key) }
        if retained != revisions { revisions = retained; persist() }
    }
    func remove(cardID: String) { revisions.removeValue(forKey: cardID); persist() }
    func changeSession(isDemo: Bool) {
        guard self.isDemo != isDemo else { return }
        self.isDemo = isDemo
        revisions = isDemo ? defaults.dictionary(forKey: key) as? [String: Int] ?? [:] : [:]
    }
    private func persist() { if isDemo { defaults.set(revisions, forKey: key) } }
}

/// Mode switching must happen before card reconciliation. A cloud snapshot can
/// clear cards before SwiftUI delivers the app's separate mode-change callback.
@MainActor
func reconcileMobileDrafts(model: AppModel, workspace: ReplyWorkspace, revisions: MobileDraftRevisions) {
    workspace.useDemo(model.isDemo)
    revisions.changeSession(isDemo: model.isDemo)
    workspace.reconcile(cards: model.cicada.cards, feedback: model.cicada.feedback)
    revisions.reconcile(cards: model.cicada.cards)
}
