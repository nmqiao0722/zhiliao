import Foundation

enum ReplyQueueScope: String, CaseIterable, Identifiable {
    case pending, history, failed
    var id: String { rawValue }
    var title: String {
        switch self {
        case .pending: return "待处理"
        case .history: return "历史"
        case .failed: return "失败"
        }
    }
}

enum ReplyQueue {
    static func rows(cards: [CicadaCard], scope: ReplyQueueScope, search: String = "",
                     peer: String? = nil) -> [CicadaCard] {
        let query = search.trimmingCharacters(in: .whitespacesAndNewlines)
        let source = scope == .pending ? cards : Array(cards.reversed())
        return source.filter { card in
            if let peer, peer != card.peer { return false }
            switch scope {
            case .pending: guard card.isPending else { return false }
            case .history: guard ["sent", "cancelled", "error"].contains(card.state) else { return false }
            case .failed: guard card.state == "error" else { return false }
            }
            if query.isEmpty { return true }
            return ([card.contactName, card.incoming] + card.chosenMessages)
                .contains { $0.localizedCaseInsensitiveContains(query) }
        }
    }
}
