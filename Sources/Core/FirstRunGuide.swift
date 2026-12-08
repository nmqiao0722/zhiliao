import Foundation
import Combine

/// Presentation preferences only. Opening or completing this guide never starts
/// a reply worker, changes a connection or reads an account credential.
@MainActor
final class FirstRunGuide: ObservableObject {
    static let completionKey = AppModel.storagePrefix + "first-run-guide.completed.v1"

    @Published private(set) var isPresented: Bool
    @Published private(set) var stepIndex = 0
    let stepCount = 3
    private let defaults: UserDefaults

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        isPresented = !defaults.bool(forKey: Self.completionKey)
    }

    func next() { stepIndex = min(stepIndex + 1, stepCount - 1) }
    func previous() { stepIndex = max(stepIndex - 1, 0) }

    func complete() {
        defaults.set(true, forKey: Self.completionKey)
        isPresented = false
    }

    func restart() {
        stepIndex = 0
        isPresented = true
    }
}
