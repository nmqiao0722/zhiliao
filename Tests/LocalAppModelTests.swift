import Foundation
import XCTest
@testable import ZhiliaoMobile

private final class NativeTestTokenStore: CloudTokenStoring {
    var saved = 0
    var removed = 0
    func save(_ token: String) throws { saved += 1 }
    func remove() throws { removed += 1 }
}

private actor NativeTestService: CloudServing {
    nonisolated let baseURL = URL(fileURLWithPath: "/local-wechat-test")
    private var state = "stopped"
    private var mode = "local_wechat"
    private var calls: [String] = []
    private var revision = "prompt-1"
    private var text = "用户已有的真实提示词"
    func setMode(_ value: String) { mode = value }
    func events() -> [String] { calls }
    func status() async throws -> CloudStatus {
        calls.append("status")
        return currentStatus()
    }
    private func currentStatus() -> CloudStatus {
        CloudStatus(version: "15", mode: mode, state: state, bound: true,
                    selected: 1, counts: ["done": 0], code: nil, modelConfigured: true)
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
        let model = AppModel(defaults: defaults(), tokenStore: token, makeLocalClient: { client })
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
        let model = AppModel(defaults: defaults(), tokenStore: NativeTestTokenStore(), makeLocalClient: { client })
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
    func testWrongModeFailsClosedAndNeverDisplaysDemoPeopleAsRealFriends() async throws {
        let client = NativeTestService()
        await client.setMode("cloud_protocol")
        let token = NativeTestTokenStore()
        let model = AppModel(defaults: defaults(), tokenStore: token, makeLocalClient: { client })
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
}
