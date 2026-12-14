import Foundation

enum ReplyQueueScope: String, CaseIterable, Identifiable {
    case pending, history, failed, practice
    var id: String { rawValue }
    var title: String {
        switch self {
        case .pending: return "待处理"
        case .history: return "历史"
        case .failed: return "失败"
        case .practice: return "练习清单"
        }
    }

    static func available(inDemo: Bool) -> [Self] {
        inDemo ? allCases : allCases.filter { $0 != .practice }
    }
}

enum ReplyQueue {
    static func rows(cards: [CicadaCard], scope: ReplyQueueScope, search: String = "",
                     peer: String? = nil, editDrafts: [String: String] = [:]) -> [CicadaCard] {
        let query = search.trimmingCharacters(in: .whitespacesAndNewlines)
        let source = scope == .pending ? cards : Array(cards.reversed())
        let rows = source.filter { card in
            if let peer, peer != card.peer { return false }
            switch scope {
            case .pending: guard card.isPending else { return false }
            case .history: guard ["sent", "cancelled", "error"].contains(card.state) else { return false }
            case .failed: guard card.state == "error" else { return false }
            case .practice: guard card.isSavedForPractice else { return false }
            }
            if query.isEmpty { return true }
            if ["cancelled", "error"].contains(card.state),
               editDrafts[card.id]?.localizedCaseInsensitiveContains(query) == true { return true }
            return ([card.contactName, card.incoming] + card.chosenMessages)
                .contains { $0.localizedCaseInsensitiveContains(query) }
        }
        if scope == .practice {
            return rows.sorted { ($0.savedPractice?.addedAt ?? 0) > ($1.savedPractice?.addedAt ?? 0) }
        }
        guard scope == .pending else { return rows }
        return rows.sorted { first, second in
            let firstRank = pendingRank(first)
            let secondRank = pendingRank(second)
            if firstRank != secondRank { return firstRank < secondRank }
            return first.state == "ready" && (first.deadline ?? .infinity) < (second.deadline ?? .infinity)
        }
    }

    private static func pendingRank(_ card: CicadaCard) -> Int {
        switch card.state {
        case "ready": return 0
        case "editing": return 1
        case "submitting": return 2
        default: return 3
        }
    }
}
