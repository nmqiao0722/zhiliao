import SwiftUI
import UIKit

struct MobileReviewView: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var cicada: CicadaModel
    @EnvironmentObject private var workspace: ReplyWorkspace
    @EnvironmentObject private var draftRevisions: MobileDraftRevisions
    var peer: String? = nil
    @State private var scope = ReplyQueueScope.pending
    @State private var search = ""
    @State private var showsAllContacts = false
    private var currentPeer: String? { showsAllContacts ? nil : peer }
    private var visibleScope: ReplyQueueScope { !model.demoVisible && scope == .practice ? .pending : scope }
    private var peerName: String? {
        guard let currentPeer else { return nil }
        return model.contact(currentPeer)?.name ?? cicada.cards.first { $0.peer == currentPeer }?.contactName ?? "联系人"
    }
    private var rows: [CicadaCard] {
        ReplyQueue.rows(cards: cicada.cards, scope: visibleScope, search: search, peer: currentPeer,
                        editDrafts: workspace.editDrafts)
    }
    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 16) {
                HStack {
                    Label(model.running ? "正在运行" : "已暂停", systemImage: model.running ? "waveform" : "pause.circle")
                        .font(.caption).foregroundStyle(MobileTheme.gold).accessibilityIdentifier("review-run-state")
                    Spacer()
                    Button {
                        recordMobileUITestEvent("review-run before=\(model.running) busy=\(model.isBusy) selected=\(model.selectedCount)")
                        model.toggleRunning()
                        recordMobileUITestEvent("review-run after=\(model.running)")
                    } label: {
                        Text(model.actionTitle).frame(minWidth: 44, minHeight: 44)
                    }
                        .buttonStyle(.bordered).disabled(model.isBusy).accessibilityIdentifier("review-run-toggle")
                }
                Text(cicada.modeLabel).font(.caption).foregroundStyle(MobileTheme.muted)
                Picker("查看范围", selection: $scope) {
                    ForEach(ReplyQueueScope.available(inDemo: model.demoVisible)) { item in
                        Text(item.title).tag(item)
                    }
                }.pickerStyle(.segmented).accessibilityIdentifier("reply-queue-scope")
                if let peerName {
                    HStack {
                        Label(peerName, systemImage: "person").lineLimit(1)
                            .accessibilityIdentifier("reply-contact-filter")
                        Spacer()
                        Button("查看全部联系人") { showsAllContacts = true }
                            .frame(minHeight: 44)
                            .accessibilityIdentifier("reply-contact-clear")
                    }.font(.subheadline)
                }
                TextField("搜索联系人、来信或回复", text: $search)
                    .textFieldStyle(.roundedBorder)
                    .accessibilityIdentifier("reply-queue-search")
                if visibleScope == .practice, !rows.isEmpty {
                    Button {
                        if let source = model.nextSavedPractice(from: rows) { replay(source) }
                    } label: {
                        Label("练下一条", systemImage: "arrow.right.circle")
                            .font(.subheadline).frame(minHeight: 44)
                    }
                    .disabled(model.isBusy || model.nextSavedPractice(from: rows) == nil)
                    .accessibilityIdentifier("practice-next")
                }
                if model.isDemo && model.running && currentPeer == nil && scope == .pending {
                    Button {
                        guard model.isDemo && !model.isBusy && model.selectedCount > 0 else { return }
                        model.startPairDemo()
                    } label: {
                        Label(model.selectedCount == 1 ? "再来一条模拟消息" : "再来两条模拟消息", systemImage: "plus.bubble")
                            .font(.subheadline).frame(minHeight: 44)
                    }.disabled(model.isBusy || model.selectedCount == 0)
                        .accessibilityIdentifier("review-demo-pair")
                }
                if rows.isEmpty {
                    ContentUnavailableView(emptyTitle, systemImage: visibleScope == .practice ? "bookmark" : "tray",
                                           description: practiceEmptyDescription)
                        .frame(minHeight: 250)
                }
                ForEach(rows) { card in
                    MobileReviewCard(card: card, onOpenEditor: openEditor, onReplay: replay)
                }
            }.padding(22).mobilePage()
        }
        .navigationTitle("待回复").navigationBarTitleDisplayMode(.inline)
        .background(MobileTheme.background)
        .refreshable { await model.refreshCloud(); await cicada.refresh() }
        .onChange(of: model.demoVisible) { _, isDemo in
            if !isDemo, scope == .practice { scope = .pending }
        }
    }

    private var emptyTitle: String {
        if !search.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { return "没有匹配的回复" }
        switch visibleScope {
        case .pending: return "暂时没有待处理回复"
        case .history: return "暂无回复历史"
        case .failed: return "暂无失败回复"
        case .practice: return "练习清单为空"
        }
    }

    private var practiceEmptyDescription: Text? {
        guard visibleScope == .practice, search.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return nil }
        return Text("在「历史」的模拟回复中点「加入练习清单」。")
    }

    private func replay(_ source: CicadaCard) {
        guard let practice = model.replayDemoReply(source.id, expectedRevision: source.revision) else { return }
        workspace.cancelPendingEditingRequest()
        openEditor(practice)
    }

    private func openEditor(_ current: CicadaCard) {
        let savedDraft = workspace.editDrafts[current.id]
        if savedDraft == nil { draftRevisions.capture(cardID: current.id, revision: current.revision) }
        else if draftRevisions.revisions[current.id] == nil {
            // An older draft without version metadata requires explicit review.
            draftRevisions.capture(cardID: current.id, revision: 0)
        }
        workspace.editText = savedDraft ?? (current.chosenMessages.isEmpty
            ? current.candidates.first(where: { $0.id == current.selectedID })?.messages ?? []
            : current.chosenMessages).joined(separator: "\n")
        workspace.editingID = current.id
    }
}

struct MobileReviewCard: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var cicada: CicadaModel
    @EnvironmentObject private var workspace: ReplyWorkspace
    @State private var copiedRecordText: String? = nil
    let card: CicadaCard
    let onOpenEditor: (CicadaCard) -> Void
    let onReplay: (CicadaCard) -> Void
    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 5) {
                    Text(card.contactName).font(.headline)
                    Text(card.incoming).font(.subheadline).foregroundStyle(MobileTheme.muted)
                        .fixedSize(horizontal: false, vertical: true).textSelection(.enabled)
                }
                Spacer()
                Group {
                    if card.state == "ready" && cicada.running && !ProcessInfo.processInfo.arguments.contains("--ui-testing") {
                        TimelineView(.periodic(from: .now, by: 0.2)) { _ in
                            Text(cicada.countdownLabel(for: card))
                        }
                    } else {
                        Text(card.state == "ready" ? cicada.countdownLabel(for: card)
                             : card.displayStatus(running: cicada.running, isDemo: cicada.isDemo))
                    }
                }.font(.caption.weight(.medium)).foregroundStyle(MobileTheme.gold)
                    .multilineTextAlignment(.trailing)
            }
            if ["ready", "editing", "paused"].contains(card.state) {
                HStack {
                    Button(card.state == "editing" ? "继续编辑" : "接手编辑") { beginEditing() }
                        .buttonStyle(.borderedProminent).foregroundStyle(.black)
                        .disabled(cicada.isBusy(for: card.id) ||
                                  (card.state != "editing" && (!cicada.running || !card.isActionable)))
                        .accessibilityIdentifier("review-hold-" + card.id)
                    Spacer()
                    Button("取消本条", role: .destructive) { Task { await cicada.cancel(cardID: card.id) } }
                        .disabled(cicada.isBusy(for: card.id)).accessibilityIdentifier("review-cancel-" + card.id)
                }
                ForEach(card.candidates) { candidate in candidateRow(candidate) }
            } else {
                if let record = workspace.record(for: card) {
                    recordView(title: record.title, text: record.text)
                } else if card.state == "submitting" {
                    ForEach(Array(card.chosenMessages.enumerated()), id: \.offset) { _, message in
                        Text(message).font(.subheadline).padding(12).frame(maxWidth: .infinity, alignment: .leading)
                            .background(MobileTheme.gold.opacity(0.08), in: RoundedRectangle(cornerRadius: 12))
                    }
                }
                if !card.error.isEmpty {
                    Text(card.error).font(.caption).foregroundStyle(.orange)
                }
                if card.state == "error", !cicada.isDemo {
                    Text("请先到微信核对发送结果，再决定是否手动发送。")
                        .font(.caption).foregroundStyle(MobileTheme.muted)
                }
                if ["sent", "error", "cancelled"].contains(card.state) {
                    Button { openFeedback() } label: { Label("这次，像不像我？", systemImage: "leaf") }
                        .font(.subheadline).accessibilityIdentifier("review-feedback-" + card.id)
                }
                if model.canReplayDemoReply(card) {
                    Button { onReplay(card) } label: {
                        Label("再练这条", systemImage: "arrow.counterclockwise")
                            .font(.subheadline).frame(minHeight: 44)
                    }.accessibilityIdentifier("review-replay-" + card.id)
                }
                if model.canSavePracticeReply(card) {
                    Button {
                        _ = model.setPracticeSaved(card.id, saved: !card.isSavedForPractice)
                    } label: {
                        Label(card.isSavedForPractice ? "移出练习清单" : "加入练习清单",
                              systemImage: card.isSavedForPractice ? "bookmark.fill" : "bookmark")
                            .font(.subheadline).frame(minHeight: 44)
                    }.disabled(model.isBusy).accessibilityIdentifier("practice-bookmark-" + card.id)
                }
            }
        }.mobileSurface().accessibilityElement(children: .contain)
            .accessibilityIdentifier("review-card-" + card.id)
    }

    private func candidateRow(_ candidate: CicadaCandidate) -> some View {
        let isDefault = card.selectedID == candidate.id
        let title = isDefault ? "默认候选" : "换一种说法"
        let sendTitle = cicada.isDemo ? "模拟发送" : "发送这版"
        return VStack(alignment: .leading, spacing: 4) {
            HStack {
                Text(title).font(.caption).foregroundStyle(MobileTheme.muted)
                Spacer()
                Button {
                    Task { await cicada.choose(cardID: card.id, candidateID: candidate.id, expectedRevision: card.revision) }
                } label: {
                    Text(sendTitle).frame(minWidth: 44, minHeight: 44)
                }.buttonStyle(.plain).foregroundStyle(MobileTheme.gold)
                    .disabled(!cicada.canSendManually(card) || cicada.isBusy(for: card.id))
                    .accessibilityLabel("\(sendTitle)：\(title)，\(candidate.messages.joined(separator: "，"))")
                    .accessibilityIdentifier("review-candidate-" + candidate.id)
            }
            ForEach(Array(candidate.messages.enumerated()), id: \.offset) { _, message in
                Text(message).font(.subheadline).foregroundStyle(.primary)
                    .fixedSize(horizontal: false, vertical: true).textSelection(.enabled)
            }
        }.padding(.horizontal, 14).padding(.bottom, 14)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(MobileTheme.gold.opacity(isDefault ? 0.10 : 0.035), in: RoundedRectangle(cornerRadius: 14))
    }

    private func recordView(title: String, text: String) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack {
                Text(title).font(.caption).foregroundStyle(MobileTheme.muted)
                Spacer()
                Button {
                    guard let current = cicada.cards.first(where: {
                        $0.id == card.id && $0.peer == card.peer && $0.revision == card.revision
                    }), let record = workspace.record(for: current),
                        record.title == title, record.text == text else { return }
                    UIPasteboard.general.string = record.text
                    copiedRecordText = record.text
                } label: {
                    Label(copiedRecordText == text ? "已复制" : "复制",
                          systemImage: copiedRecordText == text ? "checkmark" : "doc.on.doc")
                        .font(.subheadline).frame(minHeight: 44)
                }.buttonStyle(.plain).foregroundStyle(MobileTheme.gold)
                    .accessibilityIdentifier("review-copy-" + card.id)
            }
            Text(text).font(.subheadline).fixedSize(horizontal: false, vertical: true).textSelection(.enabled)
        }.padding(.horizontal, 14).padding(.bottom, 14)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(MobileTheme.gold.opacity(0.08), in: RoundedRectangle(cornerRadius: 14))
    }

    private func beginEditing() {
        let request = workspace.beginEditingRequest()
        Task { @MainActor in
            guard let current = cicada.cards.first(where: { $0.id == card.id }) else { return }
            let held = current.state == "editing" ? true : await cicada.beginEditing(cardID: current.id)
            guard held, workspace.ownsEditingRequest(request),
                  let latest = cicada.cards.first(where: { $0.id == current.id && $0.state == "editing" }) else { return }
            onOpenEditor(latest)
        }
    }

    private func openFeedback() {
        workspace.openFeedback(id: card.id, cards: cicada.cards, feedback: cicada.feedback)
    }
}

struct MobileReplyEditor: View {
    @EnvironmentObject private var cicada: CicadaModel
    @EnvironmentObject private var workspace: ReplyWorkspace
    @EnvironmentObject private var draftRevisions: MobileDraftRevisions
    @FocusState private var focused: Bool
    private var card: CicadaCard? { cicada.cards.first { $0.id == workspace.editingID } }
    private var changed: Bool {
        guard let card else { return true }
        return draftRevisions.revisions[card.id] != card.revision
    }
    var body: some View {
        let draft = ReplyDraft(text: workspace.editText)
        NavigationStack {
            Group {
            if let card {
                ScrollView {
                    VStack(alignment: .leading, spacing: 18) {
                        Label("已接手，倒计时暂停", systemImage: "pause.circle.fill").foregroundStyle(MobileTheme.gold)
                        Text(card.contactName).font(.headline)
                        Text(card.incoming).font(.subheadline).foregroundStyle(MobileTheme.muted)
                        TextEditor(text: Binding(get: { workspace.editText }, set: {
                            workspace.editText = $0; workspace.editDrafts[card.id] = $0
                        })).font(.body).focused($focused).frame(minHeight: 220)
                            .padding(10).background(MobileTheme.surface, in: RoundedRectangle(cornerRadius: 16))
                            .accessibilityIdentifier("reply-editor").disabled(cicada.isBusy(for: card.id))
                        draftPreview(draft)
                        if cicada.isDemo, let previous = card.previousPracticeReply, !previous.isEmpty {
                            DisclosureGroup("对照上次回复") {
                                VStack(alignment: .leading, spacing: 10) {
                                    ForEach(Array(previous.enumerated()), id: \.offset) { _, message in
                                        Text(message).font(.subheadline)
                                            .fixedSize(horizontal: false, vertical: true).textSelection(.enabled)
                                    }
                                    Button("用上次回复") {
                                        workspace.restoreCandidate(cardID: card.id, messages: previous)
                                    }.font(.subheadline).disabled(cicada.isBusy(for: card.id))
                                        .accessibilityIdentifier("reply-use-previous")
                                }.padding(.top, 10)
                            }.accessibilityIdentifier("reply-previous-practice")
                        }
                        DisclosureGroup("回看本条候选") {
                            VStack(alignment: .leading, spacing: 16) {
                                ForEach(Array(card.candidates.enumerated()), id: \.element.id) { index, candidate in
                                    VStack(alignment: .leading, spacing: 8) {
                                        Text("候选 \(index + 1)").font(.caption).foregroundStyle(MobileTheme.muted)
                                        Text(candidate.messages.joined(separator: "\n")).font(.subheadline)
                                        Button("恢复为这条候选") { workspace.restoreCandidate(cardID: card.id, messages: candidate.messages) }
                                            .font(.caption).disabled(cicada.isBusy(for: card.id))
                                    }
                                }
                            }.padding(.top, 12)
                        }.accessibilityIdentifier("reply-original-candidates")
                        if workspace.canUndoCandidateRestore(cardID: card.id) {
                            Button("撤销恢复，找回刚才的草稿") { workspace.undoCandidateRestore(cardID: card.id) }
                                .font(.subheadline).disabled(cicada.isBusy(for: card.id))
                                .accessibilityIdentifier("reply-undo-restore")
                        }
                        if changed {
                            Text("这条候选版本已变化。你的草稿仍保留，请先核对当前来信与候选。").font(.callout).foregroundStyle(.orange)
                            Button("保留草稿，以当前候选版本为基准") {
                                draftRevisions.capture(cardID: card.id, revision: card.revision)
                            }.font(.subheadline).accessibilityIdentifier("reply-rebase")
                        }
                        Button("确认此回复") { submit(card, draft: draft) }
                            .buttonStyle(.borderedProminent).foregroundStyle(.black)
                            .disabled(cannotSubmit(card, draft: draft))
                            .accessibilityIdentifier("reply-submit")
                        if !cicada.canSendManually(card) && !cicada.running {
                            Text("回复已暂停。恢复运行后可以确认回复。").font(.caption).foregroundStyle(MobileTheme.muted)
                        }
                    }.padding(22).mobilePage()
                }.scrollDismissesKeyboard(.interactively)
                    .navigationTitle("接手回复").navigationBarTitleDisplayMode(.inline)

            } else { ContentUnavailableView("候选已更新", systemImage: "arrow.clockwise") }
            }
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("保留并关闭") { workspace.cancelPendingEditingRequest(); workspace.editingID = nil }.accessibilityIdentifier("reply-close") }
                ToolbarItem(placement: .confirmationAction) {
                    if let card {
                        Button("确认回复") { submit(card, draft: draft) }.disabled(cannotSubmit(card, draft: draft))
                            .accessibilityIdentifier("reply-submit-top")
                    }
                }
                ToolbarItemGroup(placement: .keyboard) {
                    Spacer()
                    Button("收起键盘") { focused = false }.accessibilityIdentifier("reply-keyboard-dismiss")
                }
            }
        }
        .background(MobileTheme.background)
    }
    @ViewBuilder
    private func draftPreview(_ draft: ReplyDraft) -> some View {
        if let issue = draft.issue {
            Text(issue).font(.caption).foregroundStyle(.orange)
                .accessibilityIdentifier("reply-draft-issue")
        } else {
            DisclosureGroup("分条预览 · \(draft.messages.count) 条") {
                VStack(alignment: .leading, spacing: 10) {
                    ForEach(Array(draft.messages.enumerated()), id: \.offset) { index, message in
                        HStack(alignment: .top, spacing: 10) {
                            Text("\(index + 1).").monospacedDigit().foregroundStyle(MobileTheme.muted)
                            Text(message).fixedSize(horizontal: false, vertical: true).textSelection(.enabled)
                        }
                    }
                }.font(.subheadline).padding(.top, 10)
            }.accessibilityIdentifier("reply-draft-preview")
            Text("每行是一条消息，空行会忽略。").font(.caption).foregroundStyle(MobileTheme.muted)
        }
    }

    private func cannotSubmit(_ card: CicadaCard, draft: ReplyDraft) -> Bool {
        !cicada.canSendManually(card) || cicada.isBusy(for: card.id) || changed || card.state != "editing"
            || draft.issue != nil
    }
    private func submit(_ card: CicadaCard, draft: ReplyDraft) {
        guard !cannotSubmit(card, draft: draft) else { return }
        let submittedID = card.id
        let submittedRevision = card.revision
        let submittedText = workspace.editText
        let submittedMessages = draft.messages
        Task { @MainActor in
            guard workspace.editingID == submittedID, workspace.editText == submittedText,
                  draftRevisions.revisions[submittedID] == submittedRevision,
                  cicada.cards.first(where: { $0.id == submittedID })?.revision == submittedRevision else { return }
            if await cicada.submitEdit(cardID: submittedID, messages: submittedMessages) {
                draftRevisions.remove(cardID: submittedID)
                if workspace.editingID == submittedID { workspace.editingID = nil }
            }
        }
    }
}

func mobileMessageLines(_ text: String) -> [String] {
    text.components(separatedBy: .newlines).map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }.filter { !$0.isEmpty }
}
