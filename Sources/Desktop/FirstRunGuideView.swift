import SwiftUI

@MainActor
struct DesktopFirstRunGuideView: View {
    @ObservedObject var guide: FirstRunGuide
    let canPractice: Bool
    let isBusy: Bool
    let onDemo: () -> Void
    let onSetup: () -> Void

    private let background = Color(red: 0.047, green: 0.047, blue: 0.043)
    private let textColor = Color(red: 0.94, green: 0.92, blue: 0.86)

    var body: some View {
        VStack(alignment: .leading, spacing: 17) {
            HStack(spacing: 10) {
                Text("使用指引").font(.system(size: 14, weight: .semibold))
                Text("\(guide.stepIndex + 1) / \(guide.stepCount)")
                    .font(.system(size: 12)).monospacedDigit().foregroundStyle(PetTheme.muted)
                    .accessibilityIdentifier("guide-step")
                Spacer()
                Button("跳过") { guide.complete() }
                    .font(.system(size: 12)).foregroundStyle(PetTheme.muted)
                    .keyboardShortcut(.cancelAction)
                    .accessibilityIdentifier("guide-skip")
            }
            Divider()
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    Text(title).font(.system(size: 24, weight: .semibold))
                        .accessibilityAddTraits(.isHeader)
                        .accessibilityIdentifier("guide-title")
                    ForEach(Array(instructions.enumerated()), id: \.offset) { index, instruction in
                        HStack(alignment: .firstTextBaseline, spacing: 11) {
                            Text("\(index + 1).").monospacedDigit().foregroundStyle(PetTheme.gold)
                                .accessibilityHidden(true)
                            Text(LocalizedStringKey(instruction)).lineSpacing(4)
                                .fixedSize(horizontal: false, vertical: true)
                        }.font(.system(size: 13))
                    }
                    Text(note).font(.system(size: 12)).foregroundStyle(PetTheme.muted)
                        .lineSpacing(4).fixedSize(horizontal: false, vertical: true)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.vertical, 5)
            }
            .id(guide.stepIndex)
            .frame(maxHeight: .infinity)
            Divider()
            HStack(spacing: 16) {
                if guide.stepIndex > 0 {
                    Button("上一步") { guide.previous() }
                        .font(.system(size: 12)).foregroundStyle(PetTheme.muted)
                        .accessibilityIdentifier("guide-back")
                }
                Spacer(minLength: 12)
                if guide.step == .setup {
                    Button("打开连接设置", action: onSetup)
                        .font(.system(size: 12)).foregroundStyle(PetTheme.muted)
                        .accessibilityIdentifier("guide-setup")
                    if canPractice {
                        primary("开始练习", id: "guide-demo", action: onDemo)
                            .disabled(isBusy)
                    } else {
                        primary("进入工作台", id: "guide-done") { guide.complete() }
                    }
                } else {
                    primary("下一步", id: "guide-next") { guide.next() }
                }
            }
        }
        .padding(26).frame(width: 568, height: 430)
        .foregroundStyle(textColor).tint(PetTheme.gold).buttonStyle(.plain)
        .background(background).preferredColorScheme(.dark)
    }

    private var title: String {
        switch guide.step {
        case .welcome: return "先体验一次"
        case .contacts: return "选择要回复的人"
        case .reply: return "处理一条来信"
        case .setup: return canPractice ? "开始练习或连接微信" : "连接与运行"
        }
    }

    private var instructions: [String] {
        switch guide.step {
        case .welcome:
            return [
                "点 **下一步** 了解怎样选人和处理回复。最后点 **开始练习**，直接打开 **待回复**。",
                "练习会等你处理。之后可以在 **待回复** 点 **两人来信**，体验普通倒计时。"
            ]
        case .contacts:
            return [
                "打开左侧 **联系人**，搜名字或备注，打开好友右侧的开关。",
                "顶部 **已选** 数字会更新。关闭某人的开关，就把他移出自动回复名单。",
                "需要调整语气时，到左侧 **提示词** 修改并保存。演示用的是预设回复。"
            ]
        case .reply:
            return [
                "进 **待回复**。看好候选，再点旁边的发送按钮。普通来信约 3 秒后自动提交 **默认回复**。",
                "想改就点 **我改一句** 暂停这一条。练习已暂停倒计时，点 **继续编辑**。每行一条，最多三条，再点 **确认发送**。",
                "不想发就点 **这条不发**。练习后在 **待回复** 核对 **已模拟发出** 或 **本条已取消**。"
            ]
        case .setup:
            return [
                "使用已配置微信组件的 Mac，并保持微信登录。到 **设置 → 本机微信**，组件就绪后点 **连接本机微信**。",
                "连接后先点 **检测收发**，看到 **文件助手已实发并核对同账号回执**，再选正式回复的联系人。",
                "回 **首页** 点 **启动自动回复**。显示 **正在运行** 后，从 **待回复** 看进度。需要停下时点 **暂停回复**。"
            ]
        }
    }

    private var note: String {
        switch guide.step {
        case .welcome: return "离线演示只使用虚构联系人和消息。可随时跳过，从左下角的「使用指引」重看。"
        case .contacts: return "真实模式只处理勾选好友的新私聊。已读和免打扰不会排除已选好友。"
        case .reply: return "若页面已打开一份改稿，先点「返回候选」。练习不会发送微信消息。"
        case .setup:
            return canPractice
                ? "点「开始练习」即可试一条虚构来信。公开预览未附带本机微信组件。"
                : "正式收发需保持 Mac 与微信运行。在设置中查看组件和检测结果。"
        }
    }

    private func primary(_ title: String, id: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(title).font(.system(size: 12, weight: .semibold))
                .frame(minWidth: 76).padding(.horizontal, 18).padding(.vertical, 11)
                .foregroundStyle(background).background(PetTheme.gold, in: RoundedRectangle(cornerRadius: 8))
        }.keyboardShortcut(.defaultAction).accessibilityIdentifier(id)
    }
}
