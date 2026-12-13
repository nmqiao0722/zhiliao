import Foundation
import XCTest
@testable import ZhiliaoMobile

private final class NativeTestTokenStore: CloudTokenStoring {
    var saved = 0
    var removed = 0
    func save(_ token: String) throws { saved += 1 }
    func remove() throws { removed += 1 }
}

private actor NativeTestService: LocalRuntimeServing {
    nonisolated let baseURL = URL(fileURLWithPath: "/local-wechat-test")
    private var state = "stopped"
    private var mode = "local_wechat"
    private var code: String?
    private var receipt: FilehelperReceipt?
    private var calls: [String] = []
    private var revision = "prompt-1"
    private var text = "用户已有的真实提示词"
    private var holdStatus = false
    private var statusWaiter: CheckedContinuation<Void, Never>?
    func pauseNextStatus() { holdStatus = true }
    func resumeStatus() { statusWaiter?.resume(); statusWaiter = nil }
    func statusIsWaiting() -> Bool { statusWaiter != nil }
    func setMode(_ value: String) { mode = value }
    func events() -> [String] { calls }
    func status() async throws -> CloudStatus {
        calls.append("status")
        if holdStatus {
            holdStatus = false
            await withCheckedContinuation { statusWaiter = $0 }
        }
        return currentStatus()
    }
    private func currentStatus() -> CloudStatus {
        CloudStatus(version: "15", mode: mode, state: state, bound: true,
                    selected: 1, counts: ["done": 0], code: code, modelConfigured: true,
                    filehelperReceipt: receipt)
    }
    func contacts() async throws -> CloudContacts {
        calls.append("contacts")
        return CloudContacts(items: [CloudContact(id: "native-1", name: "测试好友", selected: true, unavailable: false),
                                     CloudContact(id: "native-2", name: "另一好友", selected: false, unavailable: false)], revision: "contacts-1")
    }
    func saveContacts(selected: [String], revision: String) async throws -> CloudContacts { try await contacts() }
    func prompt() async throws -> CloudPrompt { calls.append("prompt"); return CloudPrompt(prompt: text, revision: revision) }
    func savePrompt(_ value: String, revision requested: String) async throws -> CloudPrompt {
        calls.append("prompt.save")
        guard requested == revision else { throw CloudFailure.server("prompt_revision_conflict") }
        revision = "prompt-2"; text = value
        return CloudPrompt(prompt: text, revision: revision)
    }
    func setRunning(_ enabled: Bool) async throws -> CloudStatus {
        calls.append(enabled ? "start" : "stop")
        state = enabled ? "starting" : "stopped"
        return currentStatus()
    }
    func cicadaSnapshot() async throws -> CicadaSnapshot {
        CicadaSnapshot(items: [], feedback: [], serverTime: Date().timeIntervalSince1970, windowSeconds: 3, running: state == "running")
    }
    nonisolated func close() {}
    func selftest() async throws -> LocalOperationResult {
        calls.append("selftest")
        state = "starting"; code = "starting"; receipt = nil
        return try JSONDecoder().decode(LocalOperationResult.self, from: Data("{}".utf8))
    }
    func clear() async throws -> LocalOperationResult {
        try JSONDecoder().decode(LocalOperationResult.self, from: Data("{}".utf8))
    }
    func finishSelfTest(receipt: FilehelperReceipt?) {
        state = "stopped"
        code = "startup_verified" // Older adapters could report this without receipt evidence.
        self.receipt = receipt
    }
}

private func readyLocalRuntime() -> LocalRuntimeReadiness {
    LocalRuntimeReadiness(checks: [LocalReadinessCheck(id: "runtime", title: "模拟组件", detail: "隔离测试", isReady: true)])
}

final class LocalAppModelTests: XCTestCase {
    private func defaults() -> UserDefaults {
        let suite = "cn.zhiliao.public.preview.tests.native." + UUID().uuidString
        let value = UserDefaults(suiteName: suite)!
        addTeardownBlock { value.removePersistentDomain(forName: suite) }
        return value
    }

    @MainActor
    func testLocalConnectReplacesSamplesWithoutSavingControlTokenOrStartingReplies() async throws {
        let client = NativeTestService()
        let token = NativeTestTokenStore()
        let model = AppModel(defaults: defaults(), tokenStore: token, makeLocalClient: { client }, inspectLocal: { readyLocalRuntime() })
        await model.connectLocal()
        XCTAssertTrue(model.localConnected)
        XCTAssertFalse(model.isDemo)
        XCTAssertFalse(model.running)
        XCTAssertFalse(model.starting)
        XCTAssertEqual(model.contacts.map(\.id), ["native-1", "native-2"])
        XCTAssertEqual(model.selectedCount, 1)
        XCTAssertEqual(model.prompt, "用户已有的真实提示词")
        XCTAssertTrue(model.messages.isEmpty)
        XCTAssertEqual(token.saved, 0)
        XCTAssertEqual(token.removed, 0)
        let events = await client.events()
        XCTAssertEqual(events, ["status", "prompt", "contacts"])
        await model.shutdownLocal()
    }

    @MainActor
    func testLocalStartingCanBeStoppedAndDoesNotFallBackToDemoFromEmptySnapshot() async throws {
        let client = NativeTestService()
        let model = AppModel(defaults: defaults(), tokenStore: NativeTestTokenStore(), makeLocalClient: { client }, inspectLocal: { readyLocalRuntime() })
        await model.connectLocal()
        model.toggleRunning()
        for _ in 0..<100 where model.isBusy { try await Task.sleep(nanoseconds: 5_000_000) }
        XCTAssertTrue(model.starting)
        XCTAssertTrue(model.running)
        await model.cicada.refresh()
        XCTAssertTrue(model.running, "A startup snapshot with no candidates must not re-enable Start")
        model.toggleRunning()
        for _ in 0..<100 where model.isBusy { try await Task.sleep(nanoseconds: 5_000_000) }
        XCTAssertFalse(model.running)
        XCTAssertFalse(model.starting)
        let events = await client.events()
        XCTAssertEqual(events.filter { $0 == "start" }.count, 1)
        XCTAssertEqual(events.filter { $0 == "stop" }.count, 1)
        await model.shutdownLocal()
    }

    @MainActor
    func testLocalReceiptCheckRequiresSameAccountReceiptAndDoesNotStartReplies() async {
        let client = NativeTestService()
        let model = AppModel(defaults: defaults(), tokenStore: NativeTestTokenStore(),
                             makeLocalClient: { client }, inspectLocal: { readyLocalRuntime() })
        await model.connectLocal()
        await model.testLocalConnection()
        XCTAssertEqual(model.localReceiptCheck, .checking)
        XCTAssertEqual(model.actionTitle, "停止收发检测")
        await model.testLocalConnection()
        await client.finishSelfTest(receipt: FilehelperReceipt(verified: false, at: 50))
        await model.refreshCloud()
        XCTAssertNil(model.filehelperVerifiedAt)
        if case .unconfirmed(let message) = model.localReceiptCheck {
            XCTAssertTrue(message.contains("尚未核对到"))
        } else { XCTFail("Process exit can never prove delivery") }
        XCTAssertFalse(model.running)
        await model.testLocalConnection()
        await client.finishSelfTest(receipt: FilehelperReceipt(verified: true, at: 100))
        await model.refreshCloud()
        XCTAssertEqual(model.localReceiptCheck, .verified(Date(timeIntervalSince1970: 100)))
        XCTAssertFalse(model.starting)
        XCTAssertFalse(model.running)
        let events = await client.events()
        XCTAssertEqual(events.filter { $0 == "selftest" }.count, 2)
        XCTAssertFalse(events.contains("start"))
        model.disconnect()
        XCTAssertEqual(model.localReceiptCheck, .idle)
    }

    @MainActor
    func testWrongModeFailsClosedAndNeverDisplaysDemoPeopleAsRealFriends() async throws {
        let client = NativeTestService()
        await client.setMode("cloud_protocol")
        let token = NativeTestTokenStore()
        let model = AppModel(defaults: defaults(), tokenStore: token, makeLocalClient: { client }, inspectLocal: { readyLocalRuntime() })
        await model.connectLocal()
        XCTAssertFalse(model.localConnected)
        XCTAssertTrue(model.localConnectionAttempted)
        XCTAssertFalse(model.demoVisible)
        XCTAssertFalse(model.running)
        XCTAssertTrue(model.contacts.isEmpty)
        XCTAssertTrue(model.messages.isEmpty)
        XCTAssertEqual(token.saved, 0)
        let events = await client.events()
        XCTAssertFalse(events.contains("start"))
        let result = await model.savePrompt("等待连接后保存", context: model.promptEditContext)
        XCTAssertFalse(result)
    }

    @MainActor
    func testMissingRuntimeLeavesDemoContactsPromptAndDraftUntouchedWithoutCreatingClient() async {
        let defaults = defaults()
        let token = NativeTestTokenStore()
        let model = AppModel(defaults: defaults, tokenStore: token,
                             makeLocalClient: { XCTFail("Missing components must not start a runtime"); throw CloudFailure.unavailable },
                             inspectLocal: { LocalRuntimeReadiness(checks: []) })
        let id = model.contacts[0].id
        let people = model.contacts
        model.updateDraft("还没写完的模拟改稿", for: id)
        model.savePrompt("保留我自己写的演示提示词")
        await model.connectLocal()
        XCTAssertTrue(model.demoVisible)
        XCTAssertFalse(model.localConnectionAttempted)
        XCTAssertEqual(model.contacts, people)
        XCTAssertEqual(model.draft(for: id), "还没写完的模拟改稿")
        XCTAssertEqual(model.prompt, "保留我自己写的演示提示词")
        XCTAssertEqual(model.localCode, "local_runtime_unavailable")
        XCTAssertEqual(token.saved, 0); XCTAssertEqual(token.removed, 0)
    }

    @MainActor
    func testFailedConnectionCanReturnToSavedDemoWithoutTouchingCloudCredentials() async {
        let service = NativeTestService()
        await service.setMode("wrong-mode")
        let token = NativeTestTokenStore()
        let model = AppModel(defaults: defaults(), tokenStore: token, makeLocalClient: { service }, inspectLocal: { readyLocalRuntime() })
        let id = model.contacts[0].id
        model.updateDraft("我之前写到一半", for: id)
        model.savePrompt("我原来的演示提示词")
        await model.connectLocal()
        XCTAssertFalse(model.demoVisible)
        model.returnToDemo()
        XCTAssertTrue(model.demoVisible)
        XCTAssertFalse(model.running)
        XCTAssertEqual(model.draft(for: id), "我之前写到一半")
        XCTAssertEqual(model.prompt, "我原来的演示提示词")
        XCTAssertEqual(token.removed, 0)
        model.startPairDemo()
        XCTAssertTrue(model.running)
        XCTAssertEqual(model.cicada.pendingCount, 2)
        model.toggleRunning()
    }

    @MainActor
    func testReturningDuringLocalConnectionRejectsLateReplyAndDoesNotReadOtherEndpoints() async throws {
        let service = NativeTestService()
        await service.pauseNextStatus()
        let model = AppModel(defaults: defaults(), tokenStore: NativeTestTokenStore(), makeLocalClient: { service }, inspectLocal: { readyLocalRuntime() })
        let task = Task { await model.connectLocal() }
        for _ in 0..<100 {
            if await service.statusIsWaiting() { break }
            try await Task.sleep(nanoseconds: 1_000_000)
        }
        let waiting = await service.statusIsWaiting()
        XCTAssertTrue(waiting)
        model.returnToDemo()
        await service.resumeStatus()
        await task.value
        XCTAssertTrue(model.demoVisible)
        XCTAssertFalse(model.isBusy)
        XCTAssertFalse(model.localConnected)
        XCTAssertFalse(model.running)
        let calls = await service.events()
        XCTAssertEqual(calls, ["status"])
    }

    @MainActor
    func testResetAfterFailedAttemptRestoresVisibleDemo() async {
        let service = NativeTestService()
        await service.setMode("wrong-mode")
        let model = AppModel(defaults: defaults(), tokenStore: NativeTestTokenStore(), makeLocalClient: { service }, inspectLocal: { readyLocalRuntime() })
        await model.connectLocal()
        model.resetDemo()
        XCTAssertTrue(model.demoVisible)
        XCTAssertFalse(model.localConnectionAttempted)
        XCTAssertFalse(model.contacts.isEmpty)
        XCTAssertEqual(model.actionTitle, "开始演示")
    }

    @MainActor
    func testSuccessfulLocalConnectionDoesNotCancelStoredHeldDemoCard() async throws {
        let defaults = defaults()
        let service = NativeTestService()
        let cicada = CicadaModel(defaults: defaults, now: { 100 }, automatic: false)
        let model = AppModel(defaults: defaults, tokenStore: NativeTestTokenStore(), cicada: cicada,
                             makeLocalClient: { service }, inspectLocal: { readyLocalRuntime() })
        model.startPairDemo()
        let id = try XCTUnwrap(cicada.cards.first?.id)
        let held = await cicada.beginEditing(cardID: id)
        XCTAssertTrue(held)
        await model.connectLocal()
        XCTAssertTrue(model.localConnected)
        model.disconnect()
        XCTAssertTrue(model.demoVisible)
        XCTAssertEqual(cicada.cards.first(where: { $0.id == id })?.state, "editing")
        XCTAssertFalse(model.running)
    }
}
