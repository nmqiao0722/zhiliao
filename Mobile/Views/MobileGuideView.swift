import SwiftUI

/// A root cover, rather than a third modal presenter. Reply and feedback sheets
/// can take priority without dismissing this guide or touching their drafts.
struct MobileGuideView: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var guide: FirstRunGuide
    let onDemo: () -> Void
    let onSetup: () -> Void
    let onFinish: () -> Void

    private var title: String {
        switch guide.stepIndex {
        case 0: "先轻松试一试"
        case 1: "回复由你决定"
        default: "慢慢调成你的语气"
        }
    }
    private var detail: String {
        switch guide.stepIndex {
        case 0: "先用虚构来信熟悉操作。演示不需要账号，也不会发送微信消息。"
        case 1: "只回复你勾选的个人联系人。倒计时结束会提交默认候选；接手可暂停本条，也可以换一句或取消。"
        default: model.isDemo
            ? "到设置里修改提示词，把认可的表达放进成长页。真实收发需要另外连接自己的服务。"
            : "随时到设置里修改提示词，在成长页管理自己认可的表达。"
        }
    }
    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Text("新手指引").font(.headline).accessibilityAddTraits(.isHeader)
                Spacer(minLength: 16)
                Button { guide.complete() } label: {
                    Text("跳过").font(.subheadline).foregroundStyle(MobileTheme.gold)
                        .frame(minWidth: 44, minHeight: 44).contentShape(Rectangle())
                }.buttonStyle(.plain).accessibilityIdentifier("guide-skip")
            }
            .padding(.horizontal, 26).padding(.vertical, 8)
            .frame(maxWidth: 520).frame(maxWidth: .infinity)
            ScrollView {
                VStack(alignment: .leading, spacing: 28) {
                    HStack(spacing: 7) {
                        ForEach(0..<guide.stepCount, id: \.self) { step in
                            Capsule().fill(step == guide.stepIndex ? MobileTheme.gold : MobileTheme.gold.opacity(0.18))
                                .frame(width: 26, height: 4)
                                .accessibilityHidden(true)
                        }
                        Spacer()
                        Text("\(guide.stepIndex + 1) / \(guide.stepCount)")
                            .font(.caption).foregroundStyle(MobileTheme.muted)
                            .accessibilityIdentifier("guide-step")
                    }
                    Group {
                        if guide.stepIndex == 0 {
                            Image("CicadaPet").resizable().scaledToFit().frame(width: 112, height: 100)
                        } else {
                            Image(systemName: guide.stepIndex == 1 ? "text.bubble" : "slider.horizontal.3")
                                .font(.system(size: 46, weight: .light)).foregroundStyle(MobileTheme.gold)
                                .frame(width: 100, height: 100)
                        }
                    }.accessibilityHidden(true).frame(maxWidth: .infinity).padding(.top, 12)
                    VStack(alignment: .leading, spacing: 14) {
                        Text(title).font(.title2.weight(.semibold)).accessibilityAddTraits(.isHeader)
                            .accessibilityIdentifier("guide-title")
                        Text(detail).font(.body).foregroundStyle(MobileTheme.muted)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    VStack(spacing: 12) {
                        if guide.stepIndex < guide.stepCount - 1 {
                            Button { guide.next() } label: {
                                Text("继续").font(.headline).frame(maxWidth: .infinity, minHeight: 44)
                            }.buttonStyle(.borderedProminent).foregroundStyle(.black)
                                .accessibilityIdentifier("guide-next")
                        } else {
                            if model.isDemo {
                                Button(action: onDemo) {
                                    Label("体验演示", systemImage: "sparkles")
                                        .font(.headline).frame(maxWidth: .infinity, minHeight: 44)
                                }.buttonStyle(.borderedProminent).foregroundStyle(.black)
                                    .disabled(model.isBusy)
                                    .accessibilityIdentifier("guide-demo")
                            } else {
                                Button(action: onFinish) {
                                    Text("回到工作台").font(.headline).frame(maxWidth: .infinity, minHeight: 44)
                                }.buttonStyle(.borderedProminent).foregroundStyle(.black)
                                    .accessibilityIdentifier("guide-finish")
                            }
                            Button(action: onSetup) {
                                Text("前往设置").frame(maxWidth: .infinity, minHeight: 44)
                            }.buttonStyle(.bordered).accessibilityIdentifier("guide-setup")
                        }
                        if guide.stepIndex > 0 {
                            Button("上一步") { guide.previous() }
                                .font(.subheadline).frame(minHeight: 44)
                                .accessibilityIdentifier("guide-back")
                        }
                    }
                }.padding(26).frame(maxWidth: 520).frame(maxWidth: .infinity)
            }
            .background(MobileTheme.background)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
        .tint(MobileTheme.gold).background(MobileTheme.background.ignoresSafeArea())
        .preferredColorScheme(.dark)
    }
}
