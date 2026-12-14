import Foundation
import Combine

struct CicadaCandidate: Codable, Equatable, Identifiable, Sendable { var id: String; var messages: [String] }

struct SavedPractice: Codable, Equatable, Sendable {
    let addedAt: TimeInterval
    var lastStartedAt: TimeInterval? = nil
}

struct CicadaCard: Codable, Equatable, Identifiable, Sendable {
    var id: String
    var peer: String
    var contactName: String
    var incoming: String
    var candidates: [CicadaCandidate]
    var selectedID: String
    var state: String
    var revision: Int
    var deadline: TimeInterval?
    var chosenMessages: [String]
    var error: String
    var isolatedPractice: Bool? = nil
    var previousPracticeReply: [String]? = nil
    var savedPractice: SavedPractice? = nil
    var isSavedForPractice: Bool { state == "sent" && savedPractice != nil }
    var isActionable: Bool { ["ready", "editing"].contains(state) }
    var isPending: Bool { ["ready", "editing", "paused", "submitting"].contains(state) }
    var title: String { contactName }
    var statusLabel: String {
        switch state {
        case "ready": return "待选择"
        case "editing": return "编辑中 · 已暂停倒计时"
        case "submitting": return "正在发送"
        case "sent": return "已发送"
        case "cancelled": return "本条已取消"
        case "paused": return "已暂停"
        default: return "需要核对"
        }
    }
    func displayStatus(running: Bool, isDemo: Bool) -> String {
        switch state {
        case "sent" where isDemo: return "模拟已提交"
        case "paused" where running: return isDemo ? "等该联系人前一条" : "等待处理"
        case "error": return "发送待核对"
        default: return statusLabel
        }
    }
    enum CodingKeys: String, CodingKey {
        case id, peer, incoming, candidates, state, revision, deadline, error
        case isolatedPractice = "isolated_practice"
        case previousPracticeReply = "previous_practice_reply"
        case savedPractice = "saved_practice"
        case contactName = "contact_name", selectedID = "selected_id", chosenMessages = "chosen_messages"
    }
}

struct CicadaFeedback: Codable, Equatable, Identifiable, Sendable {
    var id: String
    var peer: String
    var tag: String
    var rewrite: [String]
    var scope: String
    var approved: Bool
    var createdAt: TimeInterval
    var revision: Int
    var enabled: Bool? = nil
    var contactName: String? = nil
    var sourceIncoming: String? = nil
    var sourceMessages: [String]? = nil
    var sourceRevision: Int? = nil
    var isEnabled: Bool { enabled != false }
    var isActiveExample: Bool { approved && isEnabled && !rewrite.isEmpty }
    var tagLabel: String { Self.tagLabels[tag] ?? "语气反馈" }
    static let tagLabels = ["too_preachy": "太说教", "too_long": "太长", "repetitive": "重复", "not_me": "不像我", "good": "挺像我"]
    enum CodingKeys: String, CodingKey {
        case id, peer, tag, rewrite, scope, approved, revision, enabled
        case createdAt = "created_at"
        case contactName = "contact_name", sourceIncoming = "source_incoming", sourceMessages = "source_messages", sourceRevision = "source_revision"
    }
}

struct CicadaSnapshot: Codable, Equatable, Sendable {
    var items: [CicadaCard]
    var feedback: [CicadaFeedback]
    var serverTime: TimeInterval
    var windowSeconds: Int
    var running: Bool
    var snapshotRevision: Int? = nil
    enum CodingKeys: String, CodingKey {
        case items, feedback, running
        case serverTime = "server_time", windowSeconds = "window_seconds", snapshotRevision = "snapshot_revision"
    }
}

struct CicadaDecision: Encodable, Sendable {
    let id: String
    let revision: Int
    let action: String
    var candidateID: String? = nil
    var messages: [String]? = nil
    enum CodingKeys: String, CodingKey { case id, revision, action, messages; case candidateID = "candidate_id" }
}

struct CicadaFeedbackRequest: Encodable, Sendable {
    let id: String
    let revision: Int
    let tag: String
    let rewrite: [String]
    let scope: String
    let approved: Bool
    var enabled: Bool? = nil
    var feedbackRevision: Int? = nil
    enum CodingKeys: String, CodingKey {
        case id, revision, tag, rewrite, scope, approved, enabled
        case feedbackRevision = "feedback_revision"
    }
}

/// Remote countdowns are display only; only the server commits a real message.
@MainActor
final class CicadaModel: ObservableObject {
    @Published private(set) var cards: [CicadaCard] = []
    @Published private(set) var feedback: [CicadaFeedback] = []
    @Published private(set) var isDemo = true
    @Published private(set) var isLocal = false
    @Published private(set) var running = false
    @Published var notice: String?
    @Published private(set) var isBusy = false
    @Published private(set) var busyCardIDs: Set<String> = []
    func isBusy(for id: String) -> Bool { busyCardIDs.contains(id) }
    var pendingCount: Int { cards.filter(\.isPending).count }
    var approvedExampleCount: Int { feedback.filter(\.isActiveExample).count }
    var modeLabel: String { isDemo ? "隔离演示 · 不发送微信消息" : (isLocal ? "真实微信 · 本机发送并核对回执" : "云端候选 · 由服务端发送") }
    var onDemoSend: ((String, [String]) -> Void)?
    var onDemoIncoming: ((String, String) -> Void)?
    var onCloudRunning: ((Bool) -> Void)?

    private let defaults: UserDefaults
    private let now: () -> TimeInterval
    private let automatic: Bool
    private var client: (any CloudServing)?
    private var people: [Person] = []
    private var timer: Task<Void, Never>?
    private var poller: Task<Void, Never>?
    private var session = UUID()
    private var serverOffset: TimeInterval = 0
    private var refreshing = false
    private var latestServerTime: TimeInterval = -.infinity
    private var latestSnapshotRevision: Int?
    private var removedFeedbackAt: [String: TimeInterval] = [:]
    private let storageKey = "cn.zhiliao.public.preview.cicada-demo"

    init(defaults: UserDefaults = .standard, now: @escaping () -> TimeInterval = { Date().timeIntervalSince1970 }, automatic: Bool = true) {
        self.defaults = defaults; self.now = now; self.automatic = automatic
        restore()
    }

    func sync(running: Bool, contacts: [Person]) {
        self.running = running; people = contacts
        guard isDemo else { return }
        let selected = Set(contacts.filter(\.isSelected).map(\.id))
        for index in cards.indices where ["ready", "editing", "paused"].contains(cards[index].state) {
            if !selected.contains(cards[index].peer) {
                cards[index].state = "cancelled"; cards[index].deadline = nil; cards[index].revision += 1
            } else if !running && cards[index].state == "ready" {
                cards[index].state = "paused"; cards[index].deadline = nil; cards[index].revision += 1
            }
        }
        if running { activateQueued() }
        persist(); ensureTimer()
    }

    func useCloud(_ client: any CloudServing, running: Bool, local: Bool = false) {
        persist(); session = UUID(); refreshing = false; timer?.cancel(); timer = nil; poller?.cancel()
        self.client = client; isDemo = false; isLocal = local; self.running = running
        cards = []; feedback = []; serverOffset = 0; latestServerTime = -.infinity; latestSnapshotRevision = nil
        removedFeedbackAt = [:]; notice = nil; isBusy = false; busyCardIDs = []
        guard automatic else { return }
        let epoch = session
        poller = Task { @MainActor [weak self] in
            while !Task.isCancelled {
                guard let self, self.session == epoch, !self.isDemo else { return }
                await self.refresh()
                do { try await Task.sleep(nanoseconds: self.running || self.pendingCount > 0 ? 500_000_000 : 2_000_000_000) }
                catch { return }
            }
        }
    }

    func useDemo() {
        session = UUID(); refreshing = false; poller?.cancel(); poller = nil; timer?.cancel(); timer = nil
        client = nil; isDemo = true; isLocal = false; running = false; isBusy = false; busyCardIDs = []
        latestServerTime = -.infinity; latestSnapshotRevision = nil; removedFeedbackAt = [:]; serverOffset = 0; notice = nil
        restore()
    }

    func resetDemo() {
        guard isDemo else { return }
        timer?.cancel(); timer = nil
        defaults.removeObject(forKey: storageKey)
        cards = []; feedback = []; running = false; notice = "春秋蝉演示已重置"
    }

    func simulate(holdForPractice: Bool = false) {
        guard isDemo else { notice = "云端模式只处理真实来信，不加入演示消息"; return }
        guard running else { notice = "请先开始演示，再添加模拟来信"; return }
        let selected = people.filter(\.isSelected)
        guard !selected.isEmpty else { notice = "请先勾选模拟联系人"; return }
        let occupied = Set(cards.filter { ["ready", "editing", "paused", "submitting"].contains($0.state) }.map(\.peer))
        let recipients = selected.filter { !holdForPractice || !occupied.contains($0.id) }.prefix(2)
        guard !recipients.isEmpty else {
            notice = "已选联系人有待处理回复，可以先处理现有回复"
            return
        }
        for (index, person) in recipients.enumerated() {
            let input = index == 0 ? "这猫把我包当窝了" : "行吧那我回家洗"
            onDemoIncoming?(person.id, input)
            receiveDemo(peer: person.id, name: person.name, incoming: input, holdForPractice: holdForPractice)
        }
        notice = holdForPractice ? nil : "\(recipients.count) 位联系人的候选已分别入队，不操作将默认发送"
    }

    /// Preset generation is deterministic and is never called a DeepSeek result.
    @discardableResult
    func receiveDemo(peer: String, name: String, incoming: String, holdForPractice: Bool = false,
                     isolatedPractice: Bool = false, previousPracticeReply: [String]? = nil) -> CicadaCard? {
        guard isDemo, running || isolatedPractice,
              people.contains(where: { $0.id == peer && $0.isSelected }), !incoming.isEmpty else { return nil }
        let held = holdForPractice || isolatedPractice
        let occupied = cards.contains { $0.peer == peer && $0.isPending }
        guard !held || !occupied else { return nil }
        let candidates = demoCandidates(peer: peer, incoming: incoming)
        let state = held ? "editing" : (occupied ? "paused" : "ready")
        let card = CicadaCard(id: UUID().uuidString, peer: peer, contactName: name, incoming: incoming,
                              candidates: candidates, selectedID: candidates[0].id,
                              state: state, revision: 1,
                              deadline: state == "ready" ? now() + 3 : nil, chosenMessages: [], error: "",
                              isolatedPractice: isolatedPractice ? true : nil,
                              previousPracticeReply: isolatedPractice ? previousPracticeReply.flatMap(ReplyDraft.normalized) : nil)
        cards.append(card)
        if cards.count > 200 {
            let protected = Set(feedback.map(\.id)).union(cards.lazy.filter(\.isSavedForPractice).map(\.id))
            let recent = Set(cards.filter { ["sent", "cancelled", "error"].contains($0.state) }.suffix(100).map(\.id))
            let completed = cards.filter { ["sent", "cancelled", "error"].contains($0.state) && (protected.contains($0.id) || recent.contains($0.id)) }
            let pending = cards.filter { !["sent", "cancelled", "error"].contains($0.state) }
            cards = Array(completed) + pending
        }
        persist(); ensureTimer()
        return card
    }

    func setPracticeSaved(_ id: String, saved: Bool) -> Bool {
        guard isDemo, let index = cards.firstIndex(where: { $0.id == id && $0.state == "sent" }) else { return false }
        guard cards[index].isSavedForPractice != saved else { return true }
        if saved && cards.lazy.filter(\.isSavedForPractice).count >= 100 { return false }
        cards[index].savedPractice = saved ? SavedPractice(addedAt: now()) : nil
        persist()
        return true
    }

    func recordSavedPracticeStart(_ id: String) {
        guard isDemo, let index = cards.firstIndex(where: { $0.id == id && $0.isSavedForPractice }) else { return }
        cards[index].savedPractice?.lastStartedAt = now()
        persist()
    }

    func canSendManually(_ card: CicadaCard) -> Bool {
        card.isActionable && (running || (isDemo && card.state == "editing" && card.isolatedPractice == true))
    }

    func secondsRemaining(for card: CicadaCard) -> Int {
        guard card.state == "ready", let deadline = card.deadline else { return 0 }
        return max(0, Int(ceil(deadline - (now() + (isDemo ? 0 : serverOffset)))))
    }

    func countdownLabel(for card: CicadaCard) -> String {
        guard running else { return "已暂停" }
        let seconds = secondsRemaining(for: card)
        return seconds > 0 ? "\(seconds) 秒后自动提交" : "正在确认进度"
    }

    /// A main-actor commit occurs before callbacks. Choose/timeout cannot duplicate.
    func tick() {
        guard isDemo, running else { return }
        let due = cards.filter { $0.state == "ready" && ($0.deadline ?? .infinity) <= now() }.map(\.id)
        for id in due {
            guard let card = cards.first(where: { $0.id == id }), let candidate = card.candidates.first(where: { $0.id == card.selectedID }) else { continue }
            commitDemo(id: id, messages: candidate.messages)
        }
        persist()
    }

    func choose(cardID: String, candidateID: String, expectedRevision: Int? = nil) async {
        guard let card = current(cardID), canSendManually(card) else { return }
        guard expectedRevision == nil || card.revision == expectedRevision else {
            notice = "这版候选已更新，请先核对现在显示的回复。"
            return
        }
        if isDemo {
            guard let candidate = card.candidates.first(where: { $0.id == candidateID }) else { return }
            if card.state == "ready", (card.deadline ?? 0) <= now() { tick(); notice = "默认回复已经发送，请核对记录"; return }
            if let i = cards.firstIndex(where: { $0.id == cardID }) { cards[i].selectedID = candidateID }
            commitDemo(id: cardID, messages: candidate.messages)
        } else { _ = await decide(card, action: "choose", candidateID: candidateID) }
    }

    func beginEditing(cardID: String) async -> Bool {
        guard let card = current(cardID), card.isActionable else { return false }
        if !isDemo { return await decide(card, action: "hold") }
        guard running else { return false }
        if card.state == "ready", (card.deadline ?? 0) <= now() { tick(); notice = "默认回复已经发送，未进入编辑"; return false }
        guard let i = cards.firstIndex(where: { $0.id == cardID }) else { return false }
        cards[i].state = "editing"; cards[i].deadline = nil; cards[i].revision += 1; persist(); return true
    }

    func submitEdit(cardID: String, messages: [String]) async -> Bool {
        guard let clean = Self.validMessages(messages), let card = current(cardID), card.state == "editing" else {
            notice = "请填写一至三条完整消息，每条不超过 2000 字"; return false
        }
        if !isDemo { return await decide(card, action: "edit", messages: clean) }
        guard canSendManually(card) else { notice = "演示已暂停，编辑稿可以继续保留"; return false }
        commitDemo(id: cardID, messages: clean); return true
    }

    func cancel(cardID: String) async {
        guard let card = current(cardID), ["ready", "editing", "paused"].contains(card.state) else { return }
        if !isDemo { _ = await decide(card, action: "cancel"); return }
        if card.state == "ready", (card.deadline ?? 0) <= now() { tick(); notice = "默认回复已经发送，未取消已发送内容"; return }
        guard let i = cards.firstIndex(where: { $0.id == cardID }) else { return }
        cards[i].state = "cancelled"; cards[i].deadline = nil; cards[i].revision += 1
        activateQueued(); persist()
    }

    func recordFeedback(cardID: String, tag: String, rewrite: [String], scope: String, approved: Bool) async -> Bool {
        let card = current(cardID)
        let existing = feedback.first { $0.id == cardID }
        let sourceRevision: Int?
        if let card, ["sent", "cancelled", "error"].contains(card.state) { sourceRevision = card.revision }
        else if card == nil, isLocal || isDemo { sourceRevision = existing?.sourceRevision }
        else { sourceRevision = nil }
        guard approved, CicadaFeedback.tagLabels[tag] != nil, ["peer", "general"].contains(scope),
              let sourceRevision, sourceRevision > 0, let peer = card?.peer ?? existing?.peer,
              (rewrite.isEmpty || Self.validMessages(rewrite) != nil) else {
            notice = "请核对反馈及一至三条改稿，并明确确认后再保存"; return false
        }
        guard !isBusy(for: cardID) else { return false }
        let clean = rewrite.map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
        if isDemo {
            let original = card.map { source in source.chosenMessages.isEmpty ? (source.candidates.first { $0.id == source.selectedID }?.messages ?? []) : source.chosenMessages }
            let row = CicadaFeedback(id: cardID, peer: peer, tag: tag, rewrite: clean, scope: scope,
                                     approved: true, createdAt: existing?.createdAt ?? now(), revision: (existing?.revision ?? 0) + 1,
                                     enabled: existing?.enabled ?? true, contactName: card?.contactName ?? existing?.contactName,
                                     sourceIncoming: card.map { String($0.incoming.prefix(2000)) } ?? existing?.sourceIncoming,
                                     sourceMessages: original ?? existing?.sourceMessages, sourceRevision: sourceRevision)
            feedback.removeAll { $0.id == row.id }; feedback.append(row); feedback = Array(feedback.suffix(200)); persist()
            notice = rewrite.isEmpty ? "已记录语气问题，未把模型原话当成你的风格" : (row.isEnabled ? "已确认改稿，后续同类演示会参考" : "改稿已保存；这条表达仍处于停用状态"); return true
        }
        guard let client else { return false }
        let epoch = session; beginMutation(cardID)
        defer { if session == epoch { endMutation(cardID) } }
        do {
            let supportsControl = isLocal || existing?.enabled != nil
            let request = CicadaFeedbackRequest(id: cardID, revision: sourceRevision, tag: tag, rewrite: clean, scope: scope, approved: true,
                                               enabled: supportsControl ? (existing?.enabled ?? true) : nil,
                                               feedbackRevision: supportsControl ? (existing?.revision ?? 0) : nil)
            let value = try await client.saveCicadaFeedback(request)
            guard session == epoch else { return false }
            try validateFeedbackAcknowledgement(value, request: request)
            try apply(value, savedFeedbackID: cardID)
            guard feedback.contains(where: { $0.id == cardID && $0.tag == tag && $0.rewrite == clean && $0.scope == scope && $0.approved &&
                (request.enabled == nil || $0.enabled == request.enabled) }) else { throw CloudFailure.server("cicada_feedback_changed") }
            notice = rewrite.isEmpty ? "语气问题已记录" : (request.enabled == false ? "改稿已保存；这条表达仍处于停用状态" : "确认改稿已保存，后续生成会按范围参考"); return true
        } catch { if session == epoch { notice = Self.friendly(error) }; return false }
    }

    func setFeedbackEnabled(id: String, enabled: Bool) async -> Bool {
        guard !isBusy(for: id), let existing = feedback.first(where: { $0.id == id }) else { return false }
        if isDemo {
            guard let index = feedback.firstIndex(where: { $0.id == id }) else { return false }
            feedback[index].enabled = enabled; feedback[index].revision += 1; persist()
            notice = enabled ? "已启用这条表达，后续回复可参考" : "已停用这条表达，内容仍保留"; return true
        }
        // An absent field is an older service, not confirmation that it can
        // apply a toggle. Never turn a no-op legacy response into UI success.
        guard existing.enabled != nil else { notice = "当前服务尚不支持停用表达；可保留内容或撤回这条参考"; return false }
        let card = current(id)
        let revision = card.map { ["sent", "cancelled", "error"].contains($0.state) ? $0.revision : nil } ?? (isLocal ? existing.sourceRevision : nil)
        guard let revision, let client else { notice = "表达来源暂时无法核对，请刷新后重试"; return false }
        let request = CicadaFeedbackRequest(id: id, revision: revision, tag: existing.tag, rewrite: existing.rewrite,
                                           scope: existing.scope, approved: existing.approved, enabled: enabled,
                                           feedbackRevision: existing.revision)
        let epoch = session; beginMutation(id)
        defer { if session == epoch { endMutation(id) } }
        do {
            let value = try await client.saveCicadaFeedback(request)
            guard session == epoch else { return false }
            try validateFeedbackAcknowledgement(value, request: request)
            try apply(value, savedFeedbackID: id)
            guard feedback.first(where: { $0.id == id })?.enabled == enabled else { throw CloudFailure.server("cicada_feedback_changed") }
            notice = enabled ? "已启用这条表达，后续回复可参考" : "已停用这条表达，内容仍保留"; return true
        } catch { if session == epoch { notice = Self.friendly(error) }; return false }
    }

    private func validateFeedbackAcknowledgement(_ value: CicadaSnapshot, request: CicadaFeedbackRequest) throws {
        guard let saved = value.feedback.first(where: { $0.id == request.id }), saved.tag == request.tag,
              saved.rewrite == request.rewrite, saved.scope == request.scope, saved.approved == request.approved,
              request.enabled == nil || saved.enabled == request.enabled,
              request.feedbackRevision == nil || saved.revision > request.feedbackRevision! else { throw CloudFailure.invalidResponse }
    }

    func removeFeedback(id: String) async -> Bool {
        guard !isBusy(for: id) else { return false }
        if isDemo { feedback.removeAll { $0.id == id }; persist(); notice = "已撤回这条语气参考"; return true }
        guard let client else { return false }
        let expectedRevision = feedback.first(where: { $0.id == id })?.revision
        let epoch = session; beginMutation(id)
        defer { if session == epoch { endMutation(id) } }
        do {
            let value = try await client.removeCicadaFeedback(id: id)
            guard session == epoch else { return false }
            guard !value.feedback.contains(where: { $0.id == id }) else { throw CloudFailure.invalidResponse }
            try apply(value)
            if value.snapshotRevision == nil && latestSnapshotRevision == nil {
                if let current = feedback.first(where: { $0.id == id }), current.revision > (expectedRevision ?? 0) {
                    throw CloudFailure.server("cicada_changed")
                }
                // Older cloud services can return identical wall-clock timestamps.
                // A confirmed deletion must survive an earlier in-flight GET.
                removedFeedbackAt[id] = max(latestServerTime, value.serverTime)
                feedback.removeAll { $0.id == id }
            }
            guard !feedback.contains(where: { $0.id == id }) else { throw CloudFailure.server("cicada_changed") }
            notice = "已撤回这条语气参考，后续生成不再使用"; return true
        } catch { if session == epoch { notice = Self.friendly(error) }; return false }
    }

    func refresh() async {
        // A slow decision for one card must not hide another peer's new arrivals.
        guard !isDemo, let client, !refreshing else { return }
        let epoch = session; refreshing = true
        defer { if session == epoch { refreshing = false } }
        do {
            let value = try await client.cicadaSnapshot()
            guard session == epoch else { return }
            try apply(value)
        } catch {
            if session == epoch { notice = Self.friendly(error) }
        }
    }

    private func decide(_ card: CicadaCard, action: String, candidateID: String? = nil, messages: [String]? = nil) async -> Bool {
        guard !isBusy(for: card.id), let client else { return false }
        let epoch = session; beginMutation(card.id)
        defer { if session == epoch { endMutation(card.id) } }
        do {
            let value = try await client.decideCicada(CicadaDecision(id: card.id, revision: card.revision, action: action, candidateID: candidateID, messages: messages))
            guard session == epoch else { return false }
            try apply(value); return action != "hold" || current(card.id)?.state == "editing"
        } catch { if session == epoch { notice = Self.friendly(error) }; return false }
    }

    private func apply(_ value: CicadaSnapshot, savedFeedbackID: String? = nil) throws {
        guard value.windowSeconds == 3, value.serverTime.isFinite,
              value.items.count <= 2200, Set(value.items.map(\.id)).count == value.items.count,
              value.items.allSatisfy({ !$0.id.isEmpty && !$0.peer.isEmpty && $0.revision > 0 &&
                  ["ready", "editing", "submitting", "sent", "cancelled", "error", "paused"].contains($0.state) &&
                  $0.candidates.count <= 3 && $0.candidates.allSatisfy({ Self.validMessages($0.messages) != nil }) &&
                  ($0.deadline == nil || $0.deadline!.isFinite) }),
              value.feedback.count <= 1000, Set(value.feedback.map(\.id)).count == value.feedback.count,
              value.feedback.allSatisfy({ !$0.id.isEmpty && !$0.peer.isEmpty && $0.revision > 0 && $0.createdAt.isFinite &&
                  ($0.sourceRevision == nil || $0.sourceRevision! > 0) && ($0.contactName?.count ?? 0) <= 160 &&
                  ($0.sourceIncoming?.count ?? 0) <= 2000 && ($0.sourceMessages == nil || $0.sourceMessages!.isEmpty || Self.validMessages($0.sourceMessages!) != nil) }),
              value.snapshotRevision == nil || value.snapshotRevision! > 0 else { throw CloudFailure.invalidResponse }
        let newer: Bool
        if let revision = value.snapshotRevision {
            // Native snapshots allocate this sequence while holding the read transaction.
            // Wall clocks, response arrival order and unrelated UI actions are not a revision.
            if let previous = latestSnapshotRevision, revision <= previous { return }
            latestSnapshotRevision = revision
            newer = true
        } else {
            // Never downgrade a sequenced session to an unsequenced delayed response.
            guard latestSnapshotRevision == nil, value.serverTime >= latestServerTime else { return }
            newer = value.serverTime > latestServerTime
        }
        latestServerTime = value.serverTime
        if let savedFeedbackID, value.feedback.contains(where: { $0.id == savedFeedbackID }) {
            removedFeedbackAt.removeValue(forKey: savedFeedbackID)
        }
        let previous = Dictionary(uniqueKeysWithValues: cards.map { ($0.id, $0) })
        // The native store is chronological; the cloud endpoint is newest first.
        let incomingCards = isLocal ? value.items : Array(value.items.reversed())
        let mergedCards = incomingCards.map { incoming in
            if let current = previous[incoming.id], current.revision >= incoming.revision { return current }
            return incoming
        }
        let previousFeedback = Dictionary(uniqueKeysWithValues: feedback.map { ($0.id, $0) })
        let incomingFeedback = (isLocal ? value.feedback : Array(value.feedback.reversed())).filter {
            guard let removedAt = removedFeedbackAt[$0.id] else { return true }
            return value.serverTime > removedAt
        }
        let mergedFeedback = incomingFeedback.map { incoming in
            if let current = previousFeedback[incoming.id], current.revision >= incoming.revision { return current }
            return incoming
        }
        if newer {
            cards = mergedCards; feedback = mergedFeedback
            running = value.running; serverOffset = value.serverTime - now()
            removedFeedbackAt = removedFeedbackAt.filter { $0.value >= value.serverTime }
        } else {
            // Equal legacy timestamps cannot prove that missing rows were removed.
            // Keep newer peers/feedback, while a stopped observation still fails closed.
            let updates = Dictionary(uniqueKeysWithValues: mergedCards.map { ($0.id, $0) })
            cards = cards.map { updates[$0.id] ?? $0 } + mergedCards.filter { previous[$0.id] == nil }
            let feedbackUpdates = Dictionary(uniqueKeysWithValues: mergedFeedback.map { ($0.id, $0) })
            feedback = feedback.map { feedbackUpdates[$0.id] ?? $0 } + mergedFeedback.filter { previousFeedback[$0.id] == nil }
            running = running && value.running
        }
        onCloudRunning?(running)
    }

    private func beginMutation(_ id: String) { busyCardIDs.insert(id); isBusy = true }
    private func endMutation(_ id: String) { busyCardIDs.remove(id); isBusy = !busyCardIDs.isEmpty }

    private func current(_ id: String) -> CicadaCard? { cards.first { $0.id == id } }
    private func commitDemo(id: String, messages: [String]) {
        guard isDemo, let i = cards.firstIndex(where: { $0.id == id }), canSendManually(cards[i]),
              people.contains(where: { $0.id == cards[i].peer && $0.isSelected }) else { return }
        cards[i].state = "sent"; cards[i].chosenMessages = messages; cards[i].deadline = nil; cards[i].revision += 1
        let peer = cards[i].peer; persist(); onDemoSend?(peer, messages); activateQueued(); persist()
    }
    private func activateQueued() {
        guard running else { return }
        var active = Set(cards.filter { ["ready", "editing", "submitting"].contains($0.state) }.map(\.peer))
        let selected = Set(people.filter(\.isSelected).map(\.id))
        for i in cards.indices where cards[i].state == "paused" && selected.contains(cards[i].peer) {
            guard !active.contains(cards[i].peer) else { continue }
            cards[i].state = "ready"; cards[i].deadline = now() + 3; cards[i].revision += 1; active.insert(cards[i].peer)
        }
    }
    private func demoCandidates(peer: String, incoming: String) -> [CicadaCandidate] {
        let topic = Self.topic(incoming)
        func matchesTopic(_ row: CicadaFeedback) -> Bool {
            row.isActiveExample &&
                (row.sourceIncoming ?? current(row.id)?.incoming).map { Self.topic($0) == topic } == true
        }
        let latest = feedback.reversed().first { $0.scope == "peer" && $0.peer == peer && matchesTopic($0) }
            ?? feedback.reversed().first { $0.scope == "general" && matchesTopic($0) }
        var primary: [String]; var alternate: [String]
        if incoming.contains("猫") { primary = ["它还挺会挑地方", "你最后咋拿回来的"]; alternate = ["你这包算被它征用了"] }
        else if incoming.contains("回家洗") { primary = ["哈哈 被我说动了"]; alternate = ["好嘛 那你先回去"] }
        else if incoming.contains("叫") || incoming.contains("名字") { primary = ["我叫阿辰", "叫我小辰就行"]; alternate = ["小辰", "大名阿辰"] }
        else { primary = ["在呢 你说", "我听着"]; alternate = ["刚看到", "你想聊啥"] }
        if let latest { primary = latest.rewrite }
        return [CicadaCandidate(id: "c1", messages: primary), CicadaCandidate(id: "c2", messages: alternate)]
    }
    private static func topic(_ text: String) -> String {
        if text.contains("猫") { return "cat" }; if text.contains("回家洗") { return "wash" }
        if text.contains("叫") || text.contains("名字") { return "name" }; return text
    }
    private static func validMessages(_ rows: [String]) -> [String]? {
        ReplyDraft.normalized(rows)
    }
    private func ensureTimer() {
        guard automatic, isDemo, running, timer == nil else { return }
        let epoch = session
        timer = Task { @MainActor [weak self] in
            while !Task.isCancelled {
                do { try await Task.sleep(nanoseconds: 100_000_000) } catch { return }
                guard let self, self.session == epoch, self.isDemo, self.running else { break }; self.tick()
            }
            if let self, self.session == epoch { self.timer = nil }
        }
    }
    private struct Stored: Codable { var cards: [CicadaCard]; var feedback: [CicadaFeedback] }
    private func persist() {
        guard isDemo, let data = try? JSONEncoder().encode(Stored(cards: cards, feedback: feedback)) else { return }
        defaults.set(data, forKey: storageKey)
    }
    private func restore() {
        cards = []; feedback = []
        guard let data = defaults.data(forKey: storageKey), let saved = try? JSONDecoder().decode(Stored.self, from: data) else { return }
        feedback = Array(saved.feedback.suffix(200))
        let protected = Set(feedback.map(\.id)).union(saved.cards.lazy.filter(\.isSavedForPractice).map(\.id))
        let recent = Set(saved.cards.suffix(200).map(\.id))
        cards = saved.cards.filter { protected.contains($0.id) || recent.contains($0.id) }
        for i in cards.indices where !["sent", "cancelled", "error", "editing"].contains(cards[i].state) { cards[i].state = "cancelled"; cards[i].deadline = nil; cards[i].revision += 1 }
        running = false
    }
    private static func friendly(_ error: Error) -> String {
        if error as? CloudFailure == .server("not_found") { return "当前服务还没有春秋蝉接口，请连接 R12 服务；未发送任何候选" }
        return (error as? CloudFailure)?.errorDescription ?? "这次操作未确认成功，请刷新后核对，编辑稿仍可保留"
    }
}
