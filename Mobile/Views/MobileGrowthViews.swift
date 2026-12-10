import SwiftUI

struct MobileGrowthView: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var cicada: CicadaModel
    @EnvironmentObject private var workspace: ReplyWorkspace
    @State private var search = ""
    @State private var status = ExpressionLibraryStatus.all
    @State private var appliesTo = "all"
    var peer: String? = nil
    private var rows: [CicadaFeedback] {
        let scope: ExpressionLibraryScope = peer.map(ExpressionLibraryScope.peer)
            ?? (appliesTo == "all" ? .all : (appliesTo == "general" ? .general : .peer(appliesTo)))
        return ExpressionLibrary.rows(feedback: cicada.feedback, scope: scope, status: status, search: search)
    }
    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 18) {
                if let peer {
                    Text("\(model.contact(peer)?.name ?? "联系人")的表达").font(.headline)
                    Text("显示这位联系人的表达以及通用表达。")
                        .font(.subheadline).foregroundStyle(MobileTheme.muted)
                }
                Text("只有你明确认可的改写，才会成为语气参考。原始来信与回复保留在同一条记录里，随时可以停用或删除。")
                    .font(.subheadline).foregroundStyle(MobileTheme.muted)
                Picker("筛选", selection: $status) {
                    ForEach(ExpressionLibraryStatus.allCases) { value in Text(value.title).tag(value) }
                }.pickerStyle(.segmented)
                if peer == nil {
                    Picker("适用于", selection: $appliesTo) {
                        Text("全部联系人").tag("all")
                        Text("通用参考").tag("general")
                        ForEach(model.contacts) { person in Text(person.name).tag(person.id) }
                    }.accessibilityIdentifier("feedback-contact-filter")
                }
                if rows.isEmpty {
                    ContentUnavailableView("还没有语气记录", systemImage: "leaf", description: Text("在回复记录里告诉智了，哪里像你，哪里需要调整。"))
                }
                ForEach(rows) { row in
                    VStack(alignment: .leading, spacing: 14) {
                        HStack {
                            Text(row.contactName ?? model.contact(row.peer)?.name ?? "联系人").font(.headline)
                            Spacer()
                            Text(row.scope == "general" ? "通用" : "仅此联系人").font(.caption).foregroundStyle(MobileTheme.muted)
                        }
                        Label(row.tagLabel, systemImage: row.isEnabled ? "leaf" : "pause.circle")
                            .font(.caption).foregroundStyle(MobileTheme.gold)
                        if let incoming = row.sourceIncoming, !incoming.isEmpty {
                            Text("来信 · " + incoming).font(.caption).foregroundStyle(MobileTheme.muted)
                        }
                        if let source = row.sourceMessages, !source.isEmpty {
                            Text("原回复 · " + source.joined(separator: "\n")).font(.caption).foregroundStyle(MobileTheme.muted)
                        }
                        if !row.rewrite.isEmpty { Text(row.rewrite.joined(separator: "\n")).font(.subheadline).textSelection(.enabled) }
                        else { Text("仅记录评价，不作为个人表达范例。").font(.caption).foregroundStyle(MobileTheme.muted) }
                        HStack {
                            Button("编辑") {
                                workspace.openFeedback(id: row.id, cards: cicada.cards, feedback: cicada.feedback)
                            }.accessibilityIdentifier("feedback-edit-" + row.id)
                                .disabled(row.sourceRevision == nil && !cicada.cards.contains { $0.id == row.id })
                            if row.enabled != nil || cicada.isDemo {
                                Button(row.isEnabled ? "停用" : "启用") { Task { _ = await cicada.setFeedbackEnabled(id: row.id, enabled: !row.isEnabled) } }
                                    .accessibilityIdentifier("feedback-toggle-" + row.id)
                            }
                            Spacer()
                            Button("删除", role: .destructive) { Task { _ = await cicada.removeFeedback(id: row.id) } }
                                .accessibilityIdentifier("feedback-delete-" + row.id)
                        }.font(.subheadline).disabled(cicada.isBusy(for: row.id))
                    }.mobileSurface()
                }
            }.padding(22).mobilePage()
        }.background(MobileTheme.background).navigationTitle("成长").navigationBarTitleDisplayMode(.inline)
            .searchable(text: $search, prompt: "搜索来信、联系人或改写")
    }
}

struct MobileFeedbackEditor: View {
    @EnvironmentObject private var cicada: CicadaModel
    @EnvironmentObject private var workspace: ReplyWorkspace
    @State private var saving = false
    private var card: CicadaCard? { cicada.cards.first { $0.id == workspace.feedbackID } }
    private var existing: CicadaFeedback? { cicada.feedback.first { $0.id == workspace.feedbackID } }
    private var changed: Bool {
        workspace.feedbackRevision != existing?.revision ||
        workspace.feedbackSourceRevision != (card?.revision ?? existing?.sourceRevision)
    }
    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 18) {
                    if let incoming = card?.incoming ?? existing?.sourceIncoming {
                        Text("当时的来信").font(.caption).foregroundStyle(MobileTheme.muted)
                        Text(incoming).font(.subheadline)
                    }
                    let source = card?.chosenMessages ?? existing?.sourceMessages ?? []
                    if !source.isEmpty {
                        Text("原回复").font(.caption).foregroundStyle(MobileTheme.muted)
                        Text(source.joined(separator: "\n")).font(.subheadline)
                    }
                    Picker("这次的感受", selection: $workspace.tag) {
                        ForEach(["not_me", "too_long", "too_preachy", "repetitive", "good"], id: \.self) { tag in
                            Text(CicadaFeedback.tagLabels[tag] ?? tag).tag(tag)
                        }
                    }
                    Text("换成你的说法").font(.headline)
                    TextEditor(text: $workspace.rewrite).font(.body).frame(minHeight: 170).padding(10)
                        .background(MobileTheme.surface, in: RoundedRectangle(cornerRadius: 16))
                        .accessibilityIdentifier("feedback-rewrite")
                    Text("可以留空，只记录评价。每行一条，最多 3 条。")
                        .font(.caption).foregroundStyle(MobileTheme.muted)
                    Toggle("也用于其他联系人", isOn: $workspace.general)
                    Toggle(workspace.rewrite.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                        ? "我确认保存这条评价" : "我认可这份改写，作为表达参考", isOn: $workspace.approved)
                        .accessibilityIdentifier("feedback-approved")
                    if changed {
                        Text("这条记录已更新。你的改写仍保留，请先核对原回复与当前版本。").font(.caption).foregroundStyle(.orange)
                        Button("保留改写，以当前记录为基准") {
                            workspace.rebaseFeedback(cards: cicada.cards, feedback: cicada.feedback)
                        }.font(.subheadline)
                    }
                    Button("保存语气记录") {
                        guard let id = workspace.feedbackID, !changed else { return }
                        let submittedFeedbackRevision = workspace.feedbackRevision
                        let submittedSourceRevision = workspace.feedbackSourceRevision
                        let rewrite = mobileMessageLines(workspace.rewrite)
                        let tag = workspace.tag
                        let scope = workspace.general ? "general" : "peer"
                        let approved = workspace.approved
                        let submittedText = workspace.rewrite
                        let submittedSession = workspace.feedbackEditingSession
                        saving = true
                        Task { @MainActor in
                            let currentCard = cicada.cards.first { $0.id == id }
                            let currentFeedback = cicada.feedback.first { $0.id == id }
                            guard workspace.feedbackID == id,
                                  workspace.feedbackEditingSession == submittedSession,
                                  submittedFeedbackRevision == currentFeedback?.revision,
                                  submittedSourceRevision == (currentCard?.revision ?? currentFeedback?.sourceRevision),
                                  workspace.feedbackRevision == submittedFeedbackRevision,
                                  workspace.feedbackSourceRevision == submittedSourceRevision else { saving = false; return }
                            if await cicada.recordFeedback(cardID: id, tag: tag, rewrite: rewrite, scope: scope, approved: approved) {
                                if workspace.feedbackID == id, workspace.feedbackEditingSession == submittedSession,
                                   workspace.rewrite == submittedText, workspace.tag == tag,
                                   (workspace.general ? "general" : "peer") == scope { workspace.clearFeedback() }
                            }
                            saving = false
                        }
                    }.buttonStyle(.borderedProminent).foregroundStyle(.black)
                        .disabled(!workspace.approved || saving || changed || cicada.isBusy(for: workspace.feedbackID ?? ""))
                        .accessibilityIdentifier("feedback-save")
                    if let notice = cicada.notice { Text(notice).font(.caption).foregroundStyle(.orange) }
                }.disabled(saving).padding(22).mobilePage()
            }.navigationTitle("让智了更像你").navigationBarTitleDisplayMode(.inline)
                .toolbar { ToolbarItem(placement: .cancellationAction) { Button("关闭") { workspace.clearFeedback() } } }
        }
    }
}
