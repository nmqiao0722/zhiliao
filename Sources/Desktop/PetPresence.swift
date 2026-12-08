import Foundation
import Combine

extension Notification.Name {
    static let zhiliaoFindPet = Notification.Name("cn.zhiliao.public.preview.find-pet")
}

@MainActor
final class PetPresence: ObservableObject {
    @Published var enabled: Bool {
        didSet {
            defaults.set(enabled, forKey: Self.key)
            if oldValue != enabled { onChange?(enabled) }
        }
    }
    @Published var quietMotion: Bool {
        didSet {
            defaults.set((quietMotion ? PetMotionPreference.quiet : .natural).rawValue,
                         forKey: PetMotionPreference.storageKey)
        }
    }
    var onChange: ((Bool) -> Void)?
    private let defaults: UserDefaults
    private static let key = "cn.zhiliao.public.preview.pet-enabled"

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        enabled = defaults.object(forKey: Self.key) as? Bool ?? true
        quietMotion = PetMotionPreference.read(from: defaults) == .quiet
    }

    /// Shared entry point for settings, the menu bar and future shortcuts.
    func findPet() {
        enabled = true
        NotificationCenter.default.post(name: .zhiliaoFindPet, object: self)
    }
}
