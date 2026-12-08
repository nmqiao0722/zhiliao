import Foundation

enum ExpressionLibraryScope: Hashable {
    case all, general, peer(String)
}

enum ExpressionLibraryStatus: String, CaseIterable, Identifiable {
    case all, active, disabled, notes
    var id: String { rawValue }
    var title: String {
        switch self {
        case .all: return "全部"
        case .active: return "参考中"
        case .disabled: return "已停用"
        case .notes: return "仅反馈"
        }
    }
}

/// A contact filter shows both that person's examples and explicitly approved
/// general examples. Merely tagging a problem never becomes a style example.
enum ExpressionLibrary {
    static func rows(feedback: [CicadaFeedback], scope: ExpressionLibraryScope = .all,
                     status: ExpressionLibraryStatus = .all, search: String = "") -> [CicadaFeedback] {
        let query = search.trimmingCharacters(in: .whitespacesAndNewlines)
        return feedback.filter { row in
            switch scope {
            case .all: break
            case .general: guard row.scope == "general" else { return false }
            case .peer(let id): guard row.scope == "general" || row.peer == id else { return false }
            }
            switch status {
            case .all: break
            case .active: guard row.isActiveExample else { return false }
            case .disabled: guard row.approved && !row.isEnabled && !row.rewrite.isEmpty else { return false }
            case .notes: guard row.rewrite.isEmpty else { return false }
            }
            guard !query.isEmpty else { return true }
            let searchable = [row.contactName ?? "", row.sourceIncoming ?? "", row.tagLabel]
                + row.rewrite + (row.sourceMessages ?? [])
            return searchable.contains { $0.localizedCaseInsensitiveContains(query) }
        }.sorted {
            $0.createdAt == $1.createdAt ? $0.id < $1.id : $0.createdAt > $1.createdAt
        }
    }
}
