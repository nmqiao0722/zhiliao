import XCTest
@testable import ZhiliaoMobile

final class MobileLifecycleTests: XCTestCase {
    @MainActor
    func testBackgroundPauseIsImmediateEvenWhenUIBusyAndCannotAutosend() async throws {
        let suite = "mobile.lifecycle." + UUID().uuidString
        let defaults = UserDefaults(suiteName: suite)!
        defer { defaults.removePersistentDomain(forName: suite) }
        var clock: TimeInterval = 100
        let cicada = CicadaModel(defaults: defaults, now: { clock }, automatic: false)
        let store = MobileMemoryTokenStore()
        let model = AppModel(defaults: defaults, tokenStore: store, cicada: cicada)
        model.startPairDemo()
        XCTAssertTrue(model.running)
        XCTAssertEqual(cicada.cards.count, 2)
        let held = try XCTUnwrap(cicada.cards.first)
        let didHold = await cicada.beginEditing(cardID: held.id)
        XCTAssertTrue(didHold)
        let outgoingBefore = model.messages.filter(\.isOutgoing).count
        model.isBusy = true
        model.pauseDemoForBackground()
        XCTAssertFalse(model.running)
        XCTAssertFalse(cicada.running)
        clock += 60
        cicada.tick()
        XCTAssertEqual(model.messages.filter(\.isOutgoing).count, outgoingBefore)
        XCTAssertEqual(cicada.cards.first { $0.id == held.id }?.state, "editing")
        XCTAssertTrue(cicada.cards.filter { $0.id != held.id }.allSatisfy { $0.state == "paused" })
        XCTAssertEqual(store.saves, 0)
        XCTAssertEqual(store.removes, 0)
    }

    @MainActor
    func testPromptDraftSurvivesSyntheticRelaunchButLiveDraftDoesNotPersist() {
        let suite = "mobile.prompt." + UUID().uuidString
        let defaults = UserDefaults(suiteName: suite)!
        defer { defaults.removePersistentDomain(forName: suite) }
        let model = AppModel(defaults: defaults, tokenStore: MobileMemoryTokenStore())
        let draft = MobilePromptDraft(defaults: defaults)
        draft.load(from: model)
        draft.text = "我的离线提示词草稿"
        XCTAssertEqual(MobilePromptDraft(defaults: defaults).text, "我的离线提示词草稿")
        draft.changeSession(isDemo: false)
        draft.text = "LIVE SESSION PRIVATE DRAFT"
        XCTAssertEqual(MobilePromptDraft(defaults: defaults).text, "我的离线提示词草稿")
        draft.changeSession(isDemo: true)
        XCTAssertEqual(draft.text, "我的离线提示词草稿")
    }

    @MainActor
    func testReplyDraftKeepsItsVersionAcrossCloseAndRestart() async throws {
        let suite = "mobile.revision." + UUID().uuidString
        let defaults = UserDefaults(suiteName: suite)!
        defer { defaults.removePersistentDomain(forName: suite) }
        let cicada = CicadaModel(defaults: defaults, now: { 100 }, automatic: false)
        let model = AppModel(defaults: defaults, tokenStore: MobileMemoryTokenStore(), cicada: cicada)
        model.startPairDemo()
        let id = try XCTUnwrap(cicada.cards.first?.id)
        let held = await cicada.beginEditing(cardID: id)
        XCTAssertTrue(held)
        let original = try XCTUnwrap(cicada.cards.first { $0.id == id })
        let workspace = ReplyWorkspace(defaults: defaults)
        workspace.editingID = id; workspace.editDrafts[id] = "保留我的旧版草稿"
        let versions = MobileDraftRevisions(defaults: defaults)
        versions.capture(cardID: id, revision: original.revision)
        workspace.editingID = nil
        let reopened = MobileDraftRevisions(defaults: defaults)
        XCTAssertEqual(reopened.revisions[id], original.revision)
        let changed = await cicada.beginEditing(cardID: id)
        XCTAssertTrue(changed)
        let current = try XCTUnwrap(cicada.cards.first { $0.id == id })
        XCTAssertNotEqual(reopened.revisions[id], current.revision)
        XCTAssertEqual(ReplyWorkspace(defaults: defaults).editDrafts[id], "保留我的旧版草稿")
        reopened.changeSession(isDemo: false)
        reopened.capture(cardID: id, revision: 999)
        XCTAssertEqual(MobileDraftRevisions(defaults: defaults).revisions[id], original.revision)
    }

    @MainActor
    func testBackgroundDoesNotPauseConnectedServer() async throws {
        let suite = "mobile.remote." + UUID().uuidString
        let defaults = UserDefaults(suiteName: suite)!
        defer { defaults.removePersistentDomain(forName: suite) }
        let remote = MobileRemoteStub()
        let model = AppModel(defaults: defaults, tokenStore: MobileMemoryTokenStore(),
            cicada: CicadaModel(defaults: defaults, automatic: false), makeClient: { _, _ in remote })
        await model.connect(url: "https://example.invalid", token: String(repeating: "a", count: 43))
        XCTAssertTrue(model.cloudConnected)
        XCTAssertTrue(model.running)
        model.pauseDemoForBackground()
        XCTAssertTrue(model.running)
        let mutations = await remote.runningMutations
        XCTAssertEqual(mutations, 0)
    }

    @MainActor
    func testConnectionSnapshotCannotEraseSavedDemoDraftBeforeModeCallback() async throws {
        let suite = "mobile.session-order." + UUID().uuidString
        let defaults = UserDefaults(suiteName: suite)!
        defer { defaults.removePersistentDomain(forName: suite) }
        let remote = MobileRemoteStub()
        let cicada = CicadaModel(defaults: defaults, now: { 100 }, automatic: false)
        let model = AppModel(defaults: defaults, tokenStore: MobileMemoryTokenStore(), cicada: cicada,
            makeClient: { _, _ in remote })
        model.startPairDemo()
        let id = try XCTUnwrap(cicada.cards.first?.id)
        let held = await cicada.beginEditing(cardID: id)
        XCTAssertTrue(held)
        let revision = try XCTUnwrap(cicada.cards.first { $0.id == id }?.revision)
        let workspace = ReplyWorkspace(defaults: defaults)
        let versions = MobileDraftRevisions(defaults: defaults)
        workspace.editDrafts[id] = "只属于演示的接手稿"
        versions.capture(cardID: id, revision: revision)
        await model.connect(url: "https://example.invalid", token: String(repeating: "a", count: 43))
        // Simulate the cards callback arriving before the separate mode callback.
        reconcileMobileDrafts(model: model, workspace: workspace, revisions: versions)
        XCTAssertTrue(workspace.editDrafts.isEmpty)
        model.disconnect()
        reconcileMobileDrafts(model: model, workspace: workspace, revisions: versions)
        XCTAssertEqual(workspace.editDrafts[id], "只属于演示的接手稿")
        XCTAssertEqual(versions.revisions[id], revision)
    }

    #if os(iOS)
    func testPhoneHasNoLocalProcessAdapter() throws {
        XCTAssertFalse(LocalRuntimeReadiness.inspect().canConnect)
        XCTAssertThrowsError(try LocalRuntimeFactory.make())
    }
    #endif
}

private final class MobileMemoryTokenStore: CloudTokenStoring {
    var saves = 0
    var removes = 0
    func save(_ token: String) throws { saves += 1 }
    func remove() throws { removes += 1 }
}

private actor MobileRemoteStub: CloudServing {
    nonisolated let baseURL = URL(string: "https://example.invalid")!
    private(set) var runningMutations = 0
    func status() async throws -> CloudStatus {
        CloudStatus(version: "test", mode: "cloud", state: "running", bound: true, selected: 1,
            counts: [:], code: nil, modelConfigured: true)
    }
    func contacts() async throws -> CloudContacts {
        CloudContacts(items: [.init(id: "synthetic-peer", name: "示例好友", selected: true, unavailable: false)], revision: "1")
    }
    func prompt() async throws -> CloudPrompt { .init(prompt: "通用示例提示词", revision: "1") }
    func savePrompt(_ text: String, revision: String) async throws -> CloudPrompt { throw CloudFailure.unavailable }
    func saveContacts(selected: [String], revision: String) async throws -> CloudContacts { throw CloudFailure.unavailable }
    func setRunning(_ enabled: Bool) async throws -> CloudStatus { runningMutations += 1; return try await status() }
}
