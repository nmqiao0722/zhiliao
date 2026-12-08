import Foundation

enum CloudFailure: Error, LocalizedError, Equatable {
    case invalidURL, invalidToken, unauthorized, redirect, invalidResponse, unavailable
    case server(String)
    case keychain

    var errorDescription: String? {
        switch self {
        case .invalidURL: return "请输入有效的 HTTPS 服务根地址，不要附带账号、密码、参数或路径。"
        case .invalidToken: return "控制令牌格式不正确，请使用服务器生成的控制令牌。"
        case .unauthorized: return "控制令牌不正确或已失效，请重新输入。"
        case .redirect: return "服务地址发生跳转，请填写最终的 HTTPS 地址后重试。"
        case .invalidResponse: return "服务返回的数据与 R10 控制接口不一致，请核对服务地址。"
        case .unavailable: return "暂时无法连接云端，请检查网络与服务地址后重试。"
        case .keychain: return "无法安全保存控制令牌，请解锁设备后重试。"
        case .server(let code):
            switch code {
            case "cicada_changed", "cicada_not_ready": return "这条候选已更新或已发送，请刷新后核对；你的编辑稿不会自动覆盖新消息。"
            case "cicada_feedback_changed": return "这条表达已被更新，请刷新后再保存；你的改稿可以继续保留。"
            case "cicada_stopped": return "自动回复已暂停，请先核对运行状态。"
            case "cicada_unavailable": return "这条消息暂时无法操作，请刷新后核对。"
            case "cicada_snapshot_capacity": return "未处理候选超过当前显示上限，请先暂停自动回复并处理已有候选；系统没有丢弃这些消息。"
            case "invalid_cicada_messages", "invalid_cicada_feedback": return "请核对消息长度、条数和反馈内容。"
            case "binding_required": return "云端尚未绑定微信账号，请先在 R10 控制台完成登录与绑定。"
            case "model_key_missing": return "云端尚未配置模型密钥，请先在服务器完成配置。"
            case "contacts_required": return "请先勾选至少一位联系人。"
            case "wechat_not_connected", "auth_required": return "云端微信尚未登录或连接已断开，请在 R10 控制台核对。"
            case "contact_revision_conflict": return "云端联系人名单已变化，请刷新名单后重新勾选。"
            case "prompt_revision_conflict": return "云端提示词已变化，请保留编辑内容，刷新后再保存。"
            case "event_baseline_required", "event_cursor_expired": return "云端消息读取位置需要核对，请先在 R10 控制台处理。"
            case "stop_pending": return "上一轮回复正在结束，请稍等后重试。"
            case "invalid_prompt": return "提示词不能为空，且需少于 64 KB。"
            case "daemon_unavailable": return "云端微信服务暂时不可用，请稍后重试。"
            case "account_mismatch", "owner_mismatch", "account_identity_mismatch": return "云端账号身份无法核对，请在 R10 控制台检查绑定。"
            case "existing_bot_running": return "另一个机器人正在运行，请先暂停原版再启动一体版。"
            case "local_runtime_unavailable": return "当前构建未附带微信运行组件，可继续离线演示；开发者请先按接入说明准备组件。"
            case "local_python_unavailable": return "尚未找到可执行的 Python 运行环境，请在接入准备页重新检查。"
            case "local_worker_missing": return "微信连接程序不完整，请在接入准备页核对组件。"
            case "local_connection_closed": return "本机微信连接已关闭，请重新连接。"
            case "local_request_timeout": return "本机操作等待超时，请重新连接并核对当前微信状态。诊断编号：local_request_timeout"
            case "local_request_too_large": return "本机请求内容过长，请精简后重试。"
            case "startup_accessibility_denied": return "智了需要控制微信的辅助功能权限。请在系统设置中开启后重试。诊断编号：startup_accessibility_denied"
            default:
                if code.range(of: "^(native_|startup_|local_)[a-z0-9_]{1,64}$", options: .regularExpression) != nil {
                    return "本机微信操作未完成。诊断编号：\(code)"
                }
                return "云端暂时未完成这次操作，请刷新状态后重试。"
            }
        }
    }
}

struct CloudStatus: Codable, Equatable, Sendable {
    let version: String
    let mode: String
    let state: String
    let bound: Bool
    let selected: Int
    let counts: [String: Int]
    let code: String?
    let modelConfigured: Bool
    var message: String? = nil
    var progress: [ServiceProgress]? = nil
    var filehelperReceipt: FilehelperReceipt? = nil

    enum CodingKeys: String, CodingKey {
        case version, mode, state, bound, selected, counts, code, message, progress
        case modelConfigured = "model_configured"
        case filehelperReceipt = "filehelper_receipt"
    }
}

struct ServiceProgress: Codable, Equatable, Sendable {
    let code: String
    let message: String
    let time: TimeInterval
}

struct FilehelperReceipt: Codable, Equatable, Sendable {
    let verified: Bool
    let at: TimeInterval
}

struct CloudContact: Codable, Equatable, Sendable {
    let id: String
    let name: String
    let selected: Bool
    let unavailable: Bool?
}

struct CloudContacts: Codable, Equatable, Sendable {
    let items: [CloudContact]
    let revision: String
}

struct CloudPrompt: Codable, Equatable, Sendable {
    let prompt: String
    let revision: String
}

protocol CloudServing: Sendable {
    var baseURL: URL { get }
    func status() async throws -> CloudStatus
    func contacts() async throws -> CloudContacts
    func saveContacts(selected: [String], revision: String) async throws -> CloudContacts
    func prompt() async throws -> CloudPrompt
    func savePrompt(_ text: String, revision: String) async throws -> CloudPrompt
    func setRunning(_ enabled: Bool) async throws -> CloudStatus
    func cicadaSnapshot() async throws -> CicadaSnapshot
    func decideCicada(_ request: CicadaDecision) async throws -> CicadaSnapshot
    func saveCicadaFeedback(_ request: CicadaFeedbackRequest) async throws -> CicadaSnapshot
    func removeCicadaFeedback(id: String) async throws -> CicadaSnapshot
}

extension CloudServing {
    func cicadaSnapshot() async throws -> CicadaSnapshot { throw CloudFailure.server("not_found") }
    func decideCicada(_ request: CicadaDecision) async throws -> CicadaSnapshot { throw CloudFailure.server("not_found") }
    func saveCicadaFeedback(_ request: CicadaFeedbackRequest) async throws -> CicadaSnapshot { throw CloudFailure.server("not_found") }
    func removeCicadaFeedback(id: String) async throws -> CicadaSnapshot { throw CloudFailure.server("not_found") }
}

/// Authenticated control endpoints, including R12 candidate decisions; no unrestricted message-send API.
final class CloudClient: CloudServing, @unchecked Sendable {
    let baseURL: URL
    private let token: String
    private let session: URLSession
    private let redirectDelegate: RejectRedirects

    init(url: String, token: String, configuration: URLSessionConfiguration = .ephemeral) throws {
        baseURL = try Self.validatedBaseURL(url)
        self.token = try Self.validatedToken(token)
        let delegate = RejectRedirects()
        redirectDelegate = delegate
        configuration.urlCache = nil
        configuration.httpCookieStorage = nil
        configuration.urlCredentialStorage = nil
        configuration.requestCachePolicy = .reloadIgnoringLocalCacheData
        configuration.timeoutIntervalForRequest = 15
        configuration.timeoutIntervalForResource = 30
        session = URLSession(configuration: configuration, delegate: delegate, delegateQueue: nil)
    }

    deinit { session.invalidateAndCancel() }

    static func validatedBaseURL(_ raw: String) throws -> URL {
        let text = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, !text.contains(where: { $0.isWhitespace || $0.isNewline }),
              var parts = URLComponents(string: text),
              parts.scheme?.lowercased() == "https", let host = parts.host, !host.isEmpty,
              parts.user == nil, parts.password == nil, parts.query == nil, parts.fragment == nil,
              parts.path.isEmpty || parts.path == "/",
              parts.port == nil || (1...65535).contains(parts.port!),
              let url = parts.url, url.host != nil else { throw CloudFailure.invalidURL }
        parts.scheme = "https"
        parts.path = ""
        guard let result = parts.url else { throw CloudFailure.invalidURL }
        return result
    }

    static func validatedToken(_ raw: String) throws -> String {
        let token = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard (43...128).contains(token.utf8.count),
              token.utf8.allSatisfy({ (65...90).contains($0) || (97...122).contains($0) || (48...57).contains($0) || $0 == 45 || $0 == 95 })
        else { throw CloudFailure.invalidToken }
        return token
    }

    func status() async throws -> CloudStatus {
        let value: CloudStatus = try await request("status")
        guard value.mode == "cloud_protocol", !value.version.isEmpty,
              ["running", "stopping", "stopped"].contains(value.state), value.selected >= 0,
              value.counts.values.allSatisfy({ $0 >= 0 }) else { throw CloudFailure.invalidResponse }
        return value
    }

    func contacts() async throws -> CloudContacts {
        try validateContacts(await request("contacts"))
    }

    func saveContacts(selected: [String], revision: String) async throws -> CloudContacts {
        let body = ContactSelection(selected: selected, revision: revision)
        return try validateContacts(await request("contacts", body: JSONEncoder().encode(body)))
    }

    func prompt() async throws -> CloudPrompt {
        let value: CloudPrompt = try await request("prompt")
        guard !value.revision.isEmpty else { throw CloudFailure.invalidResponse }
        return value
    }

    func savePrompt(_ text: String, revision: String) async throws -> CloudPrompt {
        try await request("prompt", body: JSONEncoder().encode(PromptSelection(prompt: text, revision: revision)))
    }

    func setRunning(_ enabled: Bool) async throws -> CloudStatus {
        let value: CloudStatus = try await request(enabled ? "bot/start" : "bot/stop", body: Data("{}".utf8))
        guard value.mode == "cloud_protocol", ["running", "stopping", "stopped"].contains(value.state) else { throw CloudFailure.invalidResponse }
        return value
    }

    func cicadaSnapshot() async throws -> CicadaSnapshot { try await request("cicada") }
    func decideCicada(_ value: CicadaDecision) async throws -> CicadaSnapshot {
        try await request("cicada/decide", body: JSONEncoder().encode(value))
    }
    func saveCicadaFeedback(_ value: CicadaFeedbackRequest) async throws -> CicadaSnapshot {
        try await request("cicada/feedback", body: JSONEncoder().encode(value))
    }
    func removeCicadaFeedback(id: String) async throws -> CicadaSnapshot {
        try await request("cicada/feedback/remove", body: JSONEncoder().encode(["id": id]))
    }

    private func validateContacts(_ value: CloudContacts) throws -> CloudContacts {
        guard !value.revision.isEmpty, value.items.count <= 100_000,
              value.items.allSatisfy({ !$0.id.isEmpty && !$0.name.isEmpty }),
              Set(value.items.map(\.id)).count == value.items.count else { throw CloudFailure.invalidResponse }
        return value
    }

    private func request<Response: Decodable>(_ path: String, body: Data? = nil) async throws -> Response {
        var request = URLRequest(url: baseURL.appendingPathComponent("v1/" + path))
        request.httpMethod = body == nil ? "GET" : "POST"
        request.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        if let body {
            request.httpBody = body
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        do {
            let (data, response) = try await session.data(for: request)
            guard let response = response as? HTTPURLResponse else { throw CloudFailure.invalidResponse }
            if (300...399).contains(response.statusCode) { throw CloudFailure.redirect }
            if response.statusCode == 401 { throw CloudFailure.unauthorized }
            guard data.count <= 2_000_000 else { throw CloudFailure.invalidResponse }
            if !(200...299).contains(response.statusCode) {
                let value = try? JSONDecoder().decode(ErrorEnvelope.self, from: data)
                throw CloudFailure.server(value?.error ?? "operation_failed")
            }
            guard response.mimeType?.lowercased() == "application/json" else { throw CloudFailure.invalidResponse }
            guard let value = try? JSONDecoder().decode(Response.self, from: data) else { throw CloudFailure.invalidResponse }
            return value
        } catch let failure as CloudFailure {
            throw failure
        } catch is CancellationError {
            throw CancellationError()
        } catch {
            // Underlying URL errors can contain credentials or addresses. Never surface them.
            throw CloudFailure.unavailable
        }
    }

    private struct ContactSelection: Encodable { let selected: [String]; let revision: String }
    private struct PromptSelection: Encodable { let prompt: String; let revision: String }
    private struct ErrorEnvelope: Decodable { let error: String }
}

private final class RejectRedirects: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}
