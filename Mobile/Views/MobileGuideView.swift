import SwiftUI

/// Presented in place of the navigation shell. Reply and feedback sheets
/// retain priority, and draft state stays in the shared models.
struct MobileGuideView: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var guide: FirstRunGuide
    let onDemo: () -> Void
    let onSetup: () -> Void
    let onFinish: () -> Void

    private var title: String {
        switch guide.step {
        case .welcome: "先体验 不必先连接"
        case .contacts: "选谁 就只回复谁"
        case .reply: "接手 换句 或取消"
        case .setup: model.isDemo ? "开始练习或连接服务" : "连接与运行"
        }
    }
    private var symbol: String {
        switch guide.step {
        case .welcome: "sparkles"
        case .contacts: "person.crop.circle.badge.checkmark"
        case .reply: "text.bubble"
        case .setup: "slider.horizontal.3"
        }
    }
    private var instructions: [String] {
        switch guide.step {
        case .welcome:
            model.isDemo
                ? ["看完这 4 步，在最后点「开始练习」。",
                   "会进入「待回复」，看到已选演示联系人的虚构来信。"]
                : ["看完这 4 步，在最后点「回到工作台」。",
                   "打开「待回复」，查看已连接服务提供的新候选。"]
        case .contacts:
            ["点底部「会话」，iPad 点左侧「会话」。",
             "开启想参与回复的联系人开关。",
             "回到「智了」，从「联系人」一行核对已选人数。"]
        case .reply:
            ["打开「待回复」，查看来信和候选。",
             "练习卡点「继续编辑」，改好后点右上「确认回复」。普通卡先点「接手编辑」。",
             "想立即采用哪一句，就点它旁边的发送按钮。不想回就点「取消本条」。"]
        case .setup:
            ["没有服务地址时，点「开始练习」即可练一条虚构回复。",
             "已有服务时，打开「设置 → 远程服务」。填服务地址和控制令牌，再点「连接服务」。",
             "看到「已连接远程服务」后，选好联系人，再从首页启动自动回复。"]
        }
    }
    private var expected: String {
        switch guide.step {
        case .welcome:
            model.isDemo
                ? "新练习卡会等你手动操作，不会自动提交，也不会发到微信。没有服务地址也能先练习。"
                : "重看指引不会改变连接或运行状态。是否暂停回复，由工作台上的按钮控制。"
        case .contacts:
            "真实模式只回复已勾选的个人私聊。已读和免打扰不影响回复；未勾选的人不参与。"
        case .reply:
            "普通演示约 3 秒后提交默认候选。接手会暂停本条倒计时，练习卡则会一直等你操作。"
        case .setup:
            "打开设置不会自动连接。真实收发需要你自己的服务地址和令牌；手机和 iPad 负责查看与控制服务。"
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
                VStack(alignment: .leading, spacing: 22) {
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
                    HStack(alignment: .top, spacing: 14) {
                        Image(systemName: symbol).font(.title2).foregroundStyle(MobileTheme.gold)
                            .frame(width: 32).frame(minHeight: 32).accessibilityHidden(true)
                        Text(title).font(.title2.weight(.semibold)).accessibilityAddTraits(.isHeader)
                            .fixedSize(horizontal: false, vertical: true)
                            .accessibilityIdentifier("guide-title")
                    }
                    VStack(alignment: .leading, spacing: 18) {
                        ForEach(Array(instructions.enumerated()), id: \.offset) { index, instruction in
                            HStack(alignment: .top, spacing: 12) {
                                Text("\(index + 1)").font(.caption.weight(.semibold))
                                    .foregroundStyle(MobileTheme.gold).frame(width: 24, height: 24)
                                    .background(MobileTheme.gold.opacity(0.1), in: Circle())
                                    .accessibilityHidden(true)
                                Text(instruction).font(.body).fixedSize(horizontal: false, vertical: true)
                            }.accessibilityElement(children: .combine)
                        }
                    }
                    VStack(alignment: .leading, spacing: 8) {
                        Text("你会看到").font(.caption.weight(.medium)).foregroundStyle(MobileTheme.gold)
                        Text(expected).font(.subheadline).foregroundStyle(MobileTheme.muted)
                            .fixedSize(horizontal: false, vertical: true)
                    }.frame(maxWidth: .infinity, alignment: .leading).mobileSurface()
                }.padding(26).frame(maxWidth: 520).frame(maxWidth: .infinity)
            }
            .id(guide.step)
            Divider()
            controls
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
        .tint(MobileTheme.gold).background(MobileTheme.background.ignoresSafeArea())
        .preferredColorScheme(.dark)
    }

    private var controls: some View {
        VStack(spacing: 4) {
            HStack(spacing: 20) {
                if guide.stepIndex > 0 {
                    secondary("上一步", id: "guide-back") { guide.previous() }
                }
                Spacer()
                if guide.step == .setup {
                    secondary("打开设置", id: "guide-setup", action: onSetup)
                }
            }
            if guide.step != .setup {
                primary("继续", id: "guide-next") { guide.next() }
            } else if model.isDemo {
                primary(model.selectedCount == 0 ? "先选择演示联系人" : "开始练习",
                        id: "guide-demo", action: onDemo)
                    .disabled(model.isBusy)
            } else {
                primary("回到工作台", id: "guide-finish", action: onFinish)
            }
        }
        .padding(.horizontal, 26).padding(.vertical, 10)
        .frame(maxWidth: 520).frame(maxWidth: .infinity)
    }

    private func primary(_ title: String, id: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(title).font(.headline).frame(maxWidth: .infinity, minHeight: 44)
                .contentShape(Rectangle())
        }
        .buttonStyle(.borderedProminent).foregroundStyle(.black)
        .accessibilityIdentifier(id)
    }

    private func secondary(_ title: String, id: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(title).font(.subheadline)
                .frame(minWidth: 44, minHeight: 44)
                .contentShape(Rectangle())
        }
        .accessibilityIdentifier(id)
    }
}
