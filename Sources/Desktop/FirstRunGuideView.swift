import AppKit
import SwiftUI

@MainActor
struct DesktopFirstRunGuideView: View {
    @ObservedObject var guide: FirstRunGuide
    let isDemo: Bool
    let isBusy: Bool
    let onDemo: () -> Void
    let onSetup: () -> Void

    private let background = Color(red: 0.047, green: 0.047, blue: 0.043)
    private let textColor = Color(red: 0.94, green: 0.92, blue: 0.86)
    private var isLastStep: Bool { guide.stepIndex == guide.stepCount - 1 }

    var body: some View {
        VStack(spacing: 18) {
            HStack {
                Text("智了").font(.system(size: 15, weight: .semibold))
                Spacer()
                Button("跳过") { guide.complete() }
                    .font(.system(size: 12)).foregroundStyle(PetTheme.muted)
                    .keyboardShortcut(.cancelAction)
                    .accessibilityIdentifier("guide-skip")
            }
            VStack(spacing: 17) {
                artwork
                Text(title).font(.system(size: 25, weight: .medium))
                    .accessibilityIdentifier("guide-title")
                Text(detail).font(.system(size: 13)).foregroundStyle(PetTheme.muted)
                    .multilineTextAlignment(.center).lineSpacing(5)
                    .fixedSize(horizontal: false, vertical: true)
                if isDemo {
                    Text("离线演示 · 不会发送微信消息")
                        .font(.system(size: 11)).foregroundStyle(PetTheme.gold.opacity(0.85))
                }
            }.frame(maxWidth: .infinity, maxHeight: .infinity)
            VStack(spacing: 17) {
                Text("第 \(guide.stepIndex + 1) / \(guide.stepCount) 步")
                    .font(.system(size: 11)).foregroundStyle(PetTheme.muted)
                    .accessibilityIdentifier("guide-step")
                HStack(spacing: 17) {
                    if guide.stepIndex > 0 {
                        Button("上一步") { guide.previous() }
                            .font(.system(size: 12)).foregroundStyle(PetTheme.muted)
                            .accessibilityIdentifier("guide-back")
                    }
                    Spacer(minLength: 12)
                    if isLastStep {
                        Button(isDemo ? "连接微信" : "打开设置", action: onSetup)
                            .font(.system(size: 12)).foregroundStyle(PetTheme.muted)
                            .accessibilityIdentifier("guide-setup")
                        if isDemo {
                            primary("体验演示", id: "guide-demo", action: onDemo)
                                .disabled(isBusy)
                        } else {
                            primary("进入工作台", id: "guide-done") { guide.complete() }
                        }
                    } else {
                        primary("下一步", id: "guide-next") { guide.next() }
                    }
                }
            }
        }
        .padding(28).frame(width: 552, height: 448)
        .foregroundStyle(textColor).tint(PetTheme.gold).buttonStyle(.plain)
        .background(background).preferredColorScheme(.dark)
    }

    private var title: String {
        switch guide.stepIndex {
        case 0: return "欢迎来到智了"
        case 1: return "先选人，再回复"
        default: return isDemo ? "先用演示试试" : "准备好了"
        }
    }

    private var detail: String {
        switch guide.stepIndex {
        case 0: return "帮你接住新消息\n也留给你选择和改稿的余地"
        case 1: return "只处理你勾选的个人好友\n倒计时结束提交默认候选，接手可暂停这一条"
        default:
            return isDemo ? "两位虚构好友会同时来信\n试着接手一条，再确认自己的回复" : "回到工作台，继续处理来信\n连接和其他选项都在设置里"
        }
    }

    private var artwork: some View {
        Group {
            if guide.stepIndex == 0,
               let url = Bundle.main.url(forResource: "cicada-pet", withExtension: "png"),
               let image = NSImage(contentsOf: url) {
                Image(nsImage: image).resizable().scaledToFit().frame(width: 80, height: 86)
            } else {
                Image(systemName: guide.stepIndex == 1 ? "person.crop.circle.badge.checkmark" : "text.bubble")
                    .font(.system(size: 47, weight: .ultraLight)).foregroundStyle(PetTheme.gold)
                    .frame(width: 80, height: 86)
            }
        }.accessibilityHidden(true)
    }

    private func primary(_ title: String, id: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(title).font(.system(size: 12, weight: .semibold))
                .frame(minWidth: 76).padding(.horizontal, 18).padding(.vertical, 11)
                .foregroundStyle(background).background(PetTheme.gold, in: RoundedRectangle(cornerRadius: 8))
        }.keyboardShortcut(.defaultAction).accessibilityIdentifier(id)
    }
}
