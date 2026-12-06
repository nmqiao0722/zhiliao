import Foundation
import Combine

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
    @Published var feedbackID: String?
    @Published var rewrite = ""
    @Published var tag = "not_me"
    @Published var general = false
    @Published var approved = false

    private let defaults: UserDefaults
    private var isDemo = true
    private var restoring = false
    private var order: [String] = []
    private struct Draft: Codable { let id: String; let text: String }

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        restoreDemoDrafts()
    }

    func useDemo(_ enabled: Bool) {
        guard enabled != isDemo else { return }
        restoring = true
        clearComposer()
        isDemo = enabled
        order = []
        restoring = false
        if enabled { restoreDemoDrafts() }
    }

    /// A terminal card must never reopen with an old editable draft. A live
    /// account switch calls useDemo before a new set of cards is displayed.
    func reconcile(cards: [CicadaCard]) {
        let editing = Set(cards.filter { $0.state == "editing" }.map(\.id))
        let retained = editDrafts.filter { editing.contains($0.key) }
        if retained != editDrafts { editDrafts = retained }
        if let id = editingID, !editing.contains(id) {
            editingID = nil; editText = ""
        }
        if let id = feedbackID, !cards.contains(where: { $0.id == id }) {
            feedbackID = nil; rewrite = ""; approved = false
        }
    }

    func clearSession() {
        clearComposer()
        if isDemo { defaults.removeObject(forKey: Self.storageKey) }
        order = []
    }

    private func clearComposer() {
        editingID = nil; editText = ""; editDrafts = [:]
        feedbackID = nil; rewrite = ""; tag = "not_me"; general = false; approved = false
    }

    private static func valid(_ draft: Draft) -> Bool {
        !draft.id.isEmpty && draft.id.utf8.count <= 256 && draft.text.utf8.count <= 32_768 &&
        !draft.id.contains("\0") && !draft.text.contains("\0")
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
            let draft = Draft(id: id, text: text)
            guard Self.valid(draft), drafts.count < 100,
                  budget >= id.utf8.count + text.utf8.count else { continue }
            drafts.append(draft); budget -= id.utf8.count + text.utf8.count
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
        restoring = false
    }
}
