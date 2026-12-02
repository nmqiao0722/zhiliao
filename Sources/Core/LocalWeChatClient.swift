import Foundation
import Darwin

/// Values returned by local-only maintenance operations. No backend error text is surfaced.
enum LocalJSONValue: Codable, Equatable, Sendable {
    case object([String: LocalJSONValue]), array([LocalJSONValue]), string(String)
    case number(Double), bool(Bool), null

    init(from decoder: Decoder) throws {
        let value = try decoder.singleValueContainer()
        if value.decodeNil() { self = .null }
        else if let decoded = try? value.decode(Bool.self) { self = .bool(decoded) }
        else if let decoded = try? value.decode(String.self) { self = .string(decoded) }
        else if let decoded = try? value.decode(Double.self) { self = .number(decoded) }
        else if let decoded = try? value.decode([String: LocalJSONValue].self) { self = .object(decoded) }
        else { self = .array(try value.decode([LocalJSONValue].self)) }
    }

    func encode(to encoder: Encoder) throws {
        var value = encoder.singleValueContainer()
        switch self {
        case .object(let item): try value.encode(item)
        case .array(let item): try value.encode(item)
        case .string(let item): try value.encode(item)
        case .number(let item): try value.encode(item)
        case .bool(let item): try value.encode(item)
        case .null: try value.encodeNil()
        }
    }

    var stringValue: String? { if case .string(let value) = self { return value }; return nil }
    var boolValue: Bool? { if case .bool(let value) = self { return value }; return nil }
    var numberValue: Double? { if case .number(let value) = self { return value }; return nil }
}

struct LocalOperationResult: Decodable, Equatable, Sendable {
    let values: [String: LocalJSONValue]
    var ok: Bool? { values["ok"]?.boolValue }
    var code: String? { values["code"]?.stringValue }
    var message: String? { values["message"]?.stringValue }

    init(from decoder: Decoder) throws {
        values = try decoder.singleValueContainer().decode([String: LocalJSONValue].self)
    }
}

/// A single owned Python runtime, reached only by stdio. It does not open a port or
/// connect a cloud service. Construction is cheap; the first explicit request launches it.
final class LocalWeChatClient: CloudServing, @unchecked Sendable {
    let baseURL: URL
    private let transport: LocalIPCTransport
    private let longOperationTimeout: TimeInterval

    init(runtimeURL: URL? = nil, executableURL: URL? = nil,
         requestTimeout: TimeInterval = 60, longOperationTimeout: TimeInterval = 120) throws {
        guard let runtime = runtimeURL ?? Bundle.main.resourceURL?.appendingPathComponent("Runtime", isDirectory: true),
              runtime.isFileURL, requestTimeout.isFinite, requestTimeout > 0,
              longOperationTimeout.isFinite, longOperationTimeout > 0 else {
            throw CloudFailure.server("local_runtime_unavailable")
        }
        let python = executableURL ?? Self.defaultExecutable(runtimeURL: runtime)
        let source = runtime.appendingPathComponent("src/zhiliao_local.py")
        guard python.isFileURL, FileManager.default.isExecutableFile(atPath: python.path),
              FileManager.default.fileExists(atPath: source.path) else {
            throw CloudFailure.server("local_runtime_unavailable")
        }
        baseURL = runtime
        self.longOperationTimeout = longOperationTimeout
        transport = LocalIPCTransport(runtime: runtime, python: python, source: source, timeout: requestTimeout)
    }

    /// Existing R8 installations already trust their original Python identity in
    /// Keychain. Use its byte-preserved venv on that machine while still running
    /// this App's Runtime/src. Other machines retain the bundled runtime.
    static func defaultExecutable(runtimeURL: URL,
                                  migrationProfileURL: URL = FileManager.default.homeDirectoryForCurrentUser
                                    .appendingPathComponent("Library/Application Support/Zhiliao-R8-Native/native-profile.json"),
                                  systemFrameworkURL: URL = URL(fileURLWithPath: "/Library/Frameworks/Python.framework/Versions/3.15/Python")) -> URL {
        let migration = runtimeURL.deletingLastPathComponent()
            .appendingPathComponent("AuthorizedRuntime/.venv/bin/python")
        if FileManager.default.fileExists(atPath: migrationProfileURL.path),
           FileManager.default.fileExists(atPath: systemFrameworkURL.path),
           FileManager.default.isExecutableFile(atPath: migration.path) {
            return migration
        }
        return runtimeURL.appendingPathComponent(".venv/bin/python")
    }

    deinit { transport.close() }

    /// Ends only this client's owned child. Pending requests finish with a safe error.
    /// EOF gives the backend time to stop its owned bot worker before bounded termination.
    func close() { transport.close() }

    func status() async throws -> CloudStatus { try validateStatus(await request("status")) }
    func contacts() async throws -> CloudContacts { try validateContacts(await request("contacts")) }

    func saveContacts(selected: [String], revision: String) async throws -> CloudContacts {
        try validateContacts(await request("contacts.save", body: ["selected": .array(selected.map(LocalJSONValue.string)), "revision": .string(revision)]))
    }

    func prompt() async throws -> CloudPrompt {
        let value: CloudPrompt = try await request("prompt")
        guard !value.revision.isEmpty else { throw CloudFailure.invalidResponse }
        return value
    }

    func savePrompt(_ text: String, revision: String) async throws -> CloudPrompt {
        let value: CloudPrompt = try await request("prompt.save", body: ["prompt": .string(text), "revision": .string(revision)])
        guard !value.revision.isEmpty else { throw CloudFailure.invalidResponse }
        return value
    }

    func setRunning(_ enabled: Bool) async throws -> CloudStatus {
        try validateStatus(await request(enabled ? "bot.start" : "bot.stop", timeout: longOperationTimeout))
    }

    func cicadaSnapshot() async throws -> CicadaSnapshot { try await request("cicada") }
    func decideCicada(_ value: CicadaDecision) async throws -> CicadaSnapshot {
        try await encodedRequest("cicada.decide", value: value)
    }
    func saveCicadaFeedback(_ value: CicadaFeedbackRequest) async throws -> CicadaSnapshot {
        try await encodedRequest("cicada.feedback", value: value)
    }
    func removeCicadaFeedback(id: String) async throws -> CicadaSnapshot {
        try await request("cicada.feedback.remove", body: ["id": .string(id)])
    }

    func selftest() async throws -> LocalOperationResult { try await request("selftest", timeout: longOperationTimeout) }
    func permissions() async throws -> LocalOperationResult { try await request("permissions") }
    func clear() async throws -> LocalOperationResult { try await request("clear") }

    func perform(action: String, body: [String: LocalJSONValue]? = nil,
                 timeout: TimeInterval? = nil) async throws -> LocalOperationResult {
        try await request(action, body: body, timeout: timeout)
    }

    private func validateStatus(_ value: CloudStatus) throws -> CloudStatus {
        guard value.mode == "local_wechat", !value.version.isEmpty,
              ["starting", "running", "stopping", "stopped"].contains(value.state),
              value.selected >= 0, value.counts.values.allSatisfy({ $0 >= 0 }) else {
            throw CloudFailure.invalidResponse
        }
        return value
    }

    private func validateContacts(_ value: CloudContacts) throws -> CloudContacts {
        guard !value.revision.isEmpty, value.items.count <= 100_000,
              value.items.allSatisfy({ !$0.id.isEmpty && !$0.name.isEmpty }),
              Set(value.items.map(\.id)).count == value.items.count else { throw CloudFailure.invalidResponse }
        return value
    }

    private func encodedRequest<Value: Encodable, Response: Decodable>(_ action: String, value: Value) async throws -> Response {
        let data = try JSONEncoder().encode(value)
        return try decode(await transport.request(action, body: data, timeout: nil))
    }

    private func request<Response: Decodable>(_ action: String, body: [String: LocalJSONValue]? = nil,
                                              timeout: TimeInterval? = nil) async throws -> Response {
        let data = try body.map { try JSONEncoder().encode($0) }
        return try decode(await transport.request(action, body: data, timeout: timeout))
    }

    private func decode<Response: Decodable>(_ data: Data) throws -> Response {
        guard let result = try? JSONDecoder().decode(Response.self, from: data) else { throw CloudFailure.invalidResponse }
        return result
    }
}

private final class LocalCancellation: @unchecked Sendable {
    private let lock = NSLock()
    private var cancelled = false
    func cancel() { lock.lock(); cancelled = true; lock.unlock() }
    var isCancelled: Bool { lock.lock(); defer { lock.unlock() }; return cancelled }
}

private final class LocalIPCTransport: @unchecked Sendable {
    private struct Pending {
        let token: UUID
        let timer: DispatchWorkItem
        let complete: (Result<Data, Error>) -> Void
    }
    private let queue = DispatchQueue(label: "cn.zhiliao.local.ipc.state")
    private let writer = DispatchQueue(label: "cn.zhiliao.local.ipc.writer")
    private let runtime: URL, python: URL, source: URL
    private let timeout: TimeInterval
    private let lineLimit = 2_000_000
    private var process: Process?
    private var input: FileHandle?
    private var output: FileHandle?
    private var errors: FileHandle?
    private var buffer = Data()
    private var pending: [Int: Pending] = [:]
    private var nextID = 1
    private var closed = false

    init(runtime: URL, python: URL, source: URL, timeout: TimeInterval) {
        self.runtime = runtime; self.python = python; self.source = source; self.timeout = timeout
    }

    func request(_ action: String, body: Data?, timeout override: TimeInterval?) async throws -> Data {
        let cancellation = LocalCancellation()
        let token = UUID()
        return try await withTaskCancellationHandler {
            try Task.checkCancellation()
            return try await withCheckedThrowingContinuation { continuation in
                queue.async {
                    guard !cancellation.isCancelled else { continuation.resume(throwing: CancellationError()); return }
                    guard !self.closed else { continuation.resume(throwing: CloudFailure.server("local_connection_closed")); return }
                    do {
                        guard action.range(of: "^[a-z][a-z0-9_.]{0,63}$", options: .regularExpression) != nil,
                              self.nextID < 9_007_199_254_740_991 else { throw CloudFailure.invalidResponse }
                        let interval = override ?? self.timeout
                        guard interval.isFinite, interval > 0 else { throw CloudFailure.invalidResponse }
                        var envelope: [String: Any] = ["id": self.nextID, "action": action]
                        if let body {
                            guard let object = try JSONSerialization.jsonObject(with: body) as? [String: Any] else { throw CloudFailure.invalidResponse }
                            envelope["body"] = object
                        }
                        var line = try JSONSerialization.data(withJSONObject: envelope)
                        guard line.count <= self.lineLimit else { throw CloudFailure.server("local_request_too_large") }
                        line.append(10)
                        try self.launchIfNeeded()
                        let id = self.nextID; self.nextID += 1
                        let timer = DispatchWorkItem { [weak self] in
                            guard let self, self.pending[id] != nil else { return }
                            // A timed-out mutation may still be executing. Retire the owned
                            // connection, rather than treating it as safe to submit again.
                            self.finish(CloudFailure.server("local_request_timeout"))
                        }
                        self.pending[id] = Pending(token: token, timer: timer, complete: { continuation.resume(with: $0) })
                        self.queue.asyncAfter(deadline: .now() + interval, execute: timer)
                        let input = self.input!
                        self.writer.async { [weak self] in
                            guard !cancellation.isCancelled else { return }
                            do { try input.write(contentsOf: line) }
                            catch { self?.queue.async { self?.finish(CloudFailure.server("local_connection_closed")) } }
                        }
                    } catch {
                        continuation.resume(throwing: error as? CloudFailure ?? CloudFailure.server("local_runtime_unavailable"))
                    }
                }
            }
        } onCancel: {
            cancellation.cancel()
            self.queue.async {
                if let entry = self.pending.first(where: { $0.value.token == token }) {
                    self.pending.removeValue(forKey: entry.key)
                    entry.value.timer.cancel(); entry.value.complete(.failure(CancellationError()))
                }
            }
        }
    }

    func close() { queue.async { self.finish(CloudFailure.server("local_connection_closed")) } }

    private func launchIfNeeded() throws {
        if process != nil { return }
        let child = Process()
        let stdin = Pipe(), stdout = Pipe(), stderr = Pipe()
        child.executableURL = python
        child.arguments = ["-I", "-u", "-B", "-c",
            "import runpy,sys; sys.path.insert(0,sys.argv[1]); runpy.run_path(sys.argv[2],run_name='__main__')",
            source.deletingLastPathComponent().path, source.path]
        child.currentDirectoryURL = runtime
        child.standardInput = stdin; child.standardOutput = stdout; child.standardError = stderr
        // Suppress SIGPIPE only for this pipe, without changing the App's signal policy.
        _ = fcntl(stdin.fileHandleForWriting.fileDescriptor, F_SETNOSIGPIPE, 1)
        stdout.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            self?.queue.async { [weak self] in
                guard let self, !self.closed else { return }
                if data.isEmpty { self.finish(CloudFailure.server("local_connection_closed")) }
                else { self.consume(data) }
            }
        }
        // Drain diagnostics without recording or displaying private backend output.
        stderr.fileHandleForReading.readabilityHandler = { handle in
            if handle.availableData.isEmpty { handle.readabilityHandler = nil }
        }
        child.terminationHandler = { [weak self] _ in
            self?.queue.async { self?.finish(CloudFailure.server("local_connection_closed")) }
        }
        do { try child.run() }
        catch {
            stdout.fileHandleForReading.readabilityHandler = nil
            stderr.fileHandleForReading.readabilityHandler = nil
            throw CloudFailure.server("local_runtime_unavailable")
        }
        process = child; input = stdin.fileHandleForWriting
        output = stdout.fileHandleForReading; errors = stderr.fileHandleForReading
    }

    private func consume(_ data: Data) {
        buffer.append(data)
        while let end = buffer.firstIndex(of: 10) {
            let line = buffer.prefix(upTo: end)
            buffer.removeSubrange(...end)
            guard line.count <= lineLimit else { finish(CloudFailure.invalidResponse); return }
            if line.isEmpty { continue }
            do {
                guard let envelope = try JSONSerialization.jsonObject(with: line) as? [String: Any],
                      let number = envelope["id"] as? NSNumber,
                      CFGetTypeID(number) != CFBooleanGetTypeID(),
                      number.doubleValue.isFinite, number.doubleValue.rounded() == number.doubleValue,
                      number.doubleValue >= 1, number.doubleValue < Double(nextID),
                      Set(envelope.keys).isSubset(of: ["id", "result", "error"]),
                      (envelope["result"] == nil) != (envelope["error"] == nil) else { throw CloudFailure.invalidResponse }
                let id = number.intValue
                guard let request = pending.removeValue(forKey: id) else { continue }
                request.timer.cancel()
                if let result = envelope["result"] as? [String: Any] {
                    request.complete(.success(try JSONSerialization.data(withJSONObject: result)))
                } else if let error = envelope["error"] as? [String: Any],
                          let code = error["code"] as? String,
                          code.range(of: "^[a-z][a-z0-9_]{0,63}$", options: .regularExpression) != nil {
                    request.complete(.failure(CloudFailure.server(code)))
                } else {
                    request.complete(.failure(CloudFailure.invalidResponse))
                    finish(CloudFailure.invalidResponse); return
                }
            } catch { finish(CloudFailure.invalidResponse); return }
        }
        if buffer.count > lineLimit { finish(CloudFailure.invalidResponse) }
    }

    private func finish(_ error: Error) {
        guard !closed else { return }
        closed = true; buffer.removeAll()
        let outstanding = pending; pending.removeAll()
        for request in outstanding.values { request.timer.cancel(); request.complete(.failure(error)) }
        try? input?.close(); input = nil
        guard let child = process else { return }
        process = nil
        let stdout = output, stderr = errors
        output = nil; errors = nil
        // Let EOF stop the backend naturally while continuing to drain output.
        stdout?.readabilityHandler = { handle in
            if handle.availableData.isEmpty { handle.readabilityHandler = nil }
        }
        child.terminationHandler = { _ in
            stdout?.readabilityHandler = nil; stderr?.readabilityHandler = nil
            try? stdout?.close(); try? stderr?.close()
        }
        // The service can spend up to 14 seconds joining and stopping its own
        // worker. Keep this Process strongly owned until that cleanup can finish.
        DispatchQueue.global(qos: .utility).asyncAfter(deadline: .now() + 20) {
            if child.isRunning { child.terminate() }
            else {
                stdout?.readabilityHandler = nil; stderr?.readabilityHandler = nil
                try? stdout?.close(); try? stderr?.close()
            }
        }
    }
}
