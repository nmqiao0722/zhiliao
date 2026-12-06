import Foundation
import Combine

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
