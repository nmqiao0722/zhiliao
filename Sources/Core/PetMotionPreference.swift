import Foundation

/// The same preference can be read by desktop settings and the pet without
/// changing whether the companion itself is visible.
public enum PetMotionPreference: String, Sendable {
    case natural
    case quiet

    public static let storageKey = "cn.zhiliao.public.preview.pet-motion"

    public static func read(from defaults: UserDefaults) -> Self {
        defaults.string(forKey: storageKey).flatMap(Self.init(rawValue:)) ?? .natural
    }
}
