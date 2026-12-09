import SwiftUI

enum MobileTheme {
    static let gold = Color(red: 0.88, green: 0.73, blue: 0.44)
    static let background = Color(red: 0.035, green: 0.037, blue: 0.035)
    static let surface = Color(red: 0.075, green: 0.077, blue: 0.069)
    static let muted = Color(red: 0.64, green: 0.65, blue: 0.60)
}

extension View {
    func mobileSurface() -> some View {
        padding(18).background(MobileTheme.surface, in: RoundedRectangle(cornerRadius: 22))
            .overlay(RoundedRectangle(cornerRadius: 22).stroke(MobileTheme.gold.opacity(0.12), lineWidth: 1).allowsHitTesting(false))
    }
    func mobilePage() -> some View {
        frame(maxWidth: 900).frame(maxWidth: .infinity)
            .background(MobileTheme.background)
    }
}

struct MobileAvatar: View {
    let person: Person
    var body: some View {
        Text(person.initials).font(.headline).foregroundStyle(MobileTheme.gold)
            .frame(width: 46, height: 46)
            .background(MobileTheme.gold.opacity(0.10), in: RoundedRectangle(cornerRadius: 16))
            .accessibilityHidden(true)
    }
}

struct MobilePetView: View {
    @EnvironmentObject private var cicada: CicadaModel
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @AppStorage("mobile.v041.quiet-motion") private var quietMotion = false
    var size: CGFloat = 156
    var body: some View {
        TimelineView(.animation(minimumInterval: reduceMotion ? 1 : 1 / 12, paused: reduceMotion || quietMotion || ProcessInfo.processInfo.arguments.contains("--ui-testing"))) { context in
            let phase = context.date.timeIntervalSinceReferenceDate
            Image("CicadaPet").resizable().scaledToFit()
                .frame(width: size, height: size)
                .offset(y: reduceMotion || quietMotion ? 0 : sin(phase * 1.6) * 3)
                .shadow(color: MobileTheme.gold.opacity(cicada.pendingCount > 0 ? 0.25 : 0.08), radius: 18)
        }
        .accessibilityLabel("智了")
        .accessibilityValue(cicada.pendingCount > 0 ? "有待处理回复" : "安静陪伴")
    }
}
