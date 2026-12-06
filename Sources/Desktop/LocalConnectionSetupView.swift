import SwiftUI

struct LocalConnectionSetupView: View {
    @ObservedObject var app: AppModel
    let showDemo: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Label(app.localReadiness.title,
                  systemImage: app.localReadiness.canConnect ? "checkmark.circle" : "sparkles")
                .font(.subheadline.weight(.semibold)).foregroundStyle(PetTheme.gold)
                .accessibilityIdentifier("local-readiness-summary")
            Text(app.localReadiness.detail).font(.caption).foregroundStyle(PetTheme.muted)
                .fixedSize(horizontal: false, vertical: true)
            ForEach(app.localReadiness.checks) { check in
                HStack(alignment: .top, spacing: 9) {
                    Image(systemName: check.isReady ? "checkmark.circle.fill" : "minus.circle")
                        .foregroundStyle(check.isReady ? Color.green : PetTheme.muted)
                    VStack(alignment: .leading, spacing: 3) {
                        Text(check.title).font(.caption.weight(.medium))
                        Text(check.detail).font(.caption2).foregroundStyle(PetTheme.muted)
                    }
                }.accessibilityElement(children: .combine)
                    .accessibilityIdentifier("local-check-\(check.id)")
            }
            HStack(spacing: 16) {
                Button("重新检查组件") { app.refreshLocalReadiness() }
                    .disabled(app.isBusy).accessibilityIdentifier("local-check-again")
                if app.localReadiness.canConnect {
                    Button(app.isBusy ? "正在连接…" : "连接本机微信") { Task { await app.connectLocal() } }
                        .disabled(app.isBusy).accessibilityIdentifier("local-connect")
                }
            }.font(.caption.weight(.medium)).foregroundStyle(PetTheme.gold)
            Button(app.localConnectionAttempted ? "返回离线演示" : "体验两人来信") {
                if app.localConnectionAttempted { app.returnToDemo() }
                app.startPairDemo()
                showDemo()
            }.disabled(app.isBusy && !app.localConnectionAttempted)
                .font(.subheadline.weight(.medium)).foregroundStyle(PetTheme.gold)
                .accessibilityIdentifier("local-return-demo")
            Link("查看接入开发说明", destination: URL(string: "https://github.com/nmqiao0722/zhiliao/blob/main/docs/development.md")!)
                .font(.caption).foregroundStyle(PetTheme.gold)
        }.padding(12).frame(maxWidth: .infinity, alignment: .leading)
            .background(PetTheme.gold.opacity(0.045), in: RoundedRectangle(cornerRadius: 12))
    }
}
