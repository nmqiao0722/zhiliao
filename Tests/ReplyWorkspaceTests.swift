import Foundation
import XCTest
@testable import ZhiliaoMobile

final class ReplyWorkspaceTests: XCTestCase {
    func testReplyDraftPreviewUsesTheSameNormalizedSegmentsAsSubmission() throws {
        let preview = ReplyDraft(text: "  第一句\r\n\n 第二句  \n 第三句")
        XCTAssertNil(preview.issue)
        XCTAssertEqual(preview.messages, ["第一句", "第二句", "第三句"])
        XCTAssertEqual(ReplyDraft.normalized(preview.messages), preview.messages)
        for invalid in [" ", "一\n二\n三\n四", "重复\n重复 ", "一\0二",
                        String(repeating: "你", count: 2001)] {
            let draft = ReplyDraft(text: invalid)
            XCTAssertNotNil(draft.issue)
            XCTAssertNil(ReplyDraft.normalized(draft.messages))
        }
    }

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
    func testCancelledDraftRemainsReadOnlyWithoutKeepingMissingDraft() async throws {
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
        XCTAssertNil(workspace.editingID)
        let cancelled = try XCTUnwrap(model.cards.first)
        let retained = ReplyRecord(title: "保留的改稿", text: "我的改稿")
        XCTAssertEqual(workspace.record(for: cancelled), retained)
        XCTAssertTrue(cancelled.chosenMessages.isEmpty)
        XCTAssertEqual(ReplyWorkspace(defaults: defaults).record(for: cancelled), retained)
    }

    @MainActor
    func testDraftSurvivesSubmissionAndUncertainReceiptUntilConfirmed() {
        let defaults = defaults()
        let workspace = ReplyWorkspace(defaults: defaults)
        workspace.useDemo(false)
        var card = CicadaCard(id: "send", peer: "alice", contactName: "小甲", incoming: "来信甲", candidates: [],
                              selectedID: "", state: "submitting", revision: 1, deadline: nil,
                              chosenMessages: ["上一版已提交的字"], error: "")
        var other = card
        other.id = "other"; other.peer = "bob"; other.state = "editing"
        workspace.editDrafts = [card.id: "我的改稿\n第二句", other.id: "别人的草稿"]
        workspace.editingID = card.id
        workspace.reconcile(cards: [card, other])
        XCTAssertNil(workspace.editingID)
        XCTAssertNil(workspace.record(for: card))
        XCTAssertEqual(workspace.editDrafts.count, 2)
        card.state = "error"; card.revision += 1
        workspace.reconcile(cards: [card, other])
        XCTAssertEqual(workspace.record(for: card), ReplyRecord(title: "保留的改稿", text: "我的改稿\n第二句"))
        XCTAssertNil(defaults.data(forKey: ReplyWorkspace.storageKey))
        card.state = "sent"; card.revision += 1
        workspace.reconcile(cards: [card, other])
        XCTAssertEqual(workspace.record(for: card), ReplyRecord(title: "已提交内容", text: "上一版已提交的字"))
        XCTAssertEqual(workspace.editDrafts, [other.id: "别人的草稿"])
        workspace.useDemo(true)
        XCTAssertTrue(workspace.editDrafts.isEmpty)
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

    @MainActor
    func testCandidateRestoreKeepsOriginalHumanDraftAndCanUndoAfterRestart() {
        let defaults = defaults()
        let workspace = ReplyWorkspace(defaults: defaults)
        workspace.editingID = "alice-card"
        workspace.editText = "我自己改的第一句\n还有后半句"
        workspace.editDrafts["alice-card"] = workspace.editText
        XCTAssertTrue(workspace.restoreCandidate(cardID: "alice-card", messages: ["模型原候选"]))
        XCTAssertEqual(workspace.editText, "模型原候选")
        let recovered = ReplyWorkspace(defaults: defaults)
        recovered.editingID = "alice-card"
        recovered.editText = recovered.editDrafts["alice-card"] ?? ""
        XCTAssertTrue(recovered.canUndoCandidateRestore(cardID: "alice-card"))
        XCTAssertTrue(recovered.undoCandidateRestore(cardID: "alice-card"))
        XCTAssertEqual(recovered.editText, "我自己改的第一句\n还有后半句")
        XCTAssertFalse(recovered.canUndoCandidateRestore(cardID: "alice-card"))
    }

    @MainActor
    func testWrongCardCannotRestoreOrUndoAnotherPersonsComposer() {
        let workspace = ReplyWorkspace(defaults: defaults())
        workspace.editingID = "bob"
        workspace.editText = "小乙的改稿"
        XCTAssertFalse(workspace.restoreCandidate(cardID: "alice", messages: ["小甲的候选"]))
        XCTAssertFalse(workspace.undoCandidateRestore(cardID: "alice"))
        XCTAssertEqual(workspace.editText, "小乙的改稿")
        XCTAssertTrue(workspace.candidateRestoreHistory.isEmpty)
    }

    @MainActor
    func testLiveRestoreHistoryDoesNotOverwritePersistedDemoHistory() {
        let defaults = defaults()
        let workspace = ReplyWorkspace(defaults: defaults)
        workspace.editingID = "demo"
        workspace.editText = "演示改稿"
        _ = workspace.restoreCandidate(cardID: "demo", messages: ["演示候选"])
        workspace.useDemo(false)
        workspace.editingID = "live"
        workspace.editText = "临时连接改稿"
        _ = workspace.restoreCandidate(cardID: "live", messages: ["临时连接候选"])
        let stored = String(data: defaults.data(forKey: ReplyWorkspace.storageKey)!, encoding: .utf8)!
        XCTAssertFalse(stored.contains("live"))
        XCTAssertFalse(stored.contains("临时连接"))
        workspace.useDemo(true)
        workspace.editingID = "demo"
        XCTAssertTrue(workspace.undoCandidateRestore(cardID: "demo"))
        XCTAssertEqual(workspace.editText, "演示改稿")
    }

    @MainActor
    func testArchivedFeedbackEditorRetainsDraftAndOpeningBasisAcrossSnapshots() {
        let workspace = ReplyWorkspace(defaults: defaults())
        var row = CicadaFeedback(id: "archived", peer: "alice", tag: "good", rewrite: ["原改稿"], scope: "peer",
                                 approved: true, createdAt: 1, revision: 2)
        row.sourceRevision = 3
        workspace.openFeedback(id: row.id, cards: [], feedback: [row])
        workspace.rewrite = "正在改的新文字"
        row.revision = 4
        workspace.reconcile(cards: [], feedback: [row])
        workspace.openFeedback(id: row.id, cards: [], feedback: [row])
        XCTAssertEqual(workspace.feedbackID, row.id)
        XCTAssertEqual(workspace.feedbackRevision, 2, "A new snapshot cannot silently rebase an editor")
        XCTAssertEqual(workspace.rewrite, "正在改的新文字")
        workspace.rebaseFeedback(cards: [], feedback: [row])
        XCTAssertEqual(workspace.feedbackRevision, 4)
        XCTAssertEqual(workspace.rewrite, "正在改的新文字")
        workspace.reconcile(cards: [], feedback: [])
        XCTAssertNil(workspace.feedbackID)
    }

    @MainActor
    func testNewEditorRequestAndSessionSwitchInvalidateLateEditorOpening() {
        let workspace = ReplyWorkspace(defaults: defaults())
        let first = workspace.beginEditingRequest()
        let second = workspace.beginEditingRequest()
        XCTAssertFalse(workspace.ownsEditingRequest(first))
        XCTAssertTrue(workspace.ownsEditingRequest(second))
        workspace.useDemo(false)
        XCTAssertFalse(workspace.ownsEditingRequest(second))
    }

    @MainActor
    func testClosingAndReopeningSameFeedbackCreatesNewEditorSession() {
        let workspace = ReplyWorkspace(defaults: defaults())
        var row = CicadaFeedback(id: "same", peer: "alice", tag: "good", rewrite: ["第一份改稿"], scope: "peer",
                                 approved: true, createdAt: 1, revision: 1)
        row.sourceRevision = 2
        workspace.openFeedback(id: row.id, cards: [], feedback: [row])
        let first = workspace.feedbackEditingSession
        workspace.clearFeedback()
        workspace.openFeedback(id: row.id, cards: [], feedback: [row])
        workspace.rewrite = "刚打开后写的新改稿"
        XCTAssertNotEqual(workspace.feedbackEditingSession, first)
        XCTAssertEqual(workspace.rewrite, "刚打开后写的新改稿")
    }
}
