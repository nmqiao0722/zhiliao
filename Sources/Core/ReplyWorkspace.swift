import Foundation
import Combine

struct ReplyDraft {
    let messages: [String]
    let issue: String?

    init(text: String) {
        messages = text.components(separatedBy: .newlines)
            .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
            .filter { !$0.isEmpty }
        issue = Self.validationIssue(messages)
    }

    static func normalized(_ messages: [String]) -> [String]? {
        let trimmed = messages.map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
        return validationIssue(trimmed) == nil ? trimmed : nil
    }

    private static func validationIssue(_ messages: [String]) -> String? {
        guard !messages.isEmpty else { return "先写一句想回复的话。" }
        guard messages.count <= 3 else { return "最多发送三条，请合并多余的行。" }
        guard messages.allSatisfy({ !$0.isEmpty }) else { return "每条消息都需要有内容。" }
        guard messages.allSatisfy({ $0.unicodeScalars.count <= 2000 }) else {
            return "有一条消息超过 2000 字，请缩短后再发送。"
        }
        guard messages.allSatisfy({
            !$0.unicodeScalars.contains(where: { $0.value < 32 && ![9, 10].contains($0.value) })
        }) else { return "内容含有不可发送的控制字符，请重新输入该行。" }
        guard Set(messages).count == messages.count else { return "有重复的消息，请删掉重复行。" }
        return nil
    }
}

struct ReplyRecord: Equatable {
    let title: String
    let text: String
}

/// Main window and floating panel share one composer. Only synthetic demo drafts
/// survive a restart; drafts from a live connection remain in that session.
@MainActor
final class ReplyWorkspace: ObservableObject {
    static let storageKey = "cn.zhiliao.public.preview.reply-drafts.v1"
    @Published var editingID: String?
    @Published var editText = ""
    @Published var editDrafts: [String: String] = [:] {
        didSet { saveDemoDrafts(previous: oldValue) }
    }
    @Published private(set) var candidateRestoreHistory: [String: [String]] = [:]
    @Published var feedbackID: String?
    @Published var rewrite = ""
    @Published var tag = "not_me"
    @Published var general = false
    @Published var approved = false
    @Published private(set) var feedbackRevision: Int?
    @Published private(set) var feedbackSourceRevision: Int?
    private(set) var feedbackEditingSession = UUID()

    private let defaults: UserDefaults
    private var isDemo = true
    private var restoring = false
    private var order: [String] = []
    private var editingRequest = UUID()
    private struct Draft: Codable {
        let id: String
        let text: String
        var history: [String]? = nil
    }

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        restoreDemoDrafts()
    }

    func beginEditingRequest() -> UUID {
        editingRequest = UUID()
        return editingRequest
    }

    func ownsEditingRequest(_ request: UUID) -> Bool { editingRequest == request }

    func cancelPendingEditingRequest() { editingRequest = UUID() }

    func useDemo(_ enabled: Bool) {
        guard enabled != isDemo else { return }
        restoring = true
        clearComposer()
        isDemo = enabled
        order = []
        restoring = false
        if enabled { restoreDemoDrafts() }
    }

    /// Only the original held card can stay editable. A failed or cancelled
    /// submission can keep the draft for readback until its record disappears.
    func reconcile(cards: [CicadaCard], feedback: [CicadaFeedback] = []) {
        let editing = Set(cards.filter { $0.state == "editing" }.map(\.id))
        let retaining = Set(cards.filter { ["editing", "submitting", "cancelled", "error"].contains($0.state) }.map(\.id))
        candidateRestoreHistory = candidateRestoreHistory.filter { editing.contains($0.key) }
        let retained = editDrafts.filter { retaining.contains($0.key) }
        if retained != editDrafts { editDrafts = retained }
        if let id = editingID, !editing.contains(id) {
            editingID = nil; editText = ""
        }
        if let id = feedbackID, !cards.contains(where: { $0.id == id }), !feedback.contains(where: { $0.id == id }) {
            clearFeedback()
        }
    }

    func record(for card: CicadaCard) -> ReplyRecord? {
        let submitted = card.chosenMessages.joined(separator: "\n")
        switch card.state {
        case "sent":
            return submitted.isEmpty ? nil : ReplyRecord(title: "已提交内容", text: submitted)
        case "cancelled", "error":
            if let draft = editDrafts[card.id], !draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                return ReplyRecord(title: "保留的改稿", text: draft)
            }
            return submitted.isEmpty ? nil : ReplyRecord(title: "原提交内容", text: submitted)
        default:
            return nil
        }
    }

    func openFeedback(id: String, cards: [CicadaCard], feedback: [CicadaFeedback]) {
        guard feedbackID != id else { return }
        let previous = feedback.first { $0.id == id }
        feedbackID = id; rewrite = previous?.rewrite.joined(separator: "\n") ?? ""
        tag = previous?.tag ?? "not_me"; general = previous?.scope == "general"; approved = false
        rebaseFeedback(cards: cards, feedback: feedback)
    }

    func rebaseFeedback(cards: [CicadaCard], feedback: [CicadaFeedback]) {
        guard let id = feedbackID else { return }
        feedbackEditingSession = UUID()
        let previous = feedback.first { $0.id == id }
        feedbackRevision = previous?.revision
        feedbackSourceRevision = cards.first { $0.id == id }?.revision ?? previous?.sourceRevision
        approved = false
    }

    func clearFeedback() {
        feedbackEditingSession = UUID()
        feedbackID = nil; rewrite = ""; tag = "not_me"; general = false; approved = false
        feedbackRevision = nil; feedbackSourceRevision = nil
    }

    /// Restoring a candidate never submits it. Keep the current text first so a
    /// comparison cannot destroy the user's work, even after a demo restart.
    @discardableResult
    func restoreCandidate(cardID: String, messages: [String]) -> Bool {
        guard editingID == cardID, (1...3).contains(messages.count),
              messages.allSatisfy({ !$0.isEmpty && $0.count <= 2000 && !$0.contains("\0") }) else { return false }
        let replacement = messages.joined(separator: "\n")
        guard replacement != editText else { return true }
        if !editText.isEmpty && editText.utf8.count <= 32_768 && !editText.contains("\0") {
            var history = candidateRestoreHistory[cardID] ?? []
            if history.last != editText { history.append(editText) }
            candidateRestoreHistory[cardID] = Array(history.suffix(5))
        }
        editText = replacement
        editDrafts[cardID] = replacement
        return true
    }

    func canUndoCandidateRestore(cardID: String) -> Bool {
        editingID == cardID && !(candidateRestoreHistory[cardID] ?? []).isEmpty
    }

    @discardableResult
    func undoCandidateRestore(cardID: String) -> Bool {
        guard editingID == cardID, var history = candidateRestoreHistory[cardID], let previous = history.popLast() else { return false }
        candidateRestoreHistory[cardID] = history
        editText = previous
        editDrafts[cardID] = previous
        return true
    }

    func clearSession() {
        clearComposer()
        if isDemo { defaults.removeObject(forKey: Self.storageKey) }
        order = []
    }

    private func clearComposer() {
        cancelPendingEditingRequest()
        editingID = nil; editText = ""; candidateRestoreHistory = [:]; editDrafts = [:]
        clearFeedback()
    }

    private static func valid(_ draft: Draft) -> Bool {
        !draft.id.isEmpty && draft.id.utf8.count <= 256 && draft.text.utf8.count <= 32_768 &&
        !draft.id.contains("\0") && !draft.text.contains("\0") &&
        (draft.history ?? []).count <= 5 && (draft.history ?? []).allSatisfy { $0.utf8.count <= 32_768 && !$0.contains("\0") }
    }

    private func saveDemoDrafts(previous: [String: String]) {
        guard isDemo, !restoring else { return }
        order.removeAll { editDrafts[$0] == nil }
        for id in editDrafts.keys.sorted() where previous[id] != editDrafts[id] {
            order.removeAll { $0 == id }; order.append(id)
        }
        var budget = 1_048_576
        var drafts: [Draft] = []
        for id in order.reversed() {
            guard let text = editDrafts[id] else { continue }
            var draft = Draft(id: id, text: text)
            guard Self.valid(draft), drafts.count < 100,
                  budget >= id.utf8.count + text.utf8.count else { continue }
            budget -= id.utf8.count + text.utf8.count
            var retained: [String] = []
            for previous in (candidateRestoreHistory[id] ?? []).suffix(5).reversed() {
                guard previous.utf8.count <= 32_768, !previous.contains("\0"), budget >= previous.utf8.count else { continue }
                retained.append(previous); budget -= previous.utf8.count
            }
            draft.history = Array(retained.reversed())
            drafts.append(draft)
        }
        if let data = try? JSONEncoder().encode(drafts.reversed().map { $0 }) {
            defaults.set(data, forKey: Self.storageKey)
        }
    }

    private func restoreDemoDrafts() {
        guard let data = defaults.data(forKey: Self.storageKey), data.count <= 2_097_152,
              let drafts = try? JSONDecoder().decode([Draft].self, from: data),
              drafts.count <= 100, drafts.allSatisfy(Self.valid),
              Set(drafts.map(\.id)).count == drafts.count else { return }
        restoring = true
        order = drafts.map(\.id)
        editDrafts = Dictionary(uniqueKeysWithValues: drafts.map { ($0.id, $0.text) })
        candidateRestoreHistory = Dictionary(uniqueKeysWithValues: drafts.map { ($0.id, $0.history ?? []) })
        restoring = false
    }
}
