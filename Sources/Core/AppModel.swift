import Foundation
import Combine

struct PromptEditContext: Equatable {
    fileprivate let session: UUID
    fileprivate let revision: String
    fileprivate let originalPrompt: String
    fileprivate let isDemo: Bool
}

@MainActor
final class AppModel: ObservableObject {
    static let storagePrefix = "cn.zhiliao.public.preview."

    @Published var contacts: [Person] = []
    @Published var messages: [ChatMessage] = []
    @Published var drafts: [String: String] = [:]
    @Published var running = false
    @Published var selectedSection: AppSection = .chats {
        didSet { defaults.set(selectedSection.rawValue, forKey: Self.storagePrefix + "navigation") }
    }
    @Published var prompt = ""
    @Published var notice: String?
    @Published var isBusy = false
    @Published var connectionLabel = "离线演示"
    @Published var serverURL = ""
    @Published var cloudConnected = false
    @Published private(set) var localConnected = false
    @Published private(set) var localConnectionAttempted = false
    @Published private(set) var starting = false
    @Published private(set) var localCode: String?
    @Published private(set) var localProgress: [ServiceProgress] = []
    @Published private(set) var filehelperVerifiedAt: Date?
    @Published private(set) var localReceiptCheck: LocalReceiptCheck = .idle
    @Published private(set) var localReadiness = LocalRuntimeReadiness(checks: [])
    @Published private var cloudReplyCount = 0

    var selectedCount: Int { contacts.filter(\.isSelected).count }
    var replyCount: Int { isDemo ? messages.filter(\.isOutgoing).count : cloudReplyCount }
    var isDemo: Bool { !cloudConnected }
    var demoVisible: Bool { isDemo && !localConnectionAttempted }
    var sourceLabel: String { localConnected ? "真实微信 · 本机收发" : (localConnectionAttempted ? "本机微信未连接" : (isDemo ? "本机演示" : "云端控制")) }
    var actionTitle: String {
        if starting { return localReceiptCheck == .checking ? "停止收发检测" : "停止启动校验" }
        if running { return "暂停回复" }
        if isDemo && localConnectionAttempted { return "连接本机微信" }
        return isDemo ? "开始演示" : "启动自动回复"
    }
    var promptEditContext: PromptEditContext {
        PromptEditContext(session: epoch, revision: promptRevision, originalPrompt: prompt, isDemo: isDemo)
    }

    let cicada: CicadaModel

    private let defaults: UserDefaults
    private let tokenStore: any CloudTokenStoring
    private let makeClient: @Sendable (String, String) throws -> any CloudServing
    private let makeLocalClient: @Sendable () throws -> any CloudServing
    private let inspectLocal: @Sendable () -> LocalRuntimeReadiness
    private var cloudClient: (any CloudServing)?
    private var contactsRevision = ""
    private var promptRevision = ""
    private var cloudBound = false
    private var cloudModelConfigured = false
    private var epoch = UUID()
    private var replyTasks: [String: Task<Void, Never>] = [:]
    private var demoQueues: [String: [[String]]] = [:]
    private var localStatusTask: Task<Void, Never>?
    private var localStatusGeneration = UUID()

    init(defaults: UserDefaults = .standard,
         tokenStore: any CloudTokenStoring = KeychainTokenStore(),
         cicada: CicadaModel? = nil,
         makeClient: @escaping @Sendable (String, String) throws -> any CloudServing = { try CloudClient(url: $0, token: $1) },
         makeLocalClient: @escaping @Sendable () throws -> any CloudServing = { try LocalRuntimeFactory.make() },
         inspectLocal: @escaping @Sendable () -> LocalRuntimeReadiness = { .inspect() }) {
        self.defaults = defaults
        self.cicada = cicada ?? CicadaModel(defaults: defaults)
        self.tokenStore = tokenStore
        self.makeClient = makeClient
        self.makeLocalClient = makeLocalClient
        self.inspectLocal = inspectLocal
        self.localReadiness = inspectLocal()
        restoreDemo()
        if let value = defaults.string(forKey: Self.storagePrefix + "navigation"), let section = AppSection(rawValue: value) {
            selectedSection = section
        }
        // Restoring this app never starts a reply loop, connects to a server, or reads a keychain item.
        running = false
        self.cicada.onDemoSend = { [weak self] peer, parts in
            guard let self, self.isDemo, self.contact(peer)?.isSelected == true else { return }
            let stamp = Date()
            for (index, text) in parts.enumerated() {
                self.messages.append(ChatMessage(contactID: peer, text: text, isOutgoing: true,
                                                  date: stamp.addingTimeInterval(Double(index) * 0.001)))
            }
            self.persistDemo()
        }
        self.cicada.onDemoIncoming = { [weak self] peer, text in
            guard let self, self.isDemo else { return }
            self.messages.append(ChatMessage(contactID: peer, text: text, isOutgoing: false))
            self.persistDemo()
        }
        self.cicada.onCloudRunning = { [weak self] running in
            guard let self, !self.isDemo else { return }
            if self.localConnected && self.starting { return }
            self.running = running
        }
        self.cicada.sync(running: running, contacts: contacts)
    }

    func contact(_ id: String) -> Person? { contacts.first { $0.id == id } }

    func thread(_ id: String) -> [ChatMessage] {
        guard isDemo else { return [] }
        return messages.filter { $0.contactID == id }.sorted { $0.date < $1.date }
    }

    func lastMessage(_ id: String) -> String {
        guard isDemo else { return "云端暂未提供消息明细" }
        return thread(id).last?.text ?? "还没有模拟消息"
    }

    func draft(for id: String) -> String { drafts[id] ?? "" }

    func updateDraft(_ text: String, for id: String) {
        guard isDemo, contact(id) != nil else { return }
        if text.isEmpty { drafts.removeValue(forKey: id) } else { drafts[id] = String(text.prefix(10_000)) }
        persistDemo()
    }

    /// Adds a simulated incoming message locally. It cannot send a real WeChat message.
    func sendDemo(_ text: String, to id: String) {
        receiveDemo(text, from: id, clearComposer: true)
    }

    private func receiveDemo(_ text: String, from id: String, clearComposer: Bool,
                             holdForPractice: Bool = false) {
        guard isDemo else {
            notice = "云端暂不支持在这里发送手写消息或查看完整历史，请在微信核对实际会话。"
            return
        }
        guard let person = contact(id) else { return }
        let text = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { return }
        guard text.count <= 10_000 else { notice = "模拟消息请控制在一万字以内。"; return }
        messages.append(ChatMessage(contactID: id, text: text, isOutgoing: false))
        if clearComposer { drafts.removeValue(forKey: id) }
        persistDemo()
        if running && person.isSelected {
            cicada.receiveDemo(peer: id, name: person.name, incoming: text, holdForPractice: holdForPractice)
        } else {
            notice = running ? "这位模拟联系人未勾选，智了不会自动回复。" : "模拟来信已加入；开启演示运行后，新来信会触发模拟回复。"
        }
    }

    func simulatePair() {
        guard isDemo else { notice = "云端控制模式不生成演示消息，实际消息请在微信查看。"; return }
        let selected = contacts.filter(\.isSelected).prefix(2)
        guard !selected.isEmpty else { notice = "请先勾选一位模拟联系人。"; return }
        for (index, person) in selected.enumerated() {
            receiveDemo(index == 0 ? "在吗，想和你聊两句～" : "刚看到一个有意思的想法，想听听你的看法。",
                        from: person.id, clearComposer: false)
        }
        notice = running ? "已加入所选联系人的模拟来信，回复会分别生成。" : "已加入模拟来信；当前演示未运行。"
    }

    func startPairDemo(holdForPractice: Bool = false) {
        guard demoVisible else { notice = "请先回到离线演示，再体验模拟来信。"; return }
        guard selectedCount > 0 else { notice = "请先勾选一位模拟联系人。"; return }
        if !running { toggleRunning() }
        guard running else { return }
        cicada.simulate(holdForPractice: holdForPractice)
    }

    /// Creates a held synthetic card without changing the ordinary queue's run state.
    func startContactPractice(_ id: String, incoming: String? = nil) -> Bool {
        guard demoVisible, !isBusy, let person = contact(id), person.isSelected else { return false }
        let custom = incoming?.trimmingCharacters(in: .whitespacesAndNewlines)
        if let custom, !Self.isValidPracticeIncoming(custom) {
            notice = "请填写一条不超过 2000 字的模拟来信。"
            return false
        }
        if cicada.cards.contains(where: { $0.peer == id && $0.isPending }) {
            notice = "这位联系人还有一条待处理回复。"
            return custom == nil
        }
        let reference = cicada.feedback.reversed().first {
            $0.peer == id && $0.scope == "peer" && $0.isActiveExample
                && $0.sourceIncoming?.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty == false
        }
        let text = custom ?? reference?.sourceIncoming ?? "这猫把我包当窝了"
        return createPractice(for: person, incoming: text) != nil
    }

    func canSavePracticeReply(_ card: CicadaCard) -> Bool {
        demoVisible && card.state == "sent" &&
        Self.isValidPracticeIncoming(card.incoming.trimmingCharacters(in: .whitespacesAndNewlines)) &&
        ReplyDraft.normalized(card.chosenMessages) != nil
    }

    func setPracticeSaved(_ cardID: String, saved: Bool) -> Bool {
        guard !isBusy, let card = cicada.cards.first(where: { $0.id == cardID }), canSavePracticeReply(card) else {
            return false
        }
        guard cicada.setPracticeSaved(cardID, saved: saved) else {
            notice = "练习清单已存满 100 条，移出一条后可以继续添加。"
            return false
        }
        notice = nil
        return true
    }

    func canReplayDemoReply(_ card: CicadaCard) -> Bool {
        canSavePracticeReply(card) && contact(card.peer)?.isSelected == true
    }

    func nextSavedPractice(from rows: [CicadaCard]) -> CicadaCard? {
        guard demoVisible, !isBusy else { return nil }
        let busyPeers = Set(cicada.cards.lazy.filter(\.isPending).map(\.peer))
        return rows.filter {
            $0.isSavedForPractice && !busyPeers.contains($0.peer) && canReplayDemoReply($0)
        }.min { first, second in
            guard let firstSave = first.savedPractice, let secondSave = second.savedPractice else { return false }
            let firstTime = firstSave.lastStartedAt ?? -.infinity
            let secondTime = secondSave.lastStartedAt ?? -.infinity
            return firstTime == secondTime ? firstSave.addedAt < secondSave.addedAt : firstTime < secondTime
        }
    }

    func replayDemoReply(_ cardID: String, expectedRevision: Int) -> CicadaCard? {
        guard !isBusy, let source = cicada.cards.first(where: { $0.id == cardID }),
              source.revision == expectedRevision, canReplayDemoReply(source),
              let person = contact(source.peer) else { return nil }
        if cicada.cards.contains(where: { $0.peer == person.id && $0.isPending }) {
            notice = "这位联系人还有一条待处理回复，处理后就可以用这句再练。"
            return nil
        }
        guard let replay = createPractice(for: person, incoming: source.incoming,
                                          previousReply: source.chosenMessages) else { return nil }
        cicada.recordSavedPracticeStart(source.id)
        return replay
    }

    private static func isValidPracticeIncoming(_ text: String) -> Bool {
        !text.isEmpty && text.unicodeScalars.count <= 2000 && !text.contains("\0")
    }

    private func createPractice(for person: Person, incoming: String, previousReply: [String]? = nil) -> CicadaCard? {
        guard let card = cicada.receiveDemo(peer: person.id, name: person.name, incoming: incoming,
                                            isolatedPractice: true, previousPracticeReply: previousReply) else { return nil }
        messages.append(ChatMessage(contactID: person.id, text: incoming, isOutgoing: false))
        notice = nil
        persistDemo()
        return card
    }

    func setSelected(_ id: String, _ selected: Bool) {
        guard let index = contacts.firstIndex(where: { $0.id == id }) else { return }
        if isDemo {
            contacts[index].isSelected = selected
            if !selected {
                replyTasks[id]?.cancel()
                replyTasks.removeValue(forKey: id)
                demoQueues.removeValue(forKey: id)
            }
            persistDemo()
            cicada.sync(running: running, contacts: contacts)
            return
        }
        guard let client = cloudClient, !isBusy else { return }
        var selection = Set(contacts.filter(\.isSelected).map(\.id))
        if selected { selection.insert(id) } else { selection.remove(id) }
        let revision = contactsRevision
        let operationEpoch = epoch
        isBusy = true
        Task { [weak self] in
            do {
                let result = try await client.saveContacts(selected: selection.sorted(), revision: revision)
                guard let self, self.epoch == operationEpoch else { return }
                self.applyContacts(result)
                self.notice = self.localConnected ? "微信回复名单已保存，运行中立即生效。" : "云端联系人勾选已保存。"
            } catch {
                guard let self, self.epoch == operationEpoch else { return }
                self.notice = Self.friendly(error)
            }
            guard let self, self.epoch == operationEpoch else { return }
            self.isBusy = false
        }
    }

    func updateNote(_ id: String, _ note: String) {
        guard let index = contacts.firstIndex(where: { $0.id == id }) else { return }
        contacts[index].note = String(note.prefix(5_000))
        if isDemo { persistDemo() } else { notice = "备注仅保留在本次使用中，尚未同步到云端。" }
    }

    func savePrompt(_ text: String) {
        if isDemo {
            _ = saveLocalPrompt(text)
            return
        }
        let context = promptEditContext
        Task { [weak self] in
            _ = await self?.savePrompt(text, context: context)
        }
    }

    /// The editor retains its own draft and dismisses only when this returns true.
    func savePrompt(_ text: String, context: PromptEditContext) async -> Bool {
        guard validPrompt(text) else { return false }
        guard !isDemo || !localConnectionAttempted else {
            notice = "本机微信尚未连接，提示词草稿已保留，连接后再保存。"
            return false
        }
        guard context == promptEditContext else {
            notice = "当前提示词或连接已更新。你的编辑稿仍保留，请先核对最新内容，再决定是否保存。"
            return false
        }
        guard !isBusy else { notice = "正在完成另一项操作，请保留编辑稿，稍后再保存。"; return false }
        if isDemo { return saveLocalPrompt(text) }
        guard let client = cloudClient else { notice = "云端连接已断开，编辑稿仍保留。"; return false }
        let operationEpoch = epoch
        isBusy = true
        defer { if epoch == operationEpoch { isBusy = false } }
        do {
            let result = try await client.savePrompt(text, revision: context.revision)
            guard epoch == operationEpoch else { return false }
            prompt = result.prompt
            promptRevision = result.revision
            notice = localConnected ? "回复提示词已保存，从下一条新回复开始使用。" : "云端提示词已保存，将从下一次生成开始使用。"
            return true
        } catch {
            guard epoch == operationEpoch else { return false }
            if error as? CloudFailure == .server("prompt_revision_conflict"),
               let latest = try? await client.prompt(), epoch == operationEpoch {
                // Update the comparison version while the view keeps its unsaved draft.
                prompt = latest.prompt
                promptRevision = latest.revision
            }
            guard epoch == operationEpoch else { return false }
            notice = Self.friendly(error)
            return false
        }
    }

    private func validPrompt(_ text: String) -> Bool {
        guard !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
              text.utf8.count <= 65_536,
              !text.unicodeScalars.contains(where: { $0.value < 32 && ![9, 10, 13].contains($0.value) })
        else { notice = "提示词不能为空，且需少于 64 KB。"; return false }
        return true
    }

    private func saveLocalPrompt(_ text: String) -> Bool {
        guard validPrompt(text) else { return false }
        prompt = text
        persistDemo()
        notice = "提示词已保存在此设备。离线回复使用固定演示文本，连接云端后才由模型执行提示词。"
        return true
    }

    /// Called synchronously before the mobile scene becomes inactive. Remote
    /// execution belongs to its server and is deliberately left untouched.
    func pauseDemoForBackground() {
        guard isDemo else { return }
        let wasRunning = running
        running = false
        cancelDemoReplies()
        cicada.sync(running: false, contacts: contacts)
        persistDemo()
        if wasRunning { notice = "演示已暂停，返回后由你重新开始。" }
    }

    func toggleRunning() {
        guard !isBusy else { return }
        if localReceiptCheck == .checking && !running {
            notice = "收发检测正在核对进度，请等结果返回后再启动自动回复。"
            return
        }
        if isDemo && localConnectionAttempted {
            Task { await connectLocal() }
            return
        }
        if isDemo {
            guard running || selectedCount > 0 else { notice = "请先勾选一位模拟联系人。"; return }
            running.toggle()
            if !running { cancelDemoReplies() }
            cicada.sync(running: running, contacts: contacts)
            notice = running ? "演示已开始，只会在本机生成模拟回复。" : "演示已暂停。"
            return
        }
        guard let client = cloudClient else { return }
        if !running {
            guard cloudBound else { notice = CloudFailure.server("binding_required").errorDescription; return }
            guard cloudModelConfigured else { notice = CloudFailure.server("model_key_missing").errorDescription; return }
            guard selectedCount > 0 else { notice = CloudFailure.server("contacts_required").errorDescription; return }
        }
        let desired = !running
        let operationEpoch = epoch
        if localConnected {
            localStatusGeneration = UUID()
            if desired { localReceiptCheck = .idle }
        }
        isBusy = true
        Task { [weak self] in
            do {
                let status = try await client.setRunning(desired)
                guard let self, self.epoch == operationEpoch else { return }
                self.applyStatus(status)
                if self.localConnected {
                    self.notice = status.state == "starting" ? "正在校验本机微信，只向文件传输助手发送校验码。" :
                        (status.state == "running" ? "自动回复已运行，勾选的个人私聊新消息都会处理。" :
                         (status.state == "stopping" ? "正在停止当前发送，回执会保留核对。" : "微信自动回复已停止。"))
                } else {
                    self.notice = status.state == "running" ? "云端已运行，将回复勾选联系人的真实微信新消息。" : (status.state == "stopping" ? "云端正在结束当前回复，请稍后刷新状态。" : "云端自动回复已停止。")
                }
            } catch {
                guard let self, self.epoch == operationEpoch else { return }
                self.notice = Self.friendly(error) + " 请刷新状态核对实际运行结果。"
            }
            guard let self, self.epoch == operationEpoch else { return }
            self.isBusy = false
        }
    }

    func resetDemo() {
        guard isDemo else { notice = "请先断开云端控制，再重置本机演示。"; return }
        epoch = UUID()
        cancelDemoReplies()
        isBusy = false
        localConnectionAttempted = false
        localCode = nil
        localProgress = []
        connectionLabel = "离线演示"
        serverURL = ""
        running = false
        defaults.removeObject(forKey: Self.storagePrefix + "demo")
        restoreDemo()
        cicada.resetDemo()
        cicada.sync(running: running, contacts: contacts)
        selectedSection = .chats
        notice = "本机演示已重置，其他版本与云端数据未受影响。"
    }

    func connect(url: String, token: String) async {
        guard !isBusy else { return }
        guard !cloudConnected else { notice = "请先断开当前云端，再连接另一个服务。"; return }
        cancelDemoReplies()
        running = false
        cicada.sync(running: false, contacts: contacts)
        let operationEpoch = UUID()
        epoch = operationEpoch
        isBusy = true
        connectionLabel = "正在核对云端"
        defer { if epoch == operationEpoch { isBusy = false } }
        do {
            // Validate before creating a client, storing a credential, or changing displayed demo data.
            let safeURL = try CloudClient.validatedBaseURL(url)
            let safeToken = try CloudClient.validatedToken(token)
            let client = try makeClient(safeURL.absoluteString, safeToken)
            let status = try await client.status()
            let remotePrompt = try await client.prompt()
            let remoteContacts = status.bound ? try await client.contacts() : nil
            guard epoch == operationEpoch else { return }
            try tokenStore.save(safeToken)
            persistDemo()
            cancelDemoReplies()
            messages = []
            drafts = [:]
            contacts = []
            cloudClient = client
            // Leave demo mode before applying a different contact roster.
            // Otherwise sync() would cancel and persist held demo cards as if
            // the user had unchecked their synthetic contacts.
            cicada.useCloud(client, running: status.state != "stopped")
            cloudConnected = true
            localConnected = false
            localConnectionAttempted = false
            serverURL = safeURL.absoluteString
            prompt = remotePrompt.prompt
            promptRevision = remotePrompt.revision
            if let remoteContacts { applyContacts(remoteContacts) }
            applyStatus(status)
            cicada.sync(running: running, contacts: contacts)
            notice = status.bound ? "云端已连接，完整聊天记录请在微信核对。" : "云端已连接，请先在云端管理页登录并绑定微信账号。"
        } catch {
            guard epoch == operationEpoch else { return }
            connectionLabel = "离线演示"
            serverURL = ""
            notice = Self.friendly(error)
        }
    }

    /// An owned child process speaks to the existing Mac WeChat. No URL or control token is needed.
    func connectLocal() async {
        guard !isBusy else { return }
        guard !cloudConnected else {
            if localConnected { await refreshCloud() }
            else { notice = "请先断开当前云端连接，再连接本机微信。" }
            return
        }
        refreshLocalReadiness()
        guard localReadiness.canConnect else {
            localCode = localReadiness.diagnosticCode
            notice = localReadiness.detail
            return
        }
        if !localConnectionAttempted { persistDemo() }
        localConnectionAttempted = true
        cancelDemoReplies()
        running = false
        starting = false
        cicada.sync(running: false, contacts: contacts)
        contacts = []; messages = []; drafts = [:]
        let operationEpoch = UUID()
        epoch = operationEpoch
        isBusy = true
        connectionLabel = "正在连接本机微信"
        notice = "正在读取微信账号和好友目录，尚未启动自动回复。"
        defer { if epoch == operationEpoch { isBusy = false } }
        var candidate: (any CloudServing)?
        do {
            let client = try makeLocalClient()
            candidate = client
            let status = try await client.status()
            guard epoch == operationEpoch else { (client as? any LocalRuntimeServing)?.close(); return }
            guard status.mode == "local_wechat" else { throw CloudFailure.invalidResponse }
            let remotePrompt = try await client.prompt()
            guard epoch == operationEpoch else { (client as? any LocalRuntimeServing)?.close(); return }
            let remoteContacts = status.bound ? try await client.contacts() : nil
            guard epoch == operationEpoch else { (client as? any LocalRuntimeServing)?.close(); return }
            cloudClient = client
            cicada.useCloud(client, running: status.state != "stopped", local: true)
            localConnected = true
            cloudConnected = true
            serverURL = ""
            prompt = remotePrompt.prompt
            promptRevision = remotePrompt.revision
            if let remoteContacts { applyContacts(remoteContacts) }
            applyStatus(status)
            cicada.sync(running: running, contacts: contacts)
            notice = status.bound ? "本机微信已连接，已读取 \(contacts.count) 位好友、勾选 \(selectedCount) 人。点击启动后开始处理新消息。" : Self.localMessage(status.code)
            startLocalStatusPolling(client, epoch: operationEpoch)
        } catch {
            (candidate as? any LocalRuntimeServing)?.close()
            guard epoch == operationEpoch else { return }
            connectionLabel = "本机微信连接未完成"
            localCode = (error as? CloudFailure).flatMap {
                if case .server(let code) = $0 { return code }; return nil
            }
            notice = Self.friendly(error)
        }
    }

    func refreshLocalReadiness() {
        localReadiness = inspectLocal()
    }

    /// Recover only this UI's offline session; a failed local attempt never
    /// acquired a cloud token, so returning must not touch the Keychain.
    func returnToDemo() {
        guard !cloudConnected else { notice = "请先暂停并断开当前连接，再回到演示。"; return }
        guard !isBusy || localConnectionAttempted else { return }
        epoch = UUID()
        localStatusTask?.cancel(); localStatusTask = nil
        localConnectionAttempted = false
        localCode = nil; localProgress = []; filehelperVerifiedAt = nil
        localReceiptCheck = .idle
        localConnected = false; starting = false; running = false; isBusy = false
        connectionLabel = "离线演示"; serverURL = ""
        restoreDemo()
        cicada.useDemo()
        cicada.sync(running: false, contacts: contacts)
        notice = "已回到离线演示，之前保存的提示词和草稿仍保留。"
    }

    private func startLocalStatusPolling(_ client: any CloudServing, epoch operationEpoch: UUID) {
        localStatusTask?.cancel()
        localStatusTask = Task { @MainActor [weak self] in
            while !Task.isCancelled {
                do { try await Task.sleep(nanoseconds: 1_000_000_000) } catch { return }
                guard let self, self.epoch == operationEpoch, self.localConnected else { return }
                if self.isBusy { continue }
                let statusGeneration = self.localStatusGeneration
                do {
                    let result = try await client.status()
                    guard self.epoch == operationEpoch else { return }
                    guard self.localStatusGeneration == statusGeneration, !self.isBusy else { continue }
                    let previousCode = self.localCode
                    self.applyStatus(result)
                    if let code = result.code, !code.isEmpty, code != previousCode {
                        self.notice = self.localStatusMessage(result)
                    }
                } catch {
                    guard self.epoch == operationEpoch else { return }
                    guard self.localStatusGeneration == statusGeneration, !self.isBusy else { continue }
                    self.connectionLabel = "本机微信状态待核对"
                    self.notice = Self.friendly(error)
                }
            }
        }
    }

    func testLocalConnection() async {
        guard localConnected, let client = cloudClient as? any LocalRuntimeServing,
              !isBusy, !running, !starting, localReceiptCheck != .checking else { return }
        let operationEpoch = epoch
        localStatusGeneration = UUID()
        localReceiptCheck = .checking
        filehelperVerifiedAt = nil
        notice = "正在检测收发，只向文件传输助手发送校验码。"
        isBusy = true
        defer { if epoch == operationEpoch { isBusy = false } }
        do {
            _ = try await client.selftest()
        } catch {
            guard epoch == operationEpoch else { return }
            let message = Self.friendly(error)
            localReceiptCheck = .unconfirmed(message)
            notice = message
            return
        }
        guard epoch == operationEpoch else { return }
        do {
            let status = try await client.status()
            guard epoch == operationEpoch else { return }
            applyStatus(status)
            if status.state == "stopped" { notice = localStatusMessage(status) }
        } catch {
            guard epoch == operationEpoch else { return }
            notice = "检测请求已提交，暂未读到进度。正在刷新回执。"
        }
    }

    func clearLocalQueue() async {
        guard let client = cloudClient as? any LocalRuntimeServing, !isBusy else { return }
        isBusy = true
        defer { isBusy = false }
        do {
            _ = try await client.clear()
            await cicada.refresh()
            notice = "已请求清理待发与定位缓存；已尝试发送的回执继续保留核对。"
        } catch { notice = Self.friendly(error) }
    }

    func shutdownLocal() async {
        localStatusTask?.cancel(); localStatusTask = nil
        guard localConnected, let client = cloudClient else { return }
        _ = try? await client.setRunning(false)
        (client as? any LocalRuntimeServing)?.close()
    }

    func disconnect() {
        if localConnected && (running || starting) {
            notice = "请先暂停自动回复，完成当前回执核对后再断开。"
            return
        }
        let wasLocal = localConnected
        localStatusTask?.cancel(); localStatusTask = nil
        (cloudClient as? any LocalRuntimeServing)?.close()
        epoch = UUID()
        cancelDemoReplies()
        cloudClient = nil
        cloudConnected = false
        localConnected = false
        localConnectionAttempted = false
        starting = false
        localCode = nil
        localProgress = []
        filehelperVerifiedAt = nil
        localReceiptCheck = .idle
        cloudBound = false
        cloudModelConfigured = false
        cloudReplyCount = 0
        contactsRevision = ""
        promptRevision = ""
        serverURL = ""
        isBusy = false
        running = false
        connectionLabel = "离线演示"
        restoreDemo()
        cicada.useDemo()
        cicada.sync(running: running, contacts: contacts)
        if wasLocal {
            notice = "已断开本机微信连接。"
            return
        }
        do {
            try tokenStore.remove()
            notice = "已断开手机控制并清除保存的令牌。云端运行状态不会因此改变。"
        } catch {
            notice = "已断开手机控制。设备暂时无法清除钥匙串令牌，请解锁设备后再次断开；云端运行状态不会因此改变。"
        }
    }

    func refreshCloud() async {
        guard let client = cloudClient, cloudConnected, !isBusy else { return }
        let operationEpoch = epoch
        isBusy = true
        defer { if epoch == operationEpoch { isBusy = false } }
        do {
            let status = try await client.status()
            let remoteContacts = status.bound ? try await client.contacts() : nil
            let remotePrompt = try await client.prompt()
            guard epoch == operationEpoch else { return }
            applyStatus(status)
            if let remoteContacts { applyContacts(remoteContacts) } else { contacts = []; contactsRevision = "" }
            prompt = remotePrompt.prompt
            promptRevision = remotePrompt.revision
            notice = localConnected ? localStatusMessage(status) :
                status.code.flatMap { $0.isEmpty ? nil : CloudFailure.server($0).errorDescription }
                ?? "云端状态已更新；消息明细请在微信查看。"
        } catch {
            guard epoch == operationEpoch else { return }
            connectionLabel = localConnected ? "本机微信状态待核对" : "云端状态待核对"
            notice = Self.friendly(error) + " 当前显示的是上次读取的状态。"
        }
    }

    private func applyStatus(_ status: CloudStatus) {
        starting = status.state == "starting"
        running = status.state != "stopped"
        cloudBound = status.bound
        cloudModelConfigured = status.modelConfigured
        cloudReplyCount = status.counts["done"] ?? 0
        if localConnected {
            localCode = status.code
            localProgress = Array((status.progress ?? []).suffix(8))
            if let receipt = status.filehelperReceipt, receipt.verified, receipt.at.isFinite, receipt.at > 0 {
                filehelperVerifiedAt = Date(timeIntervalSince1970: receipt.at)
            } else { filehelperVerifiedAt = nil }
            if status.state == "stopped", localReceiptCheck == .checking {
                localReceiptCheck = filehelperVerifiedAt.map(LocalReceiptCheck.verified)
                    ?? .unconfirmed(localStatusMessage(status))
            }
            connectionLabel = !status.bound ? "微信账号待核对" :
                (starting ? (localReceiptCheck == .checking ? "正在检测文件传输助手回执" : "正在校验微信收发") :
                 (status.state == "stopping" ? "正在停止当前操作" : "本机微信已连接"))
        } else {
            connectionLabel = !status.bound ? "云端待绑定账号" : (status.state == "stopping" ? "云端正在停止" : "云端控制已连接")
        }
        cicada.sync(running: running, contacts: contacts)
    }

    private func applyContacts(_ value: CloudContacts) {
        let notes = Dictionary(uniqueKeysWithValues: contacts.map { ($0.id, $0.note) })
        contacts = value.items.enumerated().map { index, row in
            Person(id: row.id, name: row.name,
                   tagline: row.unavailable == true ? "联系人资料待核对" : (localConnected || localConnectionAttempted ? "微信个人好友" : "云端联系人 · 无消息明细接口"),
                   tintIndex: index % 6, isSelected: row.selected, note: notes[row.id] ?? "", isPinned: false)
        }
        contactsRevision = value.revision
        cicada.sync(running: running, contacts: contacts)
    }

    private func cancelDemoReplies() {
        for task in replyTasks.values { task.cancel() }
        replyTasks.removeAll()
        demoQueues.removeAll()
    }

    private struct DemoSnapshot: Codable {
        var version = 1
        var contacts: [Person]
        var messages: [ChatMessage]
        var drafts: [String: String]
        var prompt: String
    }

    private func persistDemo() {
        guard isDemo else { return }
        let snapshot = DemoSnapshot(contacts: contacts, messages: Array(messages.suffix(1_000)), drafts: drafts, prompt: prompt)
        if let data = try? JSONEncoder().encode(snapshot) {
            defaults.set(data, forKey: Self.storagePrefix + "demo")
        }
    }

    private func restoreDemo() {
        let initialContacts = Self.demoContacts
        let allowedIDs = Set(initialContacts.map(\.id))
        if let data = defaults.data(forKey: Self.storagePrefix + "demo"),
           let snapshot = try? JSONDecoder().decode(DemoSnapshot.self, from: data),
           snapshot.version == 1, Set(snapshot.contacts.map(\.id)) == allowedIDs,
           snapshot.contacts.count == initialContacts.count {
            contacts = snapshot.contacts
            messages = snapshot.messages.filter { allowedIDs.contains($0.contactID) }.sorted { $0.date < $1.date }
            drafts = snapshot.drafts.filter { allowedIDs.contains($0.key) }
            prompt = snapshot.prompt
        } else {
            contacts = initialContacts
            messages = Self.demoMessages
            drafts = [:]
            prompt = Self.defaultPrompt
        }
        running = false
    }

    private static var demoContacts: [Person] {
        [Person(id: "r12-demo-xiaxia", name: "小夏", tagline: "模拟联系人 · 已加入演示", tintIndex: 0, isSelected: true, note: "", isPinned: true),
         Person(id: "r12-demo-aqing", name: "阿晴", tagline: "模拟联系人 · 已加入演示", tintIndex: 1, isSelected: true, note: "", isPinned: false),
         Person(id: "r12-demo-xiaolin", name: "小林", tagline: "模拟联系人 · 未勾选", tintIndex: 2, isSelected: false, note: "", isPinned: false)]
    }

    private static var demoMessages: [ChatMessage] {
        let now = Date()
        return [ChatMessage(contactID: "r12-demo-xiaxia", text: "在吗，想和你聊聊天。", isOutgoing: false, date: now.addingTimeInterval(-900), isSample: true),
                ChatMessage(contactID: "r12-demo-xiaxia", text: "在呀，你说～", isOutgoing: true, date: now.addingTimeInterval(-880), isSample: true),
                ChatMessage(contactID: "r12-demo-aqing", text: "看到一个有意思的想法。", isOutgoing: false, date: now.addingTimeInterval(-600), isSample: true),
                ChatMessage(contactID: "r12-demo-aqing", text: "听起来不错，展开说说？", isOutgoing: true, date: now.addingTimeInterval(-580), isSample: true),
                ChatMessage(contactID: "r12-demo-xiaolin", text: "这是一条未勾选联系人的模拟来信。", isOutgoing: false, date: now.addingTimeInterval(-300), isSample: true)]
    }

    private static var defaultPrompt: String {
        #if os(macOS)
        if let url = Bundle.main.url(forResource: "system-v31", withExtension: "md"),
           let text = try? String(contentsOf: url, encoding: .utf8), !text.isEmpty { return text }
        #endif
        return "你是我的聊天分身。只回复我勾选的个人联系人。语气自然、简短，可以分成一到三条消息。不了解的个人事实先询问，不编造行程、经历、关系或承诺。"
    }

    private static func friendly(_ error: Error) -> String {
        (error as? CloudFailure)?.errorDescription ?? (error as? LocalizedError)?.errorDescription ?? "暂时未完成这次操作，请稍后重试。"
    }

    private func localStatusMessage(_ status: CloudStatus) -> String {
        if filehelperVerifiedAt != nil {
            if ["startup_verified", "native_startup_verified", "filehelper_receipt_verified"].contains(status.code ?? "") {
                return "文件传输助手的校验码已发出并读回。"
            }
            if case .verified = localReceiptCheck, status.state == "stopped" {
                return "文件传输助手的校验码已发出并读回。"
            }
        }
        let verificationCode = ["startup_verified", "native_startup_verified", "filehelper_receipt_verified"].contains(status.code ?? "")
        if verificationCode {
            return "检测已结束，尚未核对到同一账号的文件传输助手回执。"
        }
        if status.state == "stopped", filehelperVerifiedAt == nil,
           status.code == nil || ["", "stopped", "starting"].contains(status.code ?? "") {
            switch localReceiptCheck {
            case .checking: return "检测已结束，尚未核对到同一账号的文件传输助手回执。"
            case .unconfirmed(let message): return message
            default: return "本机微信当前已暂停。"
            }
        }
        return status.message.map { String($0.prefix(240)) } ?? Self.localMessage(status.code)
    }

    private static func localMessage(_ code: String?) -> String {
        switch code {
        case "startup_verified", "native_startup_verified", "filehelper_receipt_verified": return "启动检查已结束，请核对文件传输助手回执。"
        case "running": return "微信自动回复已启动，只处理勾选的个人私聊新消息。"
        case "native_read_ready", "ready": return "本机微信读取已就绪，启动时会核对真实发送回执。"
        case "startup_accessibility_denied": return "智了尚未获得控制微信的辅助功能权限。请在系统设置中允许后重试。诊断编号：startup_accessibility_denied"
        case "runtime_busy", "already_running", "legacy_runtime_busy", "existing_bot_running": return "另一个微信机器人正在运行，请先暂停它再启动一体版。"
        case "model_key_missing": return "未找到已保存的 DeepSeek 凭证，请检查模型配置。"
        case "snapshot_busy", "snapshot_deadline_exceeded", "native_runtime_deadline_exceeded": return "微信数据库暂时忙，正在保留任务并重试读取。"
        case nil, "": return "请核对 Mac 微信已登录，再刷新本机连接。"
        default:
            guard let code, code.range(of: "^[A-Za-z0-9_-]{1,80}$", options: .regularExpression) != nil else { return "微信连接需要核对，请保留当前诊断。" }
            return "微信连接状态已更新。诊断编号：\(code)"
        }
    }
}
