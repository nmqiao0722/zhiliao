import SwiftUI

struct MobileSettingsView: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var workspace: ReplyWorkspace
    @EnvironmentObject private var promptDraft: MobilePromptDraft
    @EnvironmentObject private var guide: FirstRunGuide
    @State private var confirmReset = false
    @AppStorage("mobile.v04.quiet-motion") private var quietMotion = false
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
                Button { guide.restart() } label: { Label("新手指引", systemImage: "questionmark.circle") }
                    .accessibilityIdentifier("guide-reopen")
                DisclosureGroup("运行说明") {
                    VStack(alignment: .leading, spacing: 12) {
                        Text("离线演示使用虚构内容，不发送微信消息。")
                        Text("真实收发由已连接的服务执行；手机进入后台不会停止远程服务。")
                        Text("Mac 关机后持续回复，需要另外部署独立服务。当前未提供托管服务。")
                    }.font(.caption).foregroundStyle(MobileTheme.muted).padding(.vertical, 8)
                }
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
                Text("智了 · v0.4").font(.caption).foregroundStyle(MobileTheme.muted)
            }
        }.scrollContentBackground(.hidden).background(MobileTheme.background).navigationTitle("设置")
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
