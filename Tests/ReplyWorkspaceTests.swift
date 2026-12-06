import Foundation
import XCTest
@testable import ZhiliaoMobile

final class ReplyWorkspaceTests: XCTestCase {
    private func defaults() -> UserDefaults {
        let suite = "cn.zhiliao.public.preview.tests.drafts." + UUID().uuidString
        let value = UserDefaults(suiteName: suite)!
        addTeardownBlock { value.removePersistentDomain(forName: suite) }
        return value
    }

    @MainActor
    func testDifferentDemoComposersSurviveRestartWithoutOverwritingEachOther() {
        let defaults = defaults()
        let first = ReplyWorkspace(defaults: defaults)
        first.editDrafts["alice-card"] = "这猫还挺会挑地方\n包先借它一会"
        first.editDrafts["bob-card"] = "好嘛 你先忙"
        let restored = ReplyWorkspace(defaults: defaults)
        XCTAssertEqual(restored.editDrafts, first.editDrafts)
        XCTAssertNil(restored.editingID, "Reopening must not automatically submit or focus an old draft")
    }

    @MainActor
    func testLiveSessionDraftIsNotStoredAndDemoDraftReturnsAfterDisconnect() {
        let defaults = defaults()
        let workspace = ReplyWorkspace(defaults: defaults)
        workspace.editDrafts["demo-card"] = "演示改稿"
        workspace.useDemo(false)
        XCTAssertTrue(workspace.editDrafts.isEmpty)
        workspace.editDrafts["live-card"] = "真实连接的临时改稿"
        XCTAssertFalse(String(data: defaults.data(forKey: ReplyWorkspace.storageKey)!, encoding: .utf8)!.contains("live-card"))
        workspace.useDemo(true)
        XCTAssertEqual(workspace.editDrafts, ["demo-card": "演示改稿"])
        workspace.useDemo(false)
        XCTAssertTrue(workspace.editDrafts.isEmpty)
    }

    @MainActor
    func testRestartedEditingCardRetainsDraftAndRemainsHeldWhenDemoRunsAgain() async throws {
        let defaults = defaults()
        let person = Person(id: "alice", name: "模拟甲", tagline: "模拟", tintIndex: 0, isSelected: true, note: "", isPinned: false)
        let model = CicadaModel(defaults: defaults, now: { 1000 }, automatic: false)
        model.sync(running: true, contacts: [person])
        model.receiveDemo(peer: person.id, name: person.name, incoming: "这猫把我包当窝了")
        let id = try XCTUnwrap(model.cards.first?.id)
        let held = await model.beginEditing(cardID: id)
        XCTAssertTrue(held)
        let workspace = ReplyWorkspace(defaults: defaults)
        workspace.editDrafts[id] = "你这包被它征用了\n等它睡醒再谈条件"
        let reopened = CicadaModel(defaults: defaults, now: { 2000 }, automatic: false)
        let recovered = ReplyWorkspace(defaults: defaults)
        recovered.reconcile(cards: reopened.cards)
        XCTAssertEqual(recovered.editDrafts[id], workspace.editDrafts[id])
        XCTAssertFalse(reopened.running)
        reopened.sync(running: true, contacts: [person])
        reopened.tick()
        XCTAssertEqual(reopened.cards.first?.state, "editing")
        XCTAssertTrue(reopened.cards.first?.chosenMessages.isEmpty ?? false)
    }

    @MainActor
    func testTerminalOrMissingCardsDiscardOnlyTheirOwnDrafts() async throws {
        let defaults = defaults()
        let person = Person(id: "alice", name: "模拟甲", tagline: "模拟", tintIndex: 0, isSelected: true, note: "", isPinned: false)
        let model = CicadaModel(defaults: defaults, now: { 1000 }, automatic: false)
        model.sync(running: true, contacts: [person])
        model.receiveDemo(peer: person.id, name: person.name, incoming: "模拟来信")
        let id = try XCTUnwrap(model.cards.first?.id)
        _ = await model.beginEditing(cardID: id)
        let workspace = ReplyWorkspace(defaults: defaults)
        workspace.editingID = id; workspace.editText = "我的改稿"
        workspace.editDrafts = [id: "我的改稿", "missing": "过期草稿"]
        workspace.reconcile(cards: model.cards)
        XCTAssertEqual(workspace.editDrafts, [id: "我的改稿"])
        await model.cancel(cardID: id)
        workspace.reconcile(cards: model.cards)
        XCTAssertTrue(workspace.editDrafts.isEmpty)
        XCTAssertNil(workspace.editingID)
        XCTAssertTrue(ReplyWorkspace(defaults: defaults).editDrafts.isEmpty)
    }

    @MainActor
    func testPersistenceIsBoundedAndResetDoesNotEraseOtherPreferences() {
        let defaults = defaults()
        defaults.set("保留的设置", forKey: "unrelated")
        let workspace = ReplyWorkspace(defaults: defaults)
        for index in 0..<110 { workspace.editDrafts["card-\(index)"] = "模拟改稿" }
        workspace.editDrafts["oversized"] = String(repeating: "文", count: 20_000)
        let recovered = ReplyWorkspace(defaults: defaults)
        XCTAssertEqual(recovered.editDrafts.count, 100)
        XCTAssertEqual(recovered.editDrafts["card-109"], "模拟改稿")
        XCTAssertNil(recovered.editDrafts["oversized"])
        workspace.clearSession()
        XCTAssertNil(defaults.data(forKey: ReplyWorkspace.storageKey))
        XCTAssertEqual(defaults.string(forKey: "unrelated"), "保留的设置")
    }
}
