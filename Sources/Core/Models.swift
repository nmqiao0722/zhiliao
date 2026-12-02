import Foundation

enum AppSection: String, CaseIterable, Identifiable, Codable {
    case chats, contacts, studio, settings

    var title: String {
        switch self {
        case .chats: return "聊天"
        case .contacts: return "联系人"
        case .studio: return "智了"
        case .settings: return "我的"
        }
    }

    var symbol: String {
        switch self {
        case .chats: return "bubble.left.and.bubble.right.fill"
        case .contacts: return "person.2.fill"
        case .studio: return "sparkles"
        case .settings: return "gearshape.fill"
        }
    }

    var id: String { rawValue }
}

struct Person: Identifiable, Hashable, Codable {
    var id: String
    var name: String
    var tagline: String
    var tintIndex: Int
    var isSelected: Bool
    var note: String
    var isPinned: Bool

    var initials: String { String(name.prefix(1)) }
}

struct ChatMessage: Identifiable, Codable, Equatable {
    var id: UUID = UUID()
    var contactID: String
    var text: String
    var isOutgoing: Bool
    var date: Date = Date()
    var isSample: Bool = false
}
