import XCTest
@testable import ZhiliaoMobile

final class CicadaModelTests: XCTestCase {
    @MainActor private func fixture() -> (CicadaModel, CicadaClock, UserDefaults) {
        let suite = "zhiliao-r12-cicada-tests-" + UUID().uuidString
        let defaults = UserDefaults(suiteName: suite)!
        let clock = CicadaClock()
        let model = CicadaModel(defaults: defaults, now: { clock.time }, automatic: false)
        model.sync(running: true, contacts: people())
        return (model, clock, defaults)
    }
    private func people(secondSelected: Bool = true) -> [Person] {
        [Person(id: "p1", name: "小夏", tagline: "模拟", tintIndex: 0, isSelected: true, note: "", isPinned: false),
         Person(id: "p2", name: "阿晴", tagline: "模拟", tintIndex: 1, isSelected: secondSelected, note: "", isPinned: false)]
    }

    @MainActor func testTwoPeersAutoSendAtThreeSecondsAndNeverDuplicateOnLateChoice() async throws {
        let (model, clock, _) = fixture()
        var sent: [(String, [String])] = []
        model.onDemoSend = { sent.append(($0, $1)) }
        model.simulate()
        XCTAssertEqual(model.cards.count, 2)
        XCTAssertEqual(model.pendingCount, 2)
        clock.time = 102.99; model.tick()
        XCTAssertEqual(sent.count, 0)
        clock.time = 103; model.tick()
        XCTAssertEqual(sent.map(\.0), ["p1", "p2"])
        XCTAssertEqual(sent.map { $0.1.count }, [2, 1])
        let first = try XCTUnwrap(model.cards.first)
        await model.choose(cardID: first.id, candidateID: "c2")
        model.tick()
        XCTAssertEqual(sent.count, 2)
        XCTAssertEqual(model.approvedExampleCount, 0, "Autosent model samples must never train the personal style.")
    }

    @MainActor func testPracticeWaitsForAnExplicitChoiceWithoutReplacingPendingReplies() async throws {
        let (model, clock, _) = fixture()
        var sent: [String] = []
        model.onDemoSend = { peer, _ in sent.append(peer) }
        model.receiveDemo(peer: "p1", name: "小夏", incoming: "之前的来信")
        let existing = try XCTUnwrap(model.cards.first)

        model.simulate(holdForPractice: true)
        let practice = try XCTUnwrap(model.cards.last)
        XCTAssertEqual(model.cards.count, 2)
        XCTAssertEqual(model.cards.first, existing)
        XCTAssertEqual(practice.peer, "p2")
        XCTAssertEqual(practice.state, "editing")
        XCTAssertNil(practice.deadline)

        clock.time = 150; model.tick()
        XCTAssertEqual(sent, ["p1"])
        let edited = await model.beginEditing(cardID: practice.id)
        XCTAssertTrue(edited)
        let submitted = await model.submitEdit(cardID: practice.id, messages: ["练习回复"])
        XCTAssertTrue(submitted)
        XCTAssertEqual(sent, ["p1", "p2"])
    }

    @MainActor func testQueueFiltersKeepSameNameContactsSeparateAndSearchOnlyActualReplyText() throws {
        let (model, _, _) = fixture()
        model.simulate(holdForPractice: true)
        let held = try XCTUnwrap(model.cards.first)
        var failed = try XCTUnwrap(model.cards.last)
        failed.contactName = held.contactName
        failed.state = "error"
        failed.incoming = "另一条来信"
        var sent = held
        sent.id = "sent-earlier"
        sent.state = "sent"
        sent.chosenMessages = ["后来改成这句"]
        let cards = [sent, held, failed]
        XCTAssertEqual(ReplyQueue.rows(cards: cards, scope: .pending), [held])
        XCTAssertEqual(ReplyQueue.rows(cards: cards, scope: .history), [failed, sent])
        XCTAssertEqual(ReplyQueue.rows(cards: cards, scope: .failed, peer: held.peer), [])
        XCTAssertEqual(ReplyQueue.rows(cards: cards, scope: .failed, search: held.contactName), [failed])
        XCTAssertEqual(ReplyQueue.rows(cards: cards, scope: .history, search: "  后来改成  "), [sent])
        XCTAssertEqual(ReplyQueue.rows(cards: cards, scope: .history, search: "挑地方"), [])
        XCTAssertEqual(ReplyQueue.rows(cards: cards, scope: .failed, search: "后来改成",
                                       editDrafts: [failed.id: "后来改成保留在这里"]), [failed])
        XCTAssertEqual(ReplyQueue.rows(cards: cards, scope: .failed, search: "后来改成", peer: held.peer,
                                       editDrafts: [failed.id: "后来改成保留在这里"]), [])
    }

    @MainActor func testExpiresFirstPendingOrderDoesNotMoveExistingDraftOrItsContact() throws {
        let (model, clock, _) = fixture()
        model.receiveDemo(peer: "p1", name: "小夏", incoming: "留着改", holdForPractice: true)
        model.receiveDemo(peer: "p1", name: "小夏", incoming: "等前一条")
        model.receiveDemo(peer: "p2", name: "阿晴", incoming: "普通来信")
        let held = model.cards[0]
        let queued = model.cards[1]
        let ready = model.cards[2]
        var sooner = ready
        sooner.id = "ready-sooner"
        sooner.deadline = try XCTUnwrap(ready.deadline) - 1
        let rows = [held, queued, ready, sooner]
        XCTAssertEqual(ReplyQueue.rows(cards: rows, scope: .pending), [sooner, ready, held, queued])
        XCTAssertEqual(ReplyQueue.rows(cards: rows, scope: .pending, peer: held.peer), [held, queued])
        XCTAssertEqual(model.countdownLabel(for: ready), "3 秒后自动提交")
        XCTAssertEqual(queued.displayStatus(running: true, isDemo: true), "等该联系人前一条")
        clock.time = try XCTUnwrap(ready.deadline)
        XCTAssertEqual(model.countdownLabel(for: ready), "正在确认进度")
        XCTAssertTrue(model.cards.allSatisfy { $0.chosenMessages.isEmpty })
    }

    @MainActor func testChoiceImmediatelyCommitsOnlyOneCandidateAndTimeoutLoses() async throws {
        let (model, clock, _) = fixture()
        var sent: [[String]] = []; model.onDemoSend = { _, rows in sent.append(rows) }
        model.receiveDemo(peer: "p1", name: "小夏", incoming: "这猫把包当窝了")
        let card = try XCTUnwrap(model.cards.first)
        await model.choose(cardID: card.id, candidateID: "c2")
        XCTAssertEqual(sent, [card.candidates[1].messages])
        clock.time = 110; model.tick()
        await model.choose(cardID: card.id, candidateID: "c1")
        XCTAssertEqual(sent.count, 1)
    }

    @MainActor func testRenderedCandidateRevisionMustMatchBeforeExplicitSend() async throws {
        let (model, _, _) = fixture()
        model.simulate()
        let original = try XCTUnwrap(model.cards.first)
        let held = await model.beginEditing(cardID: original.id)
        XCTAssertTrue(held)
        var sent = 0
        model.onDemoSend = { _, _ in sent += 1 }
        await model.choose(cardID: original.id, candidateID: "c2", expectedRevision: original.revision)
        XCTAssertEqual(sent, 0)
        XCTAssertEqual(model.cards.first?.state, "editing")
        XCTAssertTrue(model.notice?.contains("已更新") == true)
        let current = try XCTUnwrap(model.cards.first)
        await model.choose(cardID: current.id, candidateID: "c2", expectedRevision: current.revision)
        XCTAssertEqual(sent, 1)
    }

    @MainActor func testExactDeadlineRejectsHoldAndKeepsDefault() async throws {
        let (model, clock, _) = fixture()
        var sent = 0; model.onDemoSend = { _, _ in sent += 1 }
        model.simulate()
        let card = try XCTUnwrap(model.cards.first)
        clock.time = 103
        let held = await model.beginEditing(cardID: card.id)
        XCTAssertFalse(held)
        XCTAssertEqual(sent, 2)
        XCTAssertEqual(model.cards.first?.state, "sent")
    }

    @MainActor func testEditHoldFreezesOwnCountdownButOtherPeerContinuesThenEditedPartsSend() async throws {
        let (model, clock, _) = fixture()
        var sent: [String] = []; model.onDemoSend = { peer, _ in sent.append(peer) }
        model.simulate()
        let card = try XCTUnwrap(model.cards.first)
        let held = await model.beginEditing(cardID: card.id)
        XCTAssertTrue(held)
        clock.time = 1000; model.tick()
        XCTAssertEqual(sent, ["p2"])
        XCTAssertEqual(model.cards.first?.state, "editing")
        let saved = await model.submitEdit(cardID: card.id, messages: ["还挺会挑地方", "你最后咋拿回来的"])
        XCTAssertTrue(saved)
        XCTAssertEqual(sent, ["p2", "p1"])
        XCTAssertEqual(model.cards.first?.chosenMessages.count, 2)
    }

    @MainActor func testHeldEditingSurvivesPauseResumeAndLocalRestartWithoutAutoSend() async throws {
        let (model, clock, defaults) = fixture()
        model.receiveDemo(peer: "p1", name: "小夏", incoming: "这猫把包当窝了")
        let card = try XCTUnwrap(model.cards.first)
        let held = await model.beginEditing(cardID: card.id); XCTAssertTrue(held)
        model.sync(running: false, contacts: people())
        model.sync(running: true, contacts: people())
        clock.time = 1000; model.tick()
        XCTAssertEqual(model.cards.first?.state, "editing")
        XCTAssertNil(model.cards.first?.deadline)
        let restored = CicadaModel(defaults: defaults, now: { clock.time }, automatic: false)
        restored.sync(running: true, contacts: people())
        clock.time = 2000; restored.tick()
        XCTAssertEqual(restored.cards.first?.state, "editing")
        XCTAssertEqual(restored.cards.first?.chosenMessages, [])
    }

    @MainActor func testSamePeerFIFOAndCancellationOnlyReleasesThatPeer() async throws {
        let (model, clock, _) = fixture()
        model.receiveDemo(peer: "p1", name: "小夏", incoming: "第一条")
        model.receiveDemo(peer: "p1", name: "小夏", incoming: "第二条")
        model.receiveDemo(peer: "p2", name: "阿晴", incoming: "第三条")
        XCTAssertEqual(model.cards.map(\.state), ["ready", "paused", "ready"])
        let first = try XCTUnwrap(model.cards.first)
        await model.cancel(cardID: first.id)
        XCTAssertEqual(model.cards.map(\.state), ["cancelled", "ready", "ready"])
        clock.time = 103; model.tick()
        XCTAssertEqual(model.cards.map(\.state), ["cancelled", "sent", "sent"])
    }

    @MainActor func testPauseUnselectAndRestartNeverCauseOldAutosend() async throws {
        let (model, clock, defaults) = fixture()
        var sent = 0; model.onDemoSend = { _, _ in sent += 1 }
        model.simulate()
        model.sync(running: false, contacts: people())
        clock.time = 1000; model.tick(); XCTAssertEqual(sent, 0)
        model.sync(running: true, contacts: people(secondSelected: false))
        XCTAssertEqual(model.cards.last?.state, "cancelled")
        clock.time = 1002.99; model.tick(); XCTAssertEqual(sent, 0)
        let restored = CicadaModel(defaults: defaults, now: { clock.time }, automatic: false)
        restored.sync(running: true, contacts: people())
        clock.time = 2000; restored.tick()
        XCTAssertTrue(restored.cards.allSatisfy { $0.state == "cancelled" })
        XCTAssertEqual(sent, 0)
    }

    @MainActor func testExplicitRewriteBecomesScopedReferenceAndCanBeRevoked() async throws {
        let (model, _, _) = fixture()
        model.receiveDemo(peer: "p1", name: "小夏", incoming: "这猫把包当窝了")
        let card = try XCTUnwrap(model.cards.first)
        await model.choose(cardID: card.id, candidateID: "c1")
        let rejected = await model.recordFeedback(cardID: card.id, tag: "not_me", rewrite: ["你这包被征用了"], scope: "peer", approved: false)
        XCTAssertFalse(rejected)
        XCTAssertEqual(model.approvedExampleCount, 0)
        let saved = await model.recordFeedback(cardID: card.id, tag: "not_me", rewrite: ["你这包被征用了"], scope: "peer", approved: true)
        XCTAssertTrue(saved)
        XCTAssertEqual(model.approvedExampleCount, 1)
        model.receiveDemo(peer: "p1", name: "小夏", incoming: "这猫真会挑地方")
        model.receiveDemo(peer: "p2", name: "阿晴", incoming: "这猫真会挑地方")
        XCTAssertEqual(model.cards[1].candidates[0].messages, ["你这包被征用了"])
        XCTAssertNotEqual(model.cards[2].candidates[0].messages, ["你这包被征用了"])
        let removed = await model.removeFeedback(id: card.id)
        XCTAssertTrue(removed)
        model.receiveDemo(peer: "p1", name: "小夏", incoming: "这猫又来了")
        XCTAssertNotEqual(model.cards.last?.candidates[0].messages, ["你这包被征用了"])
    }

    @MainActor func testTagOnlyFeedbackAndUnrelatedContextsNeverBecomePersonalText() async throws {
        let (model, _, _) = fixture()
        model.receiveDemo(peer: "p1", name: "小夏", incoming: "这猫把包当窝了")
        let card = try XCTUnwrap(model.cards.first)
        await model.choose(cardID: card.id, candidateID: "c1")
        let tagOnly = await model.recordFeedback(cardID: card.id, tag: "too_long", rewrite: [], scope: "general", approved: true)
        XCTAssertTrue(tagOnly); XCTAssertEqual(model.approvedExampleCount, 0)
        let saved = await model.recordFeedback(cardID: card.id, tag: "not_me", rewrite: ["包被征用了"], scope: "general", approved: true)
        XCTAssertTrue(saved)
        model.receiveDemo(peer: "p2", name: "阿晴", incoming: "这猫把包当窝了")
        XCTAssertEqual(model.cards.last?.candidates[0].messages, ["包被征用了"])
        model.receiveDemo(peer: "p1", name: "小夏", incoming: "你叫什么名字")
        XCTAssertEqual(model.cards.last?.candidates[0].messages, ["我叫阿辰", "叫我小辰就行"])
    }

    @MainActor func testInvalidEditRetainsHeldCardAndCannotSendBlankOrFourParts() async throws {
        let (model, clock, _) = fixture()
        model.simulate()
        let card = try XCTUnwrap(model.cards.first)
        let held = await model.beginEditing(cardID: card.id); XCTAssertTrue(held)
        let blank = await model.submitEdit(cardID: card.id, messages: ["  "]); XCTAssertFalse(blank)
        let tooMany = await model.submitEdit(cardID: card.id, messages: ["a", "b", "c", "d"]); XCTAssertFalse(tooMany)
        clock.time = 200; model.tick()
        XCTAssertEqual(model.cards.first?.state, "editing")
        XCTAssertEqual(model.cards.first?.chosenMessages, [])
    }

    @MainActor func testCloudTimeoutIsDisplayOnlyAndFailedDecisionDoesNotFakeSend() async throws {
        let (model, clock, _) = fixture()
        let remote = CicadaTestCloud()
        model.useCloud(remote, running: true)
        await model.refresh()
        XCTAssertFalse(model.isDemo)
        XCTAssertEqual(model.cards.count, 1)
        clock.time = 10000; model.tick()
        XCTAssertEqual(model.cards.first?.state, "ready")
        await remote.failDecisions()
        let held = await model.beginEditing(cardID: "source-1")
        XCTAssertFalse(held)
        XCTAssertEqual(model.cards.first?.state, "ready")
        XCTAssertNotNil(model.notice)
        let calls = await remote.decisionsCount(); XCTAssertEqual(calls, 1)
        model.useDemo()
        XCTAssertTrue(model.isDemo); XCTAssertFalse(model.running)
        XCTAssertFalse(model.cards.contains { $0.id == "source-1" })
    }

    @MainActor func testSlowBackgroundReadNeverBlocksHoldAndCannotRollbackItsResult() async throws {
        let (model, _, _) = fixture()
        let remote = CicadaTestCloud()
        model.useCloud(remote, running: true)
        await model.refresh()
        await remote.suspendNextRead()
        let refresh = Task { await model.refresh() }
        for _ in 0..<100 {
            if await remote.hasBlockedRead() { break }
            await Task.yield()
        }
        let blocked = await remote.hasBlockedRead(); XCTAssertTrue(blocked)
        XCTAssertFalse(model.isBusy, "A routine GET cannot disable the three-second decision window.")
        let held = await model.beginEditing(cardID: "source-1")
        XCTAssertTrue(held)
        XCTAssertEqual(model.cards.first?.state, "editing")
        try await remote.releaseRead()
        await refresh.value
        XCTAssertEqual(model.cards.first?.state, "editing", "The stale GET started before the hold must not undo it.")
        XCTAssertEqual(model.cards.first?.revision, 2)
    }

    @MainActor func testSlowPeerDecisionDoesNotBlockOtherPeerAndOlderResponseCannotRollback() async throws {
        let (model, _, _) = fixture()
        let remote = ParallelCicadaCloud()
        model.useCloud(remote, running: true)
        await model.refresh()
        XCTAssertEqual(model.cards.map(\.id), ["source-1", "source-2"], "Cloud newest-first snapshots must match the demo chronological storage.")
        let first = Task { await model.beginEditing(cardID: "source-1") }
        for _ in 0..<100 {
            if await remote.hasBlockedDecision() { break }
            await Task.yield()
        }
        XCTAssertTrue(model.isBusy(for: "source-1"))
        XCTAssertFalse(model.isBusy(for: "source-2"))
        let second = await model.beginEditing(cardID: "source-2")
        XCTAssertTrue(second, "A slow request for one peer cannot consume another peer's decision window.")
        try await remote.releaseDecision()
        let firstResult = await first.value
        XCTAssertTrue(firstResult)
        XCTAssertTrue(model.cards.allSatisfy { $0.state == "editing" && $0.revision == 2 })
        XCTAssertFalse(model.isBusy)
    }

    @MainActor func testPendingPeerDecisionStillRefreshesNewPeerAndKeepsNewestWholeSnapshot() async throws {
        try await checkArrivingPeerWhileDecisionIsPending(sequenced: true)
    }

    @MainActor func testEqualLegacyTimestampsDoNotEraseNewPeerFeedbackOrResumeStoppedState() async throws {
        try await checkArrivingPeerWhileDecisionIsPending(sequenced: false)
    }

    @MainActor private func checkArrivingPeerWhileDecisionIsPending(sequenced: Bool) async throws {
        let (model, _, _) = fixture()
        let remote = ArrivingPeerCloud(sequenced: sequenced)
        model.useCloud(remote, running: true)
        await model.refresh()
        let pending = Task { await model.beginEditing(cardID: "source-1") }
        for _ in 0..<100 {
            if await remote.hasBlockedDecision() { break }
            await Task.yield()
        }
        XCTAssertTrue(model.isBusy(for: "source-1"))
        let duplicate = await model.beginEditing(cardID: "source-1")
        XCTAssertFalse(duplicate)
        await remote.introduceSecondPeer()
        await model.refresh()
        XCTAssertNotNil(model.cards.first { $0.id == "source-2" }, "A slow A operation must not hide B's three-second window.")
        guard model.cards.contains(where: { $0.id == "source-2" }) else {
            await remote.releaseDecision(); _ = await pending.value
            return
        }
        XCTAssertFalse(model.isBusy(for: "source-2"))
        let secondHeld = await model.beginEditing(cardID: "source-2")
        XCTAssertTrue(secondHeld)
        await remote.stop()
        await model.refresh()
        XCTAssertFalse(model.running)
        await remote.releaseDecision()
        let firstHeld = await pending.value
        XCTAssertTrue(firstHeld)
        XCTAssertEqual(model.cards.map(\.id), ["source-1", "source-2"])
        XCTAssertTrue(model.cards.allSatisfy { $0.state == "editing" && $0.revision == 2 })
        XCTAssertEqual(model.feedback.first?.rewrite, ["新的本人改稿"])
        XCTAssertEqual(model.feedback.first?.revision, 2)
        XCTAssertFalse(model.running, "An old A reply cannot undo a newer stopped snapshot.")
        XCTAssertFalse(model.isBusy)
        let counts = await remote.decisionCounts()
        XCTAssertEqual(counts, ["source-1": 1, "source-2": 1])
    }

    @MainActor func testLegacyFeedbackDeletionSurvivesEarlierEqualTimeRead() async throws {
        let (model, _, _) = fixture()
        let remote = ArrivingPeerCloud(sequenced: false)
        model.useCloud(remote, running: true)
        await model.refresh()
        XCTAssertEqual(model.feedback.count, 1)
        await remote.suspendNextRead()
        let oldRead = Task { await model.refresh() }
        for _ in 0..<100 {
            if await remote.hasBlockedRead() { break }
            await Task.yield()
        }
        let removed = await model.removeFeedback(id: "archive")
        XCTAssertTrue(removed)
        XCTAssertTrue(model.feedback.isEmpty)
        await remote.releaseRead()
        await oldRead.value
        XCTAssertTrue(model.feedback.isEmpty, "A pre-deletion GET must not resurrect a revoked style example.")
    }

    @MainActor func testDeletionIsNotReportedSuccessfulWhenServiceKeepsReference() async throws {
        let (model, _, _) = fixture()
        let remote = ExpressionCicadaCloud(enabled: true)
        model.useCloud(remote, running: false)
        await model.refresh()
        let removed = await model.removeFeedback(id: "source-1")
        XCTAssertFalse(removed)
        XCTAssertEqual(model.feedback.count, 1)
        XCTAssertFalse(model.notice?.contains("已撤回") ?? false)
    }

    @MainActor func testLateDeletionDoesNotHideAReferenceRecreatedInNewerSnapshot() async throws {
        let (model, _, _) = fixture()
        let remote = ArrivingPeerCloud(sequenced: true)
        model.useCloud(remote, running: false)
        await model.refresh()
        await remote.suspendNextRemoval()
        let deletion = Task { await model.removeFeedback(id: "archive") }
        for _ in 0..<100 {
            if await remote.hasBlockedRemoval() { break }
            await Task.yield()
        }
        await remote.recreateReference()
        await model.refresh()
        await remote.releaseRemoval()
        let removed = await deletion.value
        XCTAssertFalse(removed)
        XCTAssertEqual(model.feedback.first?.rewrite, ["另一处重新认可的改稿"])
        XCTAssertFalse(model.notice?.contains("已撤回") ?? false)
    }

    @MainActor func testPendingMutationFromPreviousSessionCannotChangeReplacementSession() async throws {
        let (model, _, _) = fixture()
        let remote = ArrivingPeerCloud(sequenced: true)
        model.useCloud(remote, running: true)
        await model.refresh()
        let pending = Task { await model.beginEditing(cardID: "source-1") }
        for _ in 0..<100 {
            if await remote.hasBlockedDecision() { break }
            await Task.yield()
        }
        model.useDemo()
        let demoCards = model.cards
        await remote.releaseDecision()
        let held = await pending.value
        XCTAssertFalse(held)
        XCTAssertTrue(model.isDemo)
        XCTAssertEqual(model.cards, demoCards)
        XCTAssertFalse(model.isBusy)
        XCTAssertTrue(model.feedback.isEmpty)
    }

    @MainActor func testApprovedDemoReferenceSurvivesHistoryPruningAndRestart() async throws {
        let (model, clock, defaults) = fixture()
        model.receiveDemo(peer: "p1", name: "小夏", incoming: "这猫把包当窝了")
        let source = try XCTUnwrap(model.cards.first)
        await model.choose(cardID: source.id, candidateID: "c1")
        let saved = await model.recordFeedback(cardID: source.id, tag: "not_me", rewrite: ["包被它征用了"], scope: "peer", approved: true)
        XCTAssertTrue(saved)
        for index in 0..<205 {
            model.receiveDemo(peer: "p2", name: "阿晴", incoming: "无关的模拟消息\(index)")
            let card = try XCTUnwrap(model.cards.last)
            await model.choose(cardID: card.id, candidateID: "c1")
        }
        XCTAssertNotNil(model.cards.first { $0.id == source.id })
        let restored = CicadaModel(defaults: defaults, now: { clock.time }, automatic: false)
        restored.sync(running: true, contacts: people())
        restored.receiveDemo(peer: "p1", name: "小夏", incoming: "这猫又来了")
        XCTAssertEqual(restored.cards.last?.candidates.first?.messages, ["包被它征用了"])
        XCTAssertEqual(restored.approvedExampleCount, 1)
    }

    @MainActor func testDemoExpressionToggleRetainsOriginAndPersistsWithoutSending() async throws {
        let (model, clock, defaults) = fixture()
        var sends = 0; model.onDemoSend = { _, _ in sends += 1 }
        model.receiveDemo(peer: "p1", name: "小夏", incoming: "猫把包当窝了")
        let source = try XCTUnwrap(model.cards.first)
        await model.choose(cardID: source.id, candidateID: "c2")
        let saved = await model.recordFeedback(cardID: source.id, tag: "not_me", rewrite: ["我的猫包表达"], scope: "peer", approved: true)
        XCTAssertTrue(saved)
        XCTAssertEqual(model.feedback.first?.sourceMessages, source.candidates[1].messages)
        XCTAssertEqual(model.feedback.first?.sourceIncoming, source.incoming)
        XCTAssertEqual(model.feedback.first?.contactName, "小夏")
        let cardsBefore = model.cards
        let disabled = await model.setFeedbackEnabled(id: source.id, enabled: false)
        XCTAssertTrue(disabled); XCTAssertEqual(model.approvedExampleCount, 0)
        XCTAssertEqual(model.cards, cardsBefore); XCTAssertEqual(sends, 1)
        model.receiveDemo(peer: "p1", name: "小夏", incoming: "这猫又来了")
        XCTAssertNotEqual(model.cards.last?.candidates[0].messages, ["我的猫包表达"])
        let restored = CicadaModel(defaults: defaults, now: { clock.time }, automatic: false)
        XCTAssertEqual(restored.feedback.first?.enabled, false)
        XCTAssertEqual(restored.feedback.first?.sourceMessages, source.candidates[1].messages)
        let enabled = await restored.setFeedbackEnabled(id: source.id, enabled: true)
        XCTAssertTrue(enabled); XCTAssertEqual(restored.approvedExampleCount, 1)
        restored.sync(running: true, contacts: people())
        restored.receiveDemo(peer: "p1", name: "小夏", incoming: "猫又躺包里了")
        XCTAssertEqual(restored.cards.last?.candidates[0].messages, ["我的猫包表达"])
        XCTAssertEqual(sends, 1)
    }

    @MainActor func testSavedPracticeSurvivesHistoryPruningAndRestart() async throws {
        let (model, clock, defaults) = fixture()
        let source = try XCTUnwrap(model.receiveDemo(peer: "p1", name: "小夏", incoming: "想留着练的来信"))
        XCTAssertFalse(model.setPracticeSaved(source.id, saved: true))
        await model.choose(cardID: source.id, candidateID: "c1")
        XCTAssertTrue(model.setPracticeSaved(source.id, saved: true))
        clock.time += 1
        model.recordSavedPracticeStart(source.id)
        for index in 0..<205 {
            let card = try XCTUnwrap(model.receiveDemo(peer: "p2", name: "阿晴", incoming: "新的来信 \(index)"))
            await model.choose(cardID: card.id, candidateID: "c1")
        }
        let restored = CicadaModel(defaults: defaults, now: { clock.time }, automatic: false)
        let saved = try XCTUnwrap(ReplyQueue.rows(cards: restored.cards, scope: .practice).first)
        XCTAssertEqual(saved.id, source.id)
        XCTAssertEqual(saved.incoming, source.incoming)
        XCTAssertEqual(saved.savedPractice?.lastStartedAt, clock.time)
        XCTAssertTrue(restored.setPracticeSaved(source.id, saved: false))
        XCTAssertTrue(ReplyQueue.rows(cards: restored.cards, scope: .practice).isEmpty)
        XCTAssertNotNil(restored.cards.first { $0.id == source.id })
    }

    @MainActor func testArchivedDemoExampleEditsFromPersistedOriginWithoutResending() async throws {
        let (_, clock, defaults) = fixture()
        let row = CicadaFeedback(id: "archived", peer: "p1", tag: "good", rewrite: ["旧的本人说法"], scope: "peer",
                                 approved: true, createdAt: 90, revision: 2, enabled: false, contactName: "小夏",
                                 sourceIncoming: "猫把包当窝了", sourceMessages: ["原来的回复"], sourceRevision: 3)
        struct StoredFixture: Encodable { let cards: [CicadaCard]; let feedback: [CicadaFeedback] }
        defaults.set(try JSONEncoder().encode(StoredFixture(cards: [], feedback: [row])), forKey: "cn.zhiliao.public.preview.cicada-demo")
        let restored = CicadaModel(defaults: defaults, now: { clock.time }, automatic: false)
        let saved = await restored.recordFeedback(cardID: row.id, tag: "not_me", rewrite: ["归档后重新认可的说法"], scope: "general", approved: true)
        XCTAssertTrue(saved); XCTAssertTrue(restored.cards.isEmpty)
        XCTAssertEqual(restored.feedback.first?.enabled, false, "Editing does not silently re-enable a disabled reference.")
        XCTAssertEqual(restored.feedback.first?.sourceMessages, row.sourceMessages)
        XCTAssertEqual(restored.feedback.first?.sourceIncoming, row.sourceIncoming)
        XCTAssertEqual(restored.feedback.first?.revision, 3)
        let enabled = await restored.setFeedbackEnabled(id: row.id, enabled: true)
        XCTAssertTrue(enabled)
        restored.sync(running: true, contacts: people())
        restored.receiveDemo(peer: "p2", name: "阿晴", incoming: "猫把包当窝了")
        XCTAssertEqual(restored.cards.last?.candidates[0].messages, ["归档后重新认可的说法"])
    }

    @MainActor func testArchivedLocalExampleEditAndToggleSendSourceAndFeedbackRevisions() async throws {
        let (model, _, _) = fixture()
        let remote = ExpressionCicadaCloud(archived: true, enabled: false)
        model.useCloud(remote, running: false, local: true)
        await model.refresh()
        XCTAssertTrue(model.cards.isEmpty)
        let saved = await model.recordFeedback(cardID: "source-1", tag: "too_long", rewrite: ["新的本人说法"], scope: "general", approved: true)
        XCTAssertTrue(saved); XCTAssertEqual(model.feedback.first?.enabled, false)
        let enabled = await model.setFeedbackEnabled(id: "source-1", enabled: true)
        XCTAssertTrue(enabled); XCTAssertEqual(model.approvedExampleCount, 1)
        let requests = await remote.requests()
        XCTAssertEqual(requests.count, 2)
        XCTAssertEqual(requests.map(\.revision), [3, 3])
        XCTAssertEqual(requests.map(\.feedbackRevision), [1, 2])
        XCTAssertEqual(requests.map(\.enabled), [false, true])
        XCTAssertEqual(model.feedback.first?.sourceMessages, ["原来的回复"])
        XCTAssertEqual(model.feedback.first?.sourceIncoming, "猫把包当窝了")
        XCTAssertTrue(model.cards.isEmpty, "Library management must not recreate an archived sendable card.")
    }

    @MainActor func testLegacyRemoteToggleIsUnsupportedButLegacySaveRemainsCompatible() async throws {
        let (model, _, _) = fixture()
        let remote = ExpressionCicadaCloud(enabled: nil)
        model.useCloud(remote, running: false)
        await model.refresh()
        XCTAssertEqual(model.approvedExampleCount, 1)
        let toggled = await model.setFeedbackEnabled(id: "source-1", enabled: false)
        XCTAssertFalse(toggled)
        let before = await remote.requests()
        XCTAssertTrue(before.isEmpty)
        let saved = await model.recordFeedback(cardID: "source-1", tag: "good", rewrite: ["旧服务也能保存"], scope: "peer", approved: true)
        XCTAssertTrue(saved)
        let requests = await remote.requests()
        let request = try XCTUnwrap(requests.last)
        XCTAssertNil(request.enabled); XCTAssertNil(request.feedbackRevision)
        XCTAssertEqual(model.feedback.first?.rewrite, ["旧服务也能保存"])
    }

    @MainActor func testToggleRequiresMatchingAcknowledgementAndKeepsLastConfirmedState() async throws {
        let (model, _, _) = fixture()
        let remote = ExpressionCicadaCloud(enabled: true)
        model.useCloud(remote, running: false, local: true)
        await model.refresh()
        await remote.ignoreEnabledWrites()
        let result = await model.setFeedbackEnabled(id: "source-1", enabled: false)
        XCTAssertFalse(result)
        XCTAssertEqual(model.feedback.first?.enabled, true)
        XCTAssertEqual(model.approvedExampleCount, 1)
        XCTAssertNotNil(model.notice)
    }

    @MainActor func testRemoteArchivedMetadataDoesNotInventUnsupportedSourceEditing() async throws {
        let (model, _, _) = fixture()
        let remote = ExpressionCicadaCloud(archived: true, enabled: true)
        model.useCloud(remote, running: false)
        await model.refresh()
        let saved = await model.recordFeedback(cardID: "source-1", tag: "good", rewrite: ["新的说法"], scope: "peer", approved: true)
        let toggled = await model.setFeedbackEnabled(id: "source-1", enabled: false)
        XCTAssertFalse(saved); XCTAssertFalse(toggled)
        let requests = await remote.requests()
        XCTAssertTrue(requests.isEmpty)
    }

    @MainActor func testStaleFeedbackEditDoesNotClaimSuccessOrOverwriteLatestReference() async throws {
        let (model, _, _) = fixture()
        let remote = ExpressionCicadaCloud(enabled: true)
        model.useCloud(remote, running: false, local: true)
        await model.refresh()
        await remote.editElsewhere()
        let result = await model.recordFeedback(cardID: "source-1", tag: "not_me", rewrite: ["过期页面的说法"], scope: "peer", approved: true)
        XCTAssertFalse(result)
        await model.refresh()
        XCTAssertEqual(model.feedback.first?.rewrite, ["另一处更新的本人说法"])
        XCTAssertEqual(model.feedback.first?.enabled, false)
        XCTAssertEqual(model.approvedExampleCount, 0)
    }

    func testCloudWireContractUsesExactRoutesBodiesAndBearerOnly() async throws {
        let capture = CicadaWireProtocol.capture
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [CicadaWireProtocol.self]
        let token = String(repeating: "C", count: 43)
        let client = try CloudClient(url: "https://cicada.example.test", token: token, configuration: configuration)
        capture.reset()
        let snapshot = try await client.cicadaSnapshot()
        XCTAssertEqual(snapshot.items[0].chosenMessages, [])
        XCTAssertEqual(snapshot.items[0].revision, 1)
        _ = try await client.decideCicada(CicadaDecision(id: "source-1", revision: 1, action: "choose", candidateID: "c2"))
        _ = try await client.decideCicada(CicadaDecision(id: "source-1", revision: 2, action: "hold"))
        _ = try await client.decideCicada(CicadaDecision(id: "source-1", revision: 3, action: "edit", messages: ["第一条", "第二条"]))
        _ = try await client.saveCicadaFeedback(CicadaFeedbackRequest(id: "source-1", revision: 4, tag: "not_me", rewrite: ["我会这样说"], scope: "peer", approved: true))
        _ = try await client.removeCicadaFeedback(id: "source-1")
        let requests = capture.requests()
        XCTAssertEqual(requests.map { $0.url!.path }, ["/v1/cicada", "/v1/cicada/decide", "/v1/cicada/decide", "/v1/cicada/decide", "/v1/cicada/feedback", "/v1/cicada/feedback/remove"])
        XCTAssertEqual(requests.map(\.httpMethod), ["GET", "POST", "POST", "POST", "POST", "POST"])
        for request in requests {
            XCTAssertEqual(request.value(forHTTPHeaderField: "Authorization"), "Bearer " + token)
            XCTAssertNil(request.url!.query)
            XCTAssertFalse(request.url!.absoluteString.contains(token))
        }
        let bodies = try requests.dropFirst().map { try XCTUnwrap(JSONSerialization.jsonObject(with: XCTUnwrap($0.httpBody)) as? [String: Any]) }
        XCTAssertEqual(Set(bodies[0].keys), ["id", "revision", "action", "candidate_id"])
        XCTAssertEqual(Set(bodies[1].keys), ["id", "revision", "action"])
        XCTAssertEqual(Set(bodies[2].keys), ["id", "revision", "action", "messages"])
        XCTAssertEqual(Set(bodies[3].keys), ["id", "revision", "tag", "rewrite", "scope", "approved"])
        XCTAssertEqual(Set(bodies[4].keys), ["id"])
    }
}

@MainActor private final class CicadaClock { var time: TimeInterval = 100 }

private let cicadaWireJSON = #"{"items":[{"id":"source-1","peer":"p1","contact_name":"小夏","incoming":"猫把包当窝了","candidates":[{"id":"c1","messages":["真会挑地方","你咋拿回来的"]},{"id":"c2","messages":["包被征用了"]}],"selected_id":"c1","state":"ready","revision":1,"deadline":103.0,"chosen_messages":[],"error":""}],"feedback":[],"server_time":100.0,"window_seconds":3,"running":true}"#

private actor CicadaTestCloud: CloudServing {
    nonisolated let baseURL = URL(string: "https://cicada.example.test")!
    var fails = false
    var count = 0
    var suspendRead = false
    var blockedRead: CheckedContinuation<CicadaSnapshot, Never>?
    func suspendNextRead() { suspendRead = true }
    func hasBlockedRead() -> Bool { blockedRead != nil }
    func releaseRead() throws {
        blockedRead?.resume(returning: try value())
        blockedRead = nil
    }
    private func value() throws -> CicadaSnapshot { try JSONDecoder().decode(CicadaSnapshot.self, from: Data(cicadaWireJSON.utf8)) }
    func failDecisions() { fails = true }
    func decisionsCount() -> Int { count }
    func cicadaSnapshot() async throws -> CicadaSnapshot {
        if suspendRead {
            suspendRead = false
            return await withCheckedContinuation { blockedRead = $0 }
        }
        return try value()
    }
    func decideCicada(_ request: CicadaDecision) async throws -> CicadaSnapshot {
        count += 1; if fails { throw CloudFailure.unavailable }
        var snapshot = try value()
        snapshot.items[0].state = request.action == "hold" ? "editing" : "submitting"
        snapshot.items[0].deadline = nil
        snapshot.items[0].revision = request.revision + 1
        return snapshot
    }
    func status() async throws -> CloudStatus { throw CloudFailure.unavailable }
    func contacts() async throws -> CloudContacts { throw CloudFailure.unavailable }
    func saveContacts(selected: [String], revision: String) async throws -> CloudContacts { throw CloudFailure.unavailable }
    func prompt() async throws -> CloudPrompt { throw CloudFailure.unavailable }
    func savePrompt(_ text: String, revision: String) async throws -> CloudPrompt { throw CloudFailure.unavailable }
    func setRunning(_ enabled: Bool) async throws -> CloudStatus { throw CloudFailure.unavailable }
}

private actor ExpressionCicadaCloud: CloudServing {
    nonisolated let baseURL = URL(string: "https://expression.example.test")!
    private var row: CicadaFeedback
    private let archived: Bool
    private var sequence = 0
    private var writes: [CicadaFeedbackRequest] = []
    private var ignoresEnabled = false
    init(archived: Bool = false, enabled: Bool?) {
        self.archived = archived
        row = CicadaFeedback(id: "source-1", peer: "p1", tag: "not_me", rewrite: ["旧的本人说法"], scope: "peer",
                             approved: true, createdAt: 90, revision: 1, enabled: enabled, contactName: "小夏",
                             sourceIncoming: "猫把包当窝了", sourceMessages: ["原来的回复"], sourceRevision: 3)
    }
    func requests() -> [CicadaFeedbackRequest] { writes }
    func ignoreEnabledWrites() { ignoresEnabled = true }
    func editElsewhere() { row.rewrite = ["另一处更新的本人说法"]; row.enabled = false; row.revision += 1 }
    private func value() throws -> CicadaSnapshot {
        sequence += 1
        var snapshot = try JSONDecoder().decode(CicadaSnapshot.self, from: Data(cicadaWireJSON.utf8))
        snapshot.items[0].state = "sent"; snapshot.items[0].revision = 3; snapshot.items[0].deadline = nil
        snapshot.items[0].chosenMessages = ["原来的回复"]
        if archived { snapshot.items = [] }
        snapshot.feedback = [row]; snapshot.running = false; snapshot.snapshotRevision = sequence
        return snapshot
    }
    func cicadaSnapshot() async throws -> CicadaSnapshot { try value() }
    func removeCicadaFeedback(id: String) async throws -> CicadaSnapshot { try value() }
    func saveCicadaFeedback(_ request: CicadaFeedbackRequest) async throws -> CicadaSnapshot {
        writes.append(request)
        guard request.revision == 3 else { throw CloudFailure.server("cicada_changed") }
        if let expected = request.feedbackRevision, expected != row.revision { throw CloudFailure.server("cicada_feedback_changed") }
        row.tag = request.tag; row.rewrite = request.rewrite; row.scope = request.scope; row.approved = request.approved
        if !ignoresEnabled, let enabled = request.enabled { row.enabled = enabled }
        row.revision += 1
        return try value()
    }
    func status() async throws -> CloudStatus { throw CloudFailure.unavailable }
    func contacts() async throws -> CloudContacts { throw CloudFailure.unavailable }
    func saveContacts(selected: [String], revision: String) async throws -> CloudContacts { throw CloudFailure.unavailable }
    func prompt() async throws -> CloudPrompt { throw CloudFailure.unavailable }
    func savePrompt(_ text: String, revision: String) async throws -> CloudPrompt { throw CloudFailure.unavailable }
    func setRunning(_ enabled: Bool) async throws -> CloudStatus { throw CloudFailure.unavailable }
}

private final class CicadaWireProtocol: URLProtocol, @unchecked Sendable {
    static let capture = CicadaWireCapture()
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() {
        var captured = request
        if captured.httpBody == nil, let stream = captured.httpBodyStream {
            stream.open(); defer { stream.close() }
            var data = Data(); var buffer = [UInt8](repeating: 0, count: 4096)
            while stream.hasBytesAvailable {
                let count = stream.read(&buffer, maxLength: buffer.count)
                if count <= 0 { break }
                data.append(buffer, count: count)
            }
            captured.httpBody = data
        }
        Self.capture.append(captured)
        let response = HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: "HTTP/1.1", headerFields: ["Content-Type": "application/json"])!
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: Data(cicadaWireJSON.utf8))
        client?.urlProtocolDidFinishLoading(self)
    }
    override func stopLoading() {}
}
private final class CicadaWireCapture: @unchecked Sendable {
    private let lock = NSLock(); private var rows: [URLRequest] = []
    func reset() { lock.lock(); defer { lock.unlock() }; rows = [] }
    func append(_ row: URLRequest) { lock.lock(); defer { lock.unlock() }; rows.append(row) }
    func requests() -> [URLRequest] { lock.lock(); defer { lock.unlock() }; return rows }
}

private actor ParallelCicadaCloud: CloudServing {
    nonisolated let baseURL = URL(string: "https://cicada.example.test")!
    var blocked: CheckedContinuation<CicadaSnapshot, Never>?
    private func snapshot(time: Double = 100, firstEditing: Bool = false, secondEditing: Bool = false) throws -> CicadaSnapshot {
        var value = try JSONDecoder().decode(CicadaSnapshot.self, from: Data(cicadaWireJSON.utf8))
        var first = value.items[0]
        var second = first; second.id = "source-2"; second.peer = "p2"; second.contactName = "阿晴"
        if firstEditing { first.state = "editing"; first.deadline = nil; first.revision = 2 }
        if secondEditing { second.state = "editing"; second.deadline = nil; second.revision = 2 }
        value.items = [second, first]; value.serverTime = time
        return value
    }
    func hasBlockedDecision() -> Bool { blocked != nil }
    func releaseDecision() throws {
        blocked?.resume(returning: try snapshot(time: 150, firstEditing: true))
        blocked = nil
    }
    func cicadaSnapshot() async throws -> CicadaSnapshot { try snapshot() }
    func decideCicada(_ request: CicadaDecision) async throws -> CicadaSnapshot {
        if request.id == "source-1" { return await withCheckedContinuation { blocked = $0 } }
        return try snapshot(time: 200, firstEditing: true, secondEditing: true)
    }
    func status() async throws -> CloudStatus { throw CloudFailure.unavailable }
    func contacts() async throws -> CloudContacts { throw CloudFailure.unavailable }
    func saveContacts(selected: [String], revision: String) async throws -> CloudContacts { throw CloudFailure.unavailable }
    func prompt() async throws -> CloudPrompt { throw CloudFailure.unavailable }
    func savePrompt(_ text: String, revision: String) async throws -> CloudPrompt { throw CloudFailure.unavailable }
    func setRunning(_ enabled: Bool) async throws -> CloudStatus { throw CloudFailure.unavailable }
}

/// Returns a frozen pre-arrival A response after B has already been read and edited.
/// Legacy mode deliberately uses one wall-clock timestamp for every snapshot.
private actor ArrivingPeerCloud: CloudServing {
    private var suspendRemoval = false
    private var blockedRemoval: CheckedContinuation<CicadaSnapshot, Never>?
    private var removalSnapshot: CicadaSnapshot?
    func suspendNextRemoval() { suspendRemoval = true }
    func hasBlockedRemoval() -> Bool { blockedRemoval != nil }
    func releaseRemoval() {
        if let value = removalSnapshot { blockedRemoval?.resume(returning: value) }
        blockedRemoval = nil; removalSnapshot = nil
    }
    func recreateReference() {
        feedback = [CicadaFeedback(id: "archive", peer: "p1", tag: "good", rewrite: ["另一处重新认可的改稿"],
                                  scope: "peer", approved: true, createdAt: 100, revision: 2)]
    }
    nonisolated let baseURL = URL(string: "https://cicada.example.test")!
    private let sequenced: Bool
    private var sequence = 0
    private var first: CicadaCard
    private var second: CicadaCard?
    private var feedback: [CicadaFeedback]
    private var running = true
    private var counts: [String: Int] = [:]
    private var blockedDecision: CheckedContinuation<CicadaSnapshot, Never>?
    private var decisionSnapshot: CicadaSnapshot?
    private var suspendRead = false
    private var blockedRead: CheckedContinuation<CicadaSnapshot, Never>?
    private var readSnapshot: CicadaSnapshot?

    init(sequenced: Bool) {
        self.sequenced = sequenced
        first = try! JSONDecoder().decode(CicadaSnapshot.self, from: Data(cicadaWireJSON.utf8)).items[0]
        feedback = [CicadaFeedback(id: "archive", peer: "p1", tag: "not_me", rewrite: ["旧的本人改稿"],
                                   scope: "peer", approved: true, createdAt: 90, revision: 1)]
    }
    private func snapshot() -> CicadaSnapshot {
        sequence += 1
        return CicadaSnapshot(items: second.map { [$0, first] } ?? [first], feedback: feedback,
                              serverTime: 100, windowSeconds: 3, running: running,
                              snapshotRevision: sequenced ? sequence : nil)
    }
    func hasBlockedDecision() -> Bool { blockedDecision != nil }
    func decisionCounts() -> [String: Int] { counts }
    func releaseDecision() {
        if let value = decisionSnapshot { blockedDecision?.resume(returning: value) }
        blockedDecision = nil; decisionSnapshot = nil
    }
    func introduceSecondPeer() {
        var card = first; card.id = "source-2"; card.peer = "p2"; card.contactName = "阿晴"
        card.state = "ready"; card.revision = 1; card.deadline = 103
        second = card
        feedback[0].rewrite = ["新的本人改稿"]; feedback[0].revision = 2
    }
    func stop() { running = false }
    func suspendNextRead() { suspendRead = true }
    func hasBlockedRead() -> Bool { blockedRead != nil }
    func releaseRead() {
        if let value = readSnapshot { blockedRead?.resume(returning: value) }
        blockedRead = nil; readSnapshot = nil
    }
    func cicadaSnapshot() async throws -> CicadaSnapshot {
        let value = snapshot()
        if suspendRead {
            suspendRead = false; readSnapshot = value
            return await withCheckedContinuation { blockedRead = $0 }
        }
        return value
    }
    func decideCicada(_ request: CicadaDecision) async throws -> CicadaSnapshot {
        counts[request.id, default: 0] += 1
        if request.id == first.id {
            first.state = "editing"; first.revision += 1; first.deadline = nil
            decisionSnapshot = snapshot()
            return await withCheckedContinuation { blockedDecision = $0 }
        }
        guard second?.id == request.id else { throw CloudFailure.server("cicada_changed") }
        second?.state = "editing"; second?.revision += 1; second?.deadline = nil
        return snapshot()
    }
    func removeCicadaFeedback(id: String) async throws -> CicadaSnapshot {
        feedback.removeAll { $0.id == id }
        let value = snapshot()
        if suspendRemoval {
            suspendRemoval = false; removalSnapshot = value
            return await withCheckedContinuation { blockedRemoval = $0 }
        }
        return value
    }
    func status() async throws -> CloudStatus { throw CloudFailure.unavailable }
    func contacts() async throws -> CloudContacts { throw CloudFailure.unavailable }
    func saveContacts(selected: [String], revision: String) async throws -> CloudContacts { throw CloudFailure.unavailable }
    func prompt() async throws -> CloudPrompt { throw CloudFailure.unavailable }
    func savePrompt(_ text: String, revision: String) async throws -> CloudPrompt { throw CloudFailure.unavailable }
    func setRunning(_ enabled: Bool) async throws -> CloudStatus { throw CloudFailure.unavailable }
}
