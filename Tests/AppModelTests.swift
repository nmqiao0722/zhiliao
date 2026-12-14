import Foundation
import XCTest
@testable import ZhiliaoMobile

final class AppModelTests: XCTestCase {
    private func storedContents(_ defaults: UserDefaults) -> String {
        defaults.dictionaryRepresentation().map { key, value in
            key + ":" + ((value as? Data).flatMap { String(data: $0, encoding: .utf8) } ?? String(describing: value))
        }.joined(separator: "\n")
    }

    private func isolatedDefaults() -> UserDefaults {
        let name = "cn.zhiliao.public.preview.tests." + UUID().uuidString
        let defaults = UserDefaults(suiteName: name)!
        defaults.removePersistentDomain(forName: name)
        addTeardownBlock { defaults.removePersistentDomain(forName: name) }
        return defaults
    }

    @MainActor
    func testNavigationDraftSelectionAndPromptSurviveRestartButRunningDoesNot() async throws {
        let defaults = isolatedDefaults()
        let store = MemoryTokenStore()
        let model = AppModel(defaults: defaults, tokenStore: store)
        let first = try XCTUnwrap(model.contacts.first)
        let second = try XCTUnwrap(model.contacts.dropFirst().first)
        model.selectedSection = .studio
        model.updateDraft("给小夏的草稿", for: first.id)
        model.updateDraft("另一份草稿", for: second.id)
        model.updateDraft("无效联系人", for: "not-a-contact")
        model.updateNote(first.id, "仅为我输入的备注")
        model.setSelected(first.id, false)
        model.savePrompt("按我的风格回复，不编造个人事实。")
        model.toggleRunning()
        XCTAssertTrue(model.running)

        let restored = AppModel(defaults: defaults, tokenStore: store)
        XCTAssertEqual(restored.selectedSection, .studio)
        XCTAssertEqual(restored.draft(for: first.id), "给小夏的草稿")
        XCTAssertEqual(restored.draft(for: second.id), "另一份草稿")
        XCTAssertEqual(restored.draft(for: "not-a-contact"), "")
        XCTAssertEqual(restored.contact(first.id)?.note, "仅为我输入的备注")
        XCTAssertEqual(restored.contact(first.id)?.isSelected, false)
        XCTAssertEqual(restored.prompt, "按我的风格回复，不编造个人事实。")
        XCTAssertFalse(restored.running)
        XCTAssertTrue(restored.isDemo)
        XCTAssertEqual(store.saveCount, 0)
    }

    @MainActor
    func testContactPracticeUsesOnlyThatContactsApprovedExpressionAndKeepsItsPendingCard() async throws {
        let defaults = isolatedDefaults()
        let cicada = CicadaModel(defaults: defaults, now: { 100 }, automatic: false)
        let model = AppModel(defaults: defaults, tokenStore: MemoryTokenStore(), cicada: cicada)
        let selected = model.contacts.filter(\.isSelected)
        let first = try XCTUnwrap(selected.first)
        let second = try XCTUnwrap(selected.dropFirst().first)
        let unselected = try XCTUnwrap(model.contacts.first { !$0.isSelected })
        XCTAssertFalse(model.startContactPractice(unselected.id))
        XCTAssertFalse(model.running)
        model.updateDraft("原来的草稿", for: first.id)
        XCTAssertTrue(model.startContactPractice(first.id))
        let source = try XCTUnwrap(cicada.cards.last)
        XCTAssertEqual(source.peer, first.id)
        XCTAssertEqual(source.state, "editing")
        XCTAssertNil(source.deadline)
        XCTAssertTrue(model.startContactPractice(first.id))
        XCTAssertEqual(cicada.cards, [source])
        XCTAssertEqual(model.draft(for: first.id), "原来的草稿")
        await cicada.cancel(cardID: source.id)
        let saved = await cicada.recordFeedback(cardID: source.id, tag: "not_me", rewrite: ["它认准你的包了"],
                                                scope: "peer", approved: true)
        XCTAssertTrue(saved)

        XCTAssertTrue(model.startContactPractice(second.id))
        let other = try XCTUnwrap(cicada.cards.last)
        XCTAssertEqual(other.peer, second.id)
        XCTAssertNotEqual(other.candidates.first?.messages, ["它认准你的包了"])
        await cicada.cancel(cardID: other.id)
        let generalSaved = await cicada.recordFeedback(cardID: other.id, tag: "not_me", rewrite: ["这猫真会挑地方"],
                                                       scope: "general", approved: true)
        XCTAssertTrue(generalSaved)
        XCTAssertTrue(model.startContactPractice(first.id))
        XCTAssertEqual(cicada.cards.last?.candidates.first?.messages, ["它认准你的包了"])
        XCTAssertTrue(model.startContactPractice(second.id))
        XCTAssertEqual(cicada.cards.last?.candidates.first?.messages, ["这猫真会挑地方"])
    }

    @MainActor
    func testCustomPracticeSendsExplicitlyWhileOtherDemoRepliesStayPaused() async throws {
        let defaults = isolatedDefaults()
        let cicada = CicadaModel(defaults: defaults, now: { 100 }, automatic: false)
        let model = AppModel(defaults: defaults, tokenStore: MemoryTokenStore(), cicada: cicada)
        let peers = model.contacts.filter(\.isSelected)
        let first = try XCTUnwrap(peers.first)
        let second = try XCTUnwrap(peers.dropFirst().first)
        model.toggleRunning()
        model.sendDemo("等待另一条", to: second.id)
        model.toggleRunning()
        let other = try XCTUnwrap(cicada.cards.last)
        XCTAssertEqual(other.state, "paused")

        let messageCount = model.messages.count
        XCTAssertFalse(model.startContactPractice(first.id, incoming: " \n "))
        XCTAssertFalse(model.startContactPractice(first.id, incoming: String(repeating: "长", count: 2001)))
        XCTAssertEqual(model.messages.count, messageCount)
        XCTAssertTrue(model.startContactPractice(first.id, incoming: "  明天去看展吗？ \n"))
        let practice = try XCTUnwrap(cicada.cards.last)
        XCTAssertFalse(model.running)
        XCTAssertEqual(practice.incoming, "明天去看展吗？")
        XCTAssertEqual(practice.peer, first.id)
        XCTAssertEqual(practice.state, "editing")
        XCTAssertNil(practice.deadline)
        XCTAssertFalse(model.startContactPractice(first.id, incoming: "还想试一条"))
        XCTAssertEqual(cicada.cards.first, other)
        XCTAssertTrue(cicada.canSendManually(practice))
        XCTAssertFalse(cicada.canSendManually(other))
        let sent = await cicada.submitEdit(cardID: practice.id, messages: ["几点有空", "我看看安排"])
        XCTAssertTrue(sent)
        XCTAssertEqual(model.thread(first.id).suffix(2).map(\.text), ["几点有空", "我看看安排"])
        XCTAssertFalse(model.running)
        XCTAssertEqual(cicada.cards.first, other)
    }

    @MainActor
    func testReplayCreatesSeparateHeldCardAndRetainsPreviousReplyAfterRestart() async throws {
        let defaults = isolatedDefaults()
        let cicada = CicadaModel(defaults: defaults, now: { 100 }, automatic: false)
        let model = AppModel(defaults: defaults, tokenStore: MemoryTokenStore(), cicada: cicada)
        let person = try XCTUnwrap(model.contacts.first(where: \.isSelected))
        let incoming = "上次那本书你读完了吗"
        XCTAssertTrue(model.startContactPractice(person.id, incoming: incoming))
        let original = try XCTUnwrap(cicada.cards.last)
        XCTAssertFalse(model.canReplayDemoReply(original))
        let firstReply = ["还剩一章", "今晚应该能看完"]
        let sent = await cicada.submitEdit(cardID: original.id, messages: firstReply)
        XCTAssertTrue(sent)
        let history = try XCTUnwrap(cicada.cards.last)
        XCTAssertNil(model.replayDemoReply(history.id, expectedRevision: original.revision))
        XCTAssertTrue(model.canReplayDemoReply(history))

        let replay = try XCTUnwrap(model.replayDemoReply(history.id, expectedRevision: history.revision))
        XCTAssertNotEqual(replay.id, history.id)
        XCTAssertEqual(replay.peer, history.peer)
        XCTAssertEqual(replay.incoming, incoming)
        XCTAssertEqual(replay.previousPracticeReply, firstReply)
        XCTAssertEqual(replay.state, "editing")
        XCTAssertNil(replay.deadline)
        XCTAssertFalse(model.running)
        XCTAssertNil(model.replayDemoReply(history.id, expectedRevision: history.revision))
        XCTAssertEqual(cicada.cards.first, history)
        XCTAssertEqual(cicada.cards.count, 2)

        let restored = CicadaModel(defaults: defaults, now: { 200 }, automatic: false)
        XCTAssertEqual(restored.cards.last, replay)
        XCTAssertEqual(restored.cards.first, history)
        XCTAssertFalse(restored.running)

        let workspace = ReplyWorkspace(defaults: defaults)
        workspace.editingID = replay.id
        workspace.editText = "我差点忘了这本"
        let comparison = try XCTUnwrap(replay.previousPracticeReply)
        XCTAssertTrue(workspace.restoreCandidate(cardID: replay.id, messages: comparison))
        XCTAssertEqual(workspace.editText, firstReply.joined(separator: "\n"))
        XCTAssertTrue(workspace.undoCandidateRestore(cardID: replay.id))
        XCTAssertEqual(workspace.editText, "我差点忘了这本")
        let submitted = await cicada.submitEdit(cardID: replay.id, messages: ReplyDraft(text: workspace.editText).messages)
        XCTAssertTrue(submitted)
        XCTAssertEqual(cicada.cards.first, history)
        XCTAssertEqual(cicada.cards.last?.chosenMessages, ["我差点忘了这本"])
        XCTAssertFalse(model.running)
    }

    @MainActor
    func testPracticeListRotatesAndSkipsBusyOrUnselectedContacts() async throws {
        let defaults = isolatedDefaults()
        var now: TimeInterval = 100
        let cicada = CicadaModel(defaults: defaults, now: { now }, automatic: false)
        let model = AppModel(defaults: defaults, tokenStore: MemoryTokenStore(), cicada: cicada)
        let people = model.contacts.filter(\.isSelected)
        let first = try XCTUnwrap(people.first)
        let second = try XCTUnwrap(people.dropFirst().first)
        XCTAssertTrue(model.startContactPractice(first.id, incoming: "周末去看展吗"))
        let firstID = try XCTUnwrap(cicada.cards.last?.id)
        let firstDone = await cicada.submitEdit(cardID: firstID, messages: ["周日下午可以"])
        XCTAssertTrue(firstDone)
        XCTAssertTrue(model.setPracticeSaved(firstID, saved: true))
        now = 101
        XCTAssertTrue(model.startContactPractice(second.id, incoming: "这书适合路上读吗"))
        let secondID = try XCTUnwrap(cicada.cards.last?.id)
        let secondDone = await cicada.submitEdit(cardID: secondID, messages: ["适合，章节都挺短"])
        XCTAssertTrue(secondDone)
        XCTAssertTrue(model.setPracticeSaved(secondID, saved: true))
        let saved = ReplyQueue.rows(cards: cicada.cards, scope: .practice)
        XCTAssertEqual(saved.map(\.id), [secondID, firstID])
        XCTAssertEqual(ReplyQueue.rows(cards: cicada.cards, scope: .practice, search: "下午").map(\.id), [firstID])
        XCTAssertFalse(ReplyQueueScope.available(inDemo: false).contains(.practice))
        let source = try XCTUnwrap(model.nextSavedPractice(from: saved))
        XCTAssertEqual(source.id, firstID)
        now = 102
        let replay = try XCTUnwrap(model.replayDemoReply(source.id, expectedRevision: source.revision))
        XCTAssertEqual(model.nextSavedPractice(from: ReplyQueue.rows(cards: cicada.cards, scope: .practice))?.id, secondID)
        await cicada.cancel(cardID: replay.id)
        XCTAssertEqual(model.nextSavedPractice(from: ReplyQueue.rows(cards: cicada.cards, scope: .practice))?.id, secondID)
        model.setSelected(second.id, false)
        XCTAssertEqual(model.nextSavedPractice(from: ReplyQueue.rows(cards: cicada.cards, scope: .practice))?.id, firstID)
        XCTAssertTrue(model.setPracticeSaved(secondID, saved: false))
        XCTAssertTrue(ReplyQueue.rows(cards: cicada.cards, scope: .history).contains { $0.id == secondID })
        XCTAssertFalse(model.running)
    }

    @MainActor
    func testResetTouchesOnlyThisAppsDemoAndCreatesFreshSampleIDs() async throws {
        let defaults = isolatedDefaults()
        defaults.set("保留其他应用设置", forKey: "unrelated.setting")
        let model = AppModel(defaults: defaults, tokenStore: MemoryTokenStore())
        let first = try XCTUnwrap(model.contacts.first)
        let oldIDs = Set(model.messages.map(\.id))
        model.updateDraft("草稿", for: first.id)
        model.setSelected(first.id, false)
        model.savePrompt("临时提示词")
        model.sendDemo("仅本地消息", to: first.id)
        model.resetDemo()

        XCTAssertEqual(defaults.string(forKey: "unrelated.setting"), "保留其他应用设置")
        XCTAssertTrue(model.drafts.isEmpty)
        XCTAssertEqual(model.selectedCount, 2)
        XCTAssertFalse(model.running)
        XCTAssertEqual(model.contacts.count, 3)
        XCTAssertTrue(model.contacts.allSatisfy { $0.tagline.contains("模拟联系人") })
        XCTAssertTrue(model.messages.allSatisfy(\.isSample))
        XCTAssertTrue(oldIDs.isDisjoint(with: Set(model.messages.map(\.id))))
        XCTAssertFalse(model.messages.contains { $0.text == "仅本地消息" })
        XCTAssertNotEqual(model.prompt, "临时提示词")
    }

    @MainActor
    func testSimulatedIncomingMessagesPreserveComposerDraftsButManualSendClearsItsDraft() async throws {
        let defaults = isolatedDefaults()
        let model = AppModel(defaults: defaults, tokenStore: MemoryTokenStore())
        let people = model.contacts.filter(\.isSelected)
        model.updateDraft("第一份未发送草稿", for: people[0].id)
        model.updateDraft("第二份未发送草稿", for: people[1].id)
        model.simulatePair()
        XCTAssertEqual(model.draft(for: people[0].id), "第一份未发送草稿")
        XCTAssertEqual(model.draft(for: people[1].id), "第二份未发送草稿")
        let restored = AppModel(defaults: defaults, tokenStore: MemoryTokenStore())
        XCTAssertEqual(restored.draft(for: people[0].id), "第一份未发送草稿")
        XCTAssertEqual(restored.draft(for: people[1].id), "第二份未发送草稿")
        model.sendDemo(model.draft(for: people[0].id), to: people[0].id)
        XCTAssertEqual(model.draft(for: people[0].id), "")
        XCTAssertEqual(model.draft(for: people[1].id), "第二份未发送草稿")
    }

    @MainActor
    func testAwaitedPromptSaveReportsLocalValidationFailureAndSuccess() async {
        let model = AppModel(defaults: isolatedDefaults(), tokenStore: MemoryTokenStore())
        let original = model.prompt
        let context = model.promptEditContext
        let invalid = await model.savePrompt(String(repeating: "A", count: 65_537), context: context)
        XCTAssertFalse(invalid)
        XCTAssertEqual(model.prompt, original)
        let saved = await model.savePrompt("有效的新提示词", context: context)
        XCTAssertTrue(saved)
        XCTAssertEqual(model.prompt, "有效的新提示词")
    }

    @MainActor
    func testAwaitedCloudPromptFailureKeepsPreviousPromptAndReportsFailure() async {
        let cloud = FakeCloud()
        let model = AppModel(defaults: isolatedDefaults(), tokenStore: MemoryTokenStore(), makeClient: { _, _ in cloud })
        await model.connect(url: "https://control.example.test", token: String(repeating: "A", count: 43))
        let oldPrompt = model.prompt
        let context = model.promptEditContext
        let unsavedDraft = "必须保留的编辑稿"
        await cloud.setPromptSaveFailure(.unavailable)
        let failed = await model.savePrompt(unsavedDraft, context: context)
        XCTAssertFalse(failed)
        XCTAssertEqual(model.prompt, oldPrompt)
        XCTAssertEqual(model.promptEditContext, context)
        XCTAssertFalse(model.isBusy)
        await cloud.setPromptSaveFailure(nil)
        let saved = await model.savePrompt(unsavedDraft, context: context)
        XCTAssertTrue(saved)
        XCTAssertEqual(model.prompt, unsavedDraft)
        XCTAssertNotEqual(model.promptEditContext, context)
    }

    @MainActor
    func testRefreshCannotRebaseAnOldPromptDraftOntoANewerCloudRevision() async {
        let cloud = FakeCloud()
        let model = AppModel(defaults: isolatedDefaults(), tokenStore: MemoryTokenStore(), makeClient: { _, _ in cloud })
        await model.connect(url: "https://control.example.test", token: String(repeating: "A", count: 43))
        let context = model.promptEditContext
        await cloud.externallyChangePrompt("另一端保存的新版本")
        await model.refreshCloud()
        let callsBeforeSave = await cloud.recordedCalls()
        let saved = await model.savePrompt("旧版本基础上的未保存编辑稿", context: context)
        XCTAssertFalse(saved)
        XCTAssertEqual(model.prompt, "另一端保存的新版本")
        let callsAfterSave = await cloud.recordedCalls()
        XCTAssertEqual(callsBeforeSave, callsAfterSave, "A stale edit must be rejected before issuing a save with the newer revision.")
    }

    @MainActor
    func testCloudPromptConflictFetchesLatestForComparisonWithoutOverwritingDraft() async {
        let cloud = FakeCloud()
        let model = AppModel(defaults: isolatedDefaults(), tokenStore: MemoryTokenStore(), makeClient: { _, _ in cloud })
        await model.connect(url: "https://control.example.test", token: String(repeating: "A", count: 43))
        let originalContext = model.promptEditContext
        let unsavedDraft = "我的未保存编辑稿"
        await cloud.externallyChangePrompt("云端已经更新的版本")
        let conflict = await model.savePrompt(unsavedDraft, context: originalContext)
        XCTAssertFalse(conflict)
        XCTAssertEqual(model.prompt, "云端已经更新的版本")
        XCTAssertNotEqual(model.promptEditContext, originalContext)
        XCTAssertEqual(unsavedDraft, "我的未保存编辑稿")
        let reviewedContext = model.promptEditContext
        let savedAfterReview = await model.savePrompt(unsavedDraft, context: reviewedContext)
        XCTAssertTrue(savedAfterReview)
        XCTAssertEqual(model.prompt, unsavedDraft)
    }

    @MainActor
    func testNoReplyWhenStoppedOrContactUnselected() async throws {
        let model = AppModel(defaults: isolatedDefaults(), tokenStore: MemoryTokenStore())
        let selected = try XCTUnwrap(model.contacts.first)
        let unselected = try XCTUnwrap(model.contacts.first { !$0.isSelected })
        let baseline = model.replyCount
        model.sendDemo("停止时的模拟来信", to: selected.id)
        try await Task.sleep(nanoseconds: 400_000_000)
        XCTAssertEqual(model.replyCount, baseline)
        model.toggleRunning()
        model.sendDemo("未勾选的模拟来信", to: unselected.id)
        try await Task.sleep(nanoseconds: 400_000_000)
        XCTAssertEqual(model.replyCount, baseline)
        XCTAssertFalse(try XCTUnwrap(model.thread(unselected.id).last).isSample)
    }

    @MainActor
    func testSelectedContactsReplyConcurrentlyWithOrderedOneToThreePartReplies() async throws {
        let defaults = isolatedDefaults()
        var clock: TimeInterval = 100
        let companion = CicadaModel(defaults: defaults, now: { clock }, automatic: false)
        let model = AppModel(defaults: defaults, tokenStore: MemoryTokenStore(), cicada: companion)
        let selected = model.contacts.filter(\.isSelected)
        XCTAssertEqual(selected.count, 2)
        model.toggleRunning()
        model.sendDemo("这猫把我包当窝了", to: selected[0].id)
        model.sendDemo("行吧那我回家洗", to: selected[1].id)
        XCTAssertEqual(companion.cards.filter { $0.state == "ready" }.count, 2)
        clock = 102.99
        companion.tick()
        XCTAssertTrue(model.messages.filter { $0.isOutgoing && !$0.isSample }.isEmpty)
        clock = 103
        companion.tick()
        XCTAssertEqual(model.thread(selected[0].id).filter { $0.isOutgoing && !$0.isSample }.count, 2)
        XCTAssertEqual(model.thread(selected[1].id).filter { $0.isOutgoing && !$0.isSample }.count, 1)
        for person in selected {
            let dates = model.thread(person.id).map(\.date)
            XCTAssertEqual(dates, dates.sorted())
        }
        XCTAssertEqual(Set(model.messages.map(\.id)).count, model.messages.count)
    }

    @MainActor
    func testPauseAndResetCancelDelayedReplies() async throws {
        let model = AppModel(defaults: isolatedDefaults(), tokenStore: MemoryTokenStore())
        let person = try XCTUnwrap(model.contacts.first)
        model.toggleRunning()
        model.sendDemo("你好", to: person.id)
        model.toggleRunning()
        try await Task.sleep(nanoseconds: 400_000_000)
        XCTAssertTrue(model.thread(person.id).filter { $0.isOutgoing && !$0.isSample }.isEmpty)
        model.toggleRunning()
        model.sendDemo("再试一次", to: person.id)
        model.resetDemo()
        let sampleIDs = model.messages.map(\.id)
        try await Task.sleep(nanoseconds: 400_000_000)
        XCTAssertEqual(model.messages.map(\.id), sampleIDs)
        XCTAssertTrue(model.messages.allSatisfy(\.isSample))
    }

    func testOnlyHTTPSRootAddressesAndR10TokensAreAccepted() throws {
        let invalid = ["http://control.example.test", "https://user:secret@control.example.test",
                       "https://control.example.test?token=secret", "https://control.example.test#secret",
                       "https://control.example.test/v1/status", "https://control.example.test:0",
                       "https://control.example.test:65536", "file:///tmp/token", "https://"]
        for address in invalid { XCTAssertThrowsError(try CloudClient.validatedBaseURL(address), address) }
        XCTAssertEqual(try CloudClient.validatedBaseURL(" https://control.example.test/ ").absoluteString,
                       "https://control.example.test")
        XCTAssertThrowsError(try CloudClient.validatedToken("short"))
        XCTAssertThrowsError(try CloudClient.validatedToken(String(repeating: "a", count: 42) + "\nX"))
        XCTAssertEqual(try CloudClient.validatedToken(String(repeating: "A", count: 43)).count, 43)
    }

    @MainActor
    func testInvalidURLNeverCreatesClientAndDoesNotLeakSecrets() async {
        let defaults = isolatedDefaults()
        let store = MemoryTokenStore()
        let model = AppModel(defaults: defaults, tokenStore: store, makeClient: { _, _ in
            XCTFail("An invalid address must never create a network client.")
            return FakeCloud()
        })
        let token = String(repeating: "SECRET", count: 8)
        await model.connect(url: "https://name:password@control.example.test/?token=" + token, token: token)
        XCTAssertFalse(model.cloudConnected)
        XCTAssertFalse(model.isBusy)
        XCTAssertEqual(model.serverURL, "")
        XCTAssertFalse(model.notice?.contains(token) == true)
        XCTAssertFalse(model.notice?.contains("password") == true)
        XCTAssertEqual(store.saveCount, 0)
        let stored = storedContents(defaults)
        XCTAssertFalse(stored.contains(token))
        XCTAssertFalse(stored.contains("control.example.test"))
    }

    @MainActor
    func testExplicitCloudConnectHidesSamplesAndStoresTokenOnlyInTokenStore() async throws {
        let defaults = isolatedDefaults()
        let store = MemoryTokenStore()
        let cloud = FakeCloud()
        let model = AppModel(defaults: defaults, tokenStore: store, makeClient: { _, _ in cloud })
        let demoID = try XCTUnwrap(model.contacts.first?.id)
        model.updateDraft("本地草稿", for: demoID)
        let token = String(repeating: "A", count: 43)
        await model.connect(url: "https://control.example.test", token: token)
        XCTAssertTrue(model.cloudConnected)
        XCTAssertFalse(model.isDemo)
        XCTAssertTrue(model.messages.isEmpty)
        XCTAssertTrue(model.thread("cloud-peer").isEmpty)
        XCTAssertTrue(model.lastMessage("cloud-peer").contains("没有消息明细") || model.lastMessage("cloud-peer").contains("未提供消息明细"))
        XCTAssertEqual(model.contacts.map(\.id), ["cloud-peer"])
        XCTAssertEqual(model.replyCount, 4)
        XCTAssertEqual(store.token, token)
        let calls = await cloud.recordedCalls()
        XCTAssertEqual(calls, ["status", "prompt", "contacts"])
        let stored = storedContents(defaults)
        XCTAssertFalse(stored.contains(token))
        XCTAssertFalse(stored.contains("control.example.test"))
        model.sendDemo("不得发送", to: "cloud-peer")
        XCTAssertTrue(model.messages.isEmpty)
        model.disconnect()
        XCTAssertTrue(model.isDemo)
        XCTAssertEqual(model.draft(for: demoID), "本地草稿")
        XCTAssertFalse(model.running)
        XCTAssertNil(store.token)
        XCTAssertEqual(store.removeCount, 1)
    }

    @MainActor
    func testUnboundCloudDoesNotRequestContactsOrStartRealReplies() async {
        let cloud = FakeCloud(bound: false)
        let model = AppModel(defaults: isolatedDefaults(), tokenStore: MemoryTokenStore(), makeClient: { _, _ in cloud })
        await model.connect(url: "https://control.example.test", token: String(repeating: "A", count: 43))
        XCTAssertTrue(model.cloudConnected)
        XCTAssertTrue(model.contacts.isEmpty)
        model.toggleRunning()
        XCTAssertFalse(model.running)
        XCTAssertTrue(model.notice?.contains("绑定") == true)
        let calls = await cloud.recordedCalls()
        XCTAssertEqual(calls, ["status", "prompt"])
    }

    @MainActor
    func testDisconnectRevokesPendingConnectWithoutWritingToken() async throws {
        let store = MemoryTokenStore()
        let cloud = FakeCloud(statusDelay: 200_000_000)
        let model = AppModel(defaults: isolatedDefaults(), tokenStore: store, makeClient: { _, _ in cloud })
        let connection = Task { await model.connect(url: "https://control.example.test", token: String(repeating: "A", count: 43)) }
        try await Task.sleep(nanoseconds: 40_000_000)
        model.disconnect()
        await connection.value
        XCTAssertFalse(model.cloudConnected)
        XCTAssertTrue(model.isDemo)
        XCTAssertFalse(model.isBusy)
        XCTAssertEqual(store.saveCount, 0)
        XCTAssertNil(store.token)
    }

    func testCloudRequestUsesBearerHeaderAndNeverPlacesTokenInURL() async throws {
        let token = String(repeating: "B", count: 43)
        StubURLProtocol.capture.reset(status: 200, body: #"{"version":"10.0","mode":"cloud_protocol","state":"stopped","bound":true,"selected":1,"counts":{"done":2},"code":"","model_configured":true}"#)
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [StubURLProtocol.self]
        let client = try CloudClient(url: "https://control.example.test", token: token, configuration: configuration)
        let status = try await client.status()
        XCTAssertEqual(status.counts["done"], 2)
        let requests = StubURLProtocol.capture.requests()
        XCTAssertEqual(requests.count, 1)
        let request = try XCTUnwrap(requests.first)
        XCTAssertEqual(request.url?.absoluteString, "https://control.example.test/v1/status")
        XCTAssertEqual(request.httpMethod, "GET")
        XCTAssertEqual(request.value(forHTTPHeaderField: "Authorization"), "Bearer " + token)
        XCTAssertNil(request.url?.query)
        XCTAssertNil(request.url?.user)
        XCTAssertFalse(request.url?.absoluteString.contains(token) == true)
    }

    func testRedirectAndUntrustedServerTextProduceSafeChineseErrors() async throws {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [StubURLProtocol.self]
        let client = try CloudClient(url: "https://control.example.test", token: String(repeating: "A", count: 43), configuration: configuration)
        StubURLProtocol.capture.reset(status: 302, body: "{}")
        do {
            _ = try await client.status()
            XCTFail("Redirects must not be accepted.")
        } catch {
            XCTAssertEqual(error as? CloudFailure, .redirect)
        }
        XCTAssertEqual(StubURLProtocol.capture.requests().count, 1)
        StubURLProtocol.capture.reset(status: 500, body: #"{"error":"SECRET_SERVER_CONTENT_https://secret.example"}"#)
        do {
            _ = try await client.status()
            XCTFail("A server error must fail the operation.")
        } catch {
            XCTAssertFalse(error.localizedDescription.contains("SECRET"))
            XCTAssertFalse(error.localizedDescription.contains("secret.example"))
            XCTAssertTrue(error.localizedDescription.contains("云端"))
        }
    }
}

private final class MemoryTokenStore: CloudTokenStoring {
    var token: String?
    var saveCount = 0
    var removeCount = 0
    func save(_ token: String) throws { self.token = token; saveCount += 1 }
    func remove() throws { token = nil; removeCount += 1 }
}

private actor FakeCloud: CloudServing {
    nonisolated let baseURL = URL(string: "https://control.example.test")!
    private let bound: Bool
    private let statusDelay: UInt64
    private var calls: [String] = []
    private var selected = true
    private var promptText = "云端提示词"
    private var promptGeneration = 1
    private var promptSaveFailure: CloudFailure?
    init(bound: Bool = true, statusDelay: UInt64 = 0) {
        self.bound = bound
        self.statusDelay = statusDelay
    }
    func recordedCalls() -> [String] { calls }
    func setPromptSaveFailure(_ failure: CloudFailure?) { promptSaveFailure = failure }
    func externallyChangePrompt(_ text: String) {
        promptText = text
        promptGeneration += 1
    }
    func status() async throws -> CloudStatus {
        calls.append("status")
        if statusDelay > 0 { try await Task.sleep(nanoseconds: statusDelay) }
        return CloudStatus(version: "10.0", mode: "cloud_protocol", state: "stopped", bound: bound,
                           selected: bound ? 1 : 0, counts: ["done": 4], code: nil, modelConfigured: true)
    }
    func contacts() async throws -> CloudContacts {
        calls.append("contacts")
        return CloudContacts(items: [CloudContact(id: "cloud-peer", name: "真实目录名称", selected: selected, unavailable: nil)], revision: "contacts-r1")
    }
    func saveContacts(selected: [String], revision: String) async throws -> CloudContacts {
        calls.append("saveContacts")
        guard revision == "contacts-r1" else { throw CloudFailure.server("contact_revision_conflict") }
        self.selected = selected.contains("cloud-peer")
        return try await contacts()
    }
    func prompt() async throws -> CloudPrompt {
        calls.append("prompt")
        return CloudPrompt(prompt: promptText, revision: "prompt-r\(promptGeneration)")
    }
    func savePrompt(_ text: String, revision: String) async throws -> CloudPrompt {
        calls.append("savePrompt")
        if let promptSaveFailure { throw promptSaveFailure }
        guard revision == "prompt-r\(promptGeneration)" else { throw CloudFailure.server("prompt_revision_conflict") }
        promptText = text
        promptGeneration += 1
        return CloudPrompt(prompt: promptText, revision: "prompt-r\(promptGeneration)")
    }
    func setRunning(_ enabled: Bool) async throws -> CloudStatus {
        calls.append(enabled ? "start" : "stop")
        return CloudStatus(version: "10.0", mode: "cloud_protocol", state: enabled ? "running" : "stopped",
                           bound: bound, selected: selected ? 1 : 0, counts: ["done": 4], code: nil, modelConfigured: true)
    }
}

private final class StubURLProtocol: URLProtocol, @unchecked Sendable {
    static let capture = RequestCapture()
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() {
        let (status, body) = Self.capture.consume(request)
        let response = HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: "HTTP/1.1",
                                       headerFields: ["Content-Type": "application/json", "Location": "https://other.example.test"])!
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: Data(body.utf8))
        client?.urlProtocolDidFinishLoading(self)
    }
    override func stopLoading() {}
}

private final class RequestCapture: @unchecked Sendable {
    private let lock = NSLock()
    private var seen: [URLRequest] = []
    private var status = 200
    private var body = "{}"
    func reset(status: Int, body: String) {
        lock.lock()
        defer { lock.unlock() }
        self.status = status
        self.body = body
        seen = []
    }
    func consume(_ request: URLRequest) -> (Int, String) {
        lock.lock()
        defer { lock.unlock() }
        seen.append(request)
        return (status, body)
    }
    func requests() -> [URLRequest] {
        lock.lock()
        defer { lock.unlock() }
        return seen
    }
}
