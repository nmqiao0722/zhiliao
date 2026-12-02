import Foundation
import Combine

/// One composer is shared by the main window and the floating reply panel.
@MainActor
final class ReplyWorkspace: ObservableObject {
    @Published var editingID: String?
    @Published var editText = ""
    @Published var editDrafts: [String: String] = [:]
    @Published var feedbackID: String?
    @Published var rewrite = ""
    @Published var tag = "not_me"
    @Published var general = false
    @Published var approved = false

    func clearSession() {
        editingID = nil; editText = ""; editDrafts = [:]
        feedbackID = nil; rewrite = ""; tag = "not_me"; general = false; approved = false
    }
}

@MainActor
final class PetPresence: ObservableObject {
    @Published var enabled: Bool {
        didSet {
            defaults.set(enabled, forKey: Self.key)
            if oldValue != enabled { onChange?(enabled) }
        }
    }
    var onChange: ((Bool) -> Void)?
    private let defaults: UserDefaults
    private static let key = "cn.zhiliao.public.preview.pet-enabled"

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        enabled = defaults.object(forKey: Self.key) as? Bool ?? true
    }
}
