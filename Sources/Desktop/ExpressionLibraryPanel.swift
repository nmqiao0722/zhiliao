import SwiftUI

struct ExpressionLibraryPanel: View {
    @ObservedObject var app: AppModel
    @ObservedObject var model: CicadaModel
    @ObservedObject var workspace: ReplyWorkspace
    let requestEditingFocus: () -> Void
    let showReplies: () -> Void
    var scopeSelection: Binding<ExpressionLibraryScope>? = nil
    @State private var scope: ExpressionLibraryScope = .all
    @State private var status: ExpressionLibraryStatus = .all
    @State private var search = ""
    @State private var deleting: String?

    private var rows: [CicadaFeedback] {
        ExpressionLibrary.rows(feedback: model.feedback, scope: currentScope.wrappedValue, status: status, search: search)
    }

    private var currentScope: Binding<ExpressionLibraryScope> { scopeSelection ?? $scope }

    private struct Peer: Identifiable { let id: String; let name: String }
    private var peers: [Peer] {
        var ids = Set(model.feedback.map(\.peer))
        if case let .peer(id) = currentScope.wrappedValue { ids.insert(id) }
        return ids.map { id in
            Peer(id: id, name: app.contact(id)?.name ?? model.feedback.first(where: { $0.peer == id })?.contactName ?? "此前的联系人")
        }.sorted { $0.name.localizedStandardCompare($1.name) == .orderedAscending }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            if let id = workspace.feedbackID {
                editor(id: id)
            } else {
                library
            }
        }
        .confirmationDialog("删除这条表达记录？", isPresented: Binding(get: { deleting != nil }, set: { if !$0 { deleting = nil } })) {
            Button("删除这条记录", role: .destructive) {
                guard let id = deleting else { return }
                deleting = nil
                Task { _ = await model.removeFeedback(id: id) }
            }
            Button("保留", role: .cancel) { deleting = nil }
        } message: {
            Text("暂时不用的话，也可以停用，保留改稿和来源。")
        }
    }

    private var library: some View {
        VStack(alignment: .leading, spacing: 12) {
            if case let .peer(id) = currentScope.wrappedValue {
                Text("\(app.contact(id)?.name ?? "联系人")的表达").font(.headline)
                Text("显示这位联系人的表达以及通用表达。")
                    .font(.caption).foregroundStyle(PetTheme.muted)
            } else {
                Text("我的表达库").font(.headline)
            }
            Text("\(ExpressionLibrary.rows(feedback: model.feedback, scope: currentScope.wrappedValue, status: .active).count) 条参考中 · 仅收录你认可的改稿")
                .font(.caption).foregroundStyle(PetTheme.muted)
            Picker("状态", selection: $status) {
                ForEach(ExpressionLibraryStatus.allCases) { value in Text(value.title).tag(value) }
            }.pickerStyle(.segmented).accessibilityIdentifier("expression-status-filter")
            Picker("适用于", selection: currentScope) {
                Text("全部联系人").tag(ExpressionLibraryScope.all)
                Text("通用表达").tag(ExpressionLibraryScope.general)
                ForEach(peers) { peer in Text(peer.name).tag(ExpressionLibraryScope.peer(peer.id)) }
            }.accessibilityIdentifier("expression-peer-filter")
            TextField("搜索原话或改稿", text: $search).textFieldStyle(.roundedBorder)
                .accessibilityIdentifier("expression-search")
            if rows.isEmpty {
                Text(model.feedback.isEmpty ? "回复后点“这句像不像我”，确认改稿就会出现在这里。" : "这个范围还没有匹配记录，试试其他筛选。")
                    .font(.subheadline).foregroundStyle(PetTheme.muted).padding(.vertical, 12)
                Button("看看最近回复", action: showReplies).foregroundStyle(PetTheme.gold)
            } else {
                LazyVStack(alignment: .leading, spacing: 12) {
                    ForEach(rows) { row in expressionRow(row) }
                }
            }
        }
    }

    private func expressionRow(_ row: CicadaFeedback) -> some View {
        VStack(alignment: .leading, spacing: 9) {
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 4) {
                    Text(row.contactName ?? app.contact(row.peer)?.name ?? "此前的联系人").font(.subheadline.weight(.medium))
                    Text("\(row.tagLabel) · \(row.scope == "general" ? "通用表达" : "仅这个联系人")")
                        .font(.caption).foregroundStyle(PetTheme.muted)
                }
                Spacer()
                Text(row.rewrite.isEmpty ? "仅反馈" : (row.isEnabled ? "参考中" : "已停用"))
                    .font(.caption2).foregroundStyle(row.isActiveExample ? Color.green : PetTheme.muted)
            }
            ForEach(Array(row.rewrite.enumerated()), id: \.offset) { _, text in
                Text(text).font(.subheadline).textSelection(.enabled)
            }
            if let input = row.sourceIncoming, !input.isEmpty {
                DisclosureGroup("当时的来信与回复") {
                    Text("对方：\(input)").foregroundStyle(PetTheme.muted)
                    ForEach(Array((row.sourceMessages ?? []).enumerated()), id: \.offset) { _, text in Text(text) }
                }.font(.caption).textSelection(.enabled)
            }
            HStack(spacing: 14) {
                Button("编辑") {
                    workspace.openFeedback(id: row.id, cards: model.cards, feedback: model.feedback)
                    requestEditingFocus()
                }.disabled(model.isBusy(for: row.id) || !canEdit(row))
                    .accessibilityIdentifier("edit-expression-\(row.id)")
                if !row.rewrite.isEmpty && (model.isDemo || row.enabled != nil) {
                    Button(row.isEnabled ? "停用" : "重新启用") {
                        Task { _ = await model.setFeedbackEnabled(id: row.id, enabled: !row.isEnabled) }
                    }.disabled(model.isBusy(for: row.id))
                        .accessibilityIdentifier("toggle-expression-\(row.id)")
                }
                Spacer()
                Button("删除") { deleting = row.id }.disabled(model.isBusy(for: row.id))
                    .accessibilityIdentifier("remove-expression-\(row.id)")
            }.font(.caption).foregroundStyle(PetTheme.gold)
        }.padding(12).frame(maxWidth: .infinity, alignment: .leading)
            .background(.white.opacity(0.035), in: RoundedRectangle(cornerRadius: 12))
            .accessibilityIdentifier("expression-\(row.id)")
    }

    private func canEdit(_ row: CicadaFeedback) -> Bool {
        model.cards.contains { $0.id == row.id && ["sent", "cancelled", "error"].contains($0.state) } || row.sourceRevision != nil
    }

    private func sourceRevision(_ id: String) -> Int? {
        model.cards.first(where: { $0.id == id })?.revision ?? model.feedback.first(where: { $0.id == id })?.sourceRevision
    }

    private func editorIsCurrent(_ id: String) -> Bool {
        workspace.feedbackID == id && sourceRevision(id) != nil &&
        sourceRevision(id) == workspace.feedbackSourceRevision &&
        model.feedback.first(where: { $0.id == id })?.revision == workspace.feedbackRevision
    }

    private func editor(id: String) -> some View {
        let card = model.cards.first { $0.id == id }
        let row = model.feedback.first { $0.id == id }
        let contact = card?.contactName ?? row?.contactName ?? "此前的联系人"
        let input = card?.incoming ?? row?.sourceIncoming ?? ""
        return VStack(alignment: .leading, spacing: 11) {
            HStack {
                Text("改一句，更像你").font(.headline)
                Spacer()
                Button("返回表达库") { workspace.clearFeedback() }
            }
            Text(contact).font(.subheadline).foregroundStyle(PetTheme.gold)
            if !input.isEmpty { Text(input).font(.caption).foregroundStyle(PetTheme.muted).textSelection(.enabled) }
            if let original = row?.sourceMessages, !original.isEmpty {
                DisclosureGroup("对照当时的回复") {
                    ForEach(Array(original.enumerated()), id: \.offset) { _, text in Text(text).font(.caption).textSelection(.enabled) }
                }.font(.caption)
            }
            if !editorIsCurrent(id) {
                Text("这条记录有更新。你的改稿仍保留，请先对照最新内容。")
                    .font(.caption).foregroundStyle(.orange)
                Button("已对照最新内容，保留当前改稿") {
                    workspace.rebaseFeedback(cards: model.cards, feedback: model.feedback)
                }.font(.caption).foregroundStyle(PetTheme.gold)
            }
            Picker("问题", selection: $workspace.tag) {
                ForEach(["not_me", "too_preachy", "too_long", "repetitive", "good"], id: \.self) { key in
                    Text(CicadaFeedback.tagLabels[key] ?? key).tag(key)
                }
            }
            TextEditor(text: $workspace.rewrite).frame(minHeight: 130).scrollContentBackground(.hidden)
                .padding(8).background(.white.opacity(0.05), in: RoundedRectangle(cornerRadius: 10))
                .accessibilityLabel("本人认可的改稿，每行一条")
                .disabled(model.isBusy(for: id))
            Toggle("作为通用表达参考", isOn: $workspace.general).font(.caption)
            Toggle(workspace.rewrite.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                   ? "确认只记录问题，不学习模型原话" : "这是我认可的说法，可用于后续参考", isOn: $workspace.approved)
                .font(.caption).accessibilityIdentifier("expression-approve")
            Button("保存反馈") { save(id: id) }
                .disabled(!workspace.approved || model.isBusy(for: id) || !editorIsCurrent(id))
                .foregroundStyle(PetTheme.gold).accessibilityIdentifier("expression-save")
        }
    }

    private func save(id: String) {
        let submittedText = workspace.rewrite
        let submittedTag = workspace.tag
        let submittedGeneral = workspace.general
        let submittedSession = workspace.feedbackEditingSession
        let parts = submittedText.components(separatedBy: .newlines)
            .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }.filter { !$0.isEmpty }
        Task { @MainActor in
            guard editorIsCurrent(id), workspace.approved, workspace.feedbackEditingSession == submittedSession else { return }
            if await model.recordFeedback(cardID: id, tag: submittedTag, rewrite: parts,
                                          scope: submittedGeneral ? "general" : "peer", approved: true),
               workspace.feedbackID == id, workspace.feedbackEditingSession == submittedSession, workspace.rewrite == submittedText,
               workspace.tag == submittedTag, workspace.general == submittedGeneral {
                workspace.clearFeedback()
            }
        }
    }
}
