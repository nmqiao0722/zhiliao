import SwiftUI

struct MobileSettingsView: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var workspace: ReplyWorkspace
    @EnvironmentObject private var promptDraft: MobilePromptDraft
    @EnvironmentObject private var guide: FirstRunGuide
    @State private var confirmReset = false
    @AppStorage("mobile.v041.quiet-motion") private var quietMotion = false
    var body: some View {
        List {
            Section("回复") {
                NavigationLink { MobilePromptEditor() } label: { Label("回复提示词", systemImage: "text.alignleft") }
                    .accessibilityIdentifier("settings-prompt")
            }
            Section("连接") {
                NavigationLink { MobileConnectionView() } label: { Label("远程服务", systemImage: "network") }
                    .accessibilityIdentifier("settings-connection")
                LabeledContent("当前模式", value: model.isDemo ? "离线演示" : "远程控制")
                LabeledContent("运行状态", value: model.running ? "正在运行" : "已暂停")
            }
            Section {
                Toggle("安静陪伴", isOn: $quietMotion)
            } header: { Text("春秋蝉") } footer: {
                Text("收起动画，保留待回复提示。系统的减少动态效果设置同样有效。")
            }
            Section("帮助") {
                Button { guide.restart() } label: {
                    Label("新手指引", systemImage: "questionmark.circle")
                        .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                        .contentShape(Rectangle())
                }
                .accessibilityIdentifier("guide-reopen")
                NavigationLink { MobileUsageHelpView() } label: { Label("使用帮助", systemImage: "book.closed") }
                    .accessibilityIdentifier("settings-help")
            }
            if model.isDemo {
                Section {
                    Button("重置离线演示", role: .destructive) { confirmReset = true }
                        .confirmationDialog("重置会清除此应用的虚构会话、语气记录和演示草稿。", isPresented: $confirmReset, titleVisibility: .visible) {
                            Button("重置演示", role: .destructive) {
                                model.resetDemo(); workspace.clearSession(); promptDraft.acceptCurrent(model)
                            }
                        }
                }
            }
            Section {
                Text("智了 · v0.4.1").font(.caption).foregroundStyle(MobileTheme.muted)
            }
        }.scrollContentBackground(.hidden).background(MobileTheme.background).navigationTitle("设置")
    }
}

struct MobileUsageHelpView: View {
    var body: some View {
        List {
            Section("第一次使用") {
                Text("返回「设置」点「新手指引」，或从首页右上角点「帮助」，可重看四步教程。")
                    .font(.subheadline)
                Text("先走手动练习，再试自动演示。两种模式都只使用虚构内容，不发送微信消息。")
                    .font(.subheadline).foregroundStyle(MobileTheme.muted)
            }
            Section("照着操作") {
                DisclosureGroup("练习一条回复") {
                    helpLines([
                        "1. 看完新手指引，点「开始练习」，进入「待回复」。",
                        "2. 新练习卡显示「继续编辑」。点开后修改回复，每行一条，最多 3 条。",
                        "3. 点右上「确认回复」，回到列表查看结果。想放弃，点「取消本条」。",
                        "练习只为已勾选且没有待处理消息的演示联系人新增卡片。已有消息不会被重置。"
                    ])
                }
                DisclosureGroup("选择自动回复的人") {
                    helpLines([
                        "1. 点底部「会话」；iPad 点左侧「会话」。",
                        "2. 开启想参与回复的联系人开关，关闭其他人的开关。",
                        "3. 回「智了」，从「联系人」核对已选人数。",
                        "真实模式只处理已勾选的个人私聊。已读、手机端已读和免打扰都不影响回复。"
                    ])
                }
                DisclosureGroup("体验三秒自动回复") {
                    helpLines([
                        "1. 首页暂停时，点「体验两人来信」。只选一人时，按钮显示「体验一人来信」。",
                        "还有待处理的卡片时，点「继续演示」先回到待回复。",
                        "2. 自动进入「待回复」。普通演示约 3 秒后提交默认候选；新手练习卡仍等你手动处理。",
                        "3. 运行时可点「再来两条模拟消息」。想停下来，点「暂停回复」。",
                        "点「接手编辑」会暂停本条倒计时。直接点某个候选，会采用该候选，不会打开编辑页。"
                    ])
                }
                DisclosureGroup("连接真实服务") {
                    helpLines([
                        "1. 打开「设置」→「远程服务」。",
                        "2. 填入你自己的「HTTPS 服务根地址」和「控制令牌」。令牌填在应用里，不发到聊天。",
                        "3. 点「连接服务」，核对当前模式与运行状态，再选联系人并启动自动回复。",
                        "仅打开设置不会连接。当前未提供托管服务；没有地址和令牌时可继续离线演示。"
                    ])
                }
                DisclosureGroup("修改提示词和自己的语气") {
                    helpLines([
                        "1. 打开「设置」→「回复提示词」，修改后点「保存提示词」。",
                        "2. 在「待回复」打开「显示最近记录」，找到已处理的回复，点「这次，像不像我？」。",
                        "3. 写下「换成你的说法」，确认认可后点「保存语气记录」；可在「成长」编辑、停用或删除。",
                        "离线演示使用固定文本，修改提示词不会立刻改变演示回复。连接真实服务后，才由模型执行提示词。"
                    ])
                }
            }
            Section("遇到问题") {
                DisclosureGroup("没有卡片或人数不对") {
                    helpLines([
                        "先到「会话」确认至少有一位联系人已开启开关。练习最多同时为两位已选演示联系人新增卡片。",
                        "已有待处理消息的人不会再生成重复练习卡。先到「待回复」继续编辑或取消原卡，再重新练习。",
                        "真实模式下，确认已连接服务、已启动，并等勾选联系人发来新消息；下拉「待回复」可刷新。"
                    ])
                }
                DisclosureGroup("关掉编辑页后，草稿会怎样") {
                    helpLines([
                        "点「保留并关闭」会保留草稿和接手状态，不会替你发送。重新点「继续编辑」可以接着写。",
                        "如果提示候选版本变化，先核对当前来信和候选，再决定是否沿用草稿。不要直接确认旧内容。"
                    ])
                }
                DisclosureGroup("手机进后台或电脑关机后还能回复吗") {
                    helpLines([
                        "本机离线演示进后台会暂停，回来后要手动继续。",
                        "远程服务独立运行，手机进入后台或断开手机控制，不等于停止服务。要停止真实回复，先点「暂停回复」并核对状态。",
                        "iPhone 和 iPad 是控制端，不能代替微信收发组件。Mac 关机后仍要回复，需要另行部署持续运行的服务；当前未提供托管服务。"
                    ])
                }
            }
        }
        .scrollContentBackground(.hidden).background(MobileTheme.background)
        .navigationTitle("使用帮助").navigationBarTitleDisplayMode(.inline)
    }

    private func helpLines(_ lines: [String]) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            ForEach(Array(lines.enumerated()), id: \.offset) { _, line in
                Text(line).fixedSize(horizontal: false, vertical: true)
            }
        }.font(.subheadline).foregroundStyle(MobileTheme.muted).padding(.vertical, 10)
    }
}

struct MobilePromptEditor: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var draft: MobilePromptDraft
    @State private var saving = false
    @State private var feedback: String?
    @State private var compare = false
    private var changed: Bool { draft.context != nil && draft.context != model.promptEditContext }
    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                Text(model.isDemo ? "保存在这台设备。演示使用固定文本，连接服务后才由模型执行提示词。" : "保存会更新当前服务的提示词，未保存的草稿仅保留在本次连接里。")
                    .font(.caption).foregroundStyle(MobileTheme.muted)
                TextEditor(text: $draft.text).font(.body).frame(minHeight: 320).padding(10)
                    .background(MobileTheme.surface, in: RoundedRectangle(cornerRadius: 18))
                    .accessibilityIdentifier("prompt-editor").disabled(saving)
                if changed {
                    Text("当前提示词版本已变化。你的草稿仍保留，请先比对。").font(.callout).foregroundStyle(.orange)
                    DisclosureGroup("查看当前已保存的提示词", isExpanded: $compare) {
                        Text(model.prompt).font(.caption).textSelection(.enabled).padding(.vertical, 10)
                    }
                    Button("保留草稿，以当前版本为基准") { draft.context = model.promptEditContext }
                        .font(.subheadline)
                }
                Button("保存提示词") {
                    guard let context = draft.context else { return }
                    let submittedText = draft.text
                    saving = true
                    Task {
                        let saved = await model.savePrompt(submittedText, context: context)
                        saving = false
                        if saved {
                            if draft.text == submittedText { draft.acceptCurrent(model) }
                            else { draft.context = model.promptEditContext }
                            feedback = "提示词已保存"
                        }
                        else { feedback = model.notice ?? "保存未完成，编辑稿仍保留。" }
                    }
                }.buttonStyle(.borderedProminent).foregroundStyle(.black)
                    .disabled(saving || model.isBusy || changed || draft.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                    .accessibilityIdentifier("prompt-save")
                if let feedback { Text(feedback).font(.caption).foregroundStyle(MobileTheme.gold).accessibilityIdentifier("prompt-result") }
            }.padding(22).mobilePage()
        }.background(MobileTheme.background).navigationTitle("提示词").navigationBarTitleDisplayMode(.inline)
            .onAppear { draft.load(from: model) }
    }
}

struct MobileConnectionView: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var cicada: CicadaModel
    @State private var url = ""
    @State private var token = ""
    @State private var connecting = false
    @FocusState private var focused: Bool
    var body: some View {
        Form {
            Section {
                Label(model.cloudConnected ? "已连接远程服务" : "离线演示", systemImage: model.cloudConnected ? "network" : "circle.dotted")
                    .foregroundStyle(MobileTheme.gold)
                Text("仅在你输入地址并点按连接后，才会访问服务、核对状态并保存控制令牌。启动应用不会自动连接。")
                    .font(.caption).foregroundStyle(MobileTheme.muted)
            }
            if !model.cloudConnected {
                Section("已有服务") {
                    TextField("HTTPS 服务根地址", text: $url).textContentType(.URL).keyboardType(.URL)
                        .textInputAutocapitalization(.never).autocorrectionDisabled().focused($focused)
                        .accessibilityIdentifier("connection-url")
                    SecureField("控制令牌", text: $token).textInputAutocapitalization(.never).autocorrectionDisabled()
                        .accessibilityIdentifier("connection-token")
                    Button(connecting ? "正在核对…" : "连接服务") {
                        focused = false; connecting = true
                        Task {
                            await model.connect(url: url, token: token)
                            if model.cloudConnected { token = "" }
                            connecting = false
                        }
                    }.disabled(connecting || model.isBusy || url.isEmpty || token.isEmpty)
                        .accessibilityIdentifier("connection-connect")
                }
                Section {
                    Text("目前未提供托管服务。Mac 关闭后继续自动回复，需要另行配置可持续运行的服务；手机不能替代 Mac 的微信运行组件。")
                        .font(.caption).foregroundStyle(MobileTheme.muted)
                }
            } else {
                Section("当前连接") {
                    Text(model.serverURL).font(.caption).textSelection(.enabled)
                    Button("刷新状态") { Task { await model.refreshCloud(); await cicada.refresh() } }
                        .disabled(model.isBusy)
                    Button(model.running ? "暂停自动回复" : "启动自动回复") { model.toggleRunning() }.disabled(model.isBusy)
                    Button("断开手机控制", role: .destructive) { model.disconnect() }
                    Text("断开会清除此应用的控制令牌，服务端运行状态保持独立。")
                        .font(.caption).foregroundStyle(MobileTheme.muted)
                }
            }
        }.scrollContentBackground(.hidden).background(MobileTheme.background)
            .navigationTitle("远程服务").navigationBarTitleDisplayMode(.inline)
            .onDisappear { token = "" }
    }
}
