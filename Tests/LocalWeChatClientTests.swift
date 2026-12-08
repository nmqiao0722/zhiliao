import Foundation
import XCTest
@testable import ZhiliaoMobile

final class LocalWeChatClientTests: XCTestCase {
    func testAuthorizedRuntimeSelectionRequiresExistingProfileFrameworkAndExecutableTogether() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent("zhiliao-runtime-selection-" + UUID().uuidString)
        let runtime = root.appendingPathComponent("Runtime")
        let migration = root.appendingPathComponent("AuthorizedRuntime/.venv/bin/python")
        let profile = root.appendingPathComponent("synthetic-profile.json")
        let framework = root.appendingPathComponent("synthetic-framework")
        try FileManager.default.createDirectory(at: migration.deletingLastPathComponent(), withIntermediateDirectories: true)
        addTeardownBlock { try? FileManager.default.removeItem(at: root) }
        func resolved() -> URL {
            LocalWeChatClient.defaultExecutable(runtimeURL: runtime, migrationProfileURL: profile, systemFrameworkURL: framework)
        }
        let portable = runtime.appendingPathComponent(".venv/bin/python")
        XCTAssertEqual(resolved(), portable)
        try Data("{}".utf8).write(to: profile)
        try Data().write(to: framework)
        try Data("#!/bin/sh\nexit 0\n".utf8).write(to: migration)
        try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: migration.path)
        XCTAssertEqual(resolved(), portable, "A non-executable migration launcher must never replace the portable runtime")
        try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: migration.path)
        XCTAssertEqual(resolved(), migration)
        try FileManager.default.removeItem(at: profile)
        XCTAssertEqual(resolved(), portable, "An unrelated machine must not use an interpreter merely because it exists")
        try Data("{}".utf8).write(to: profile)
        try FileManager.default.removeItem(at: framework)
        XCTAssertEqual(resolved(), portable)
    }

    private func client(timeout: TimeInterval = 2) throws -> (LocalWeChatClient, URL) {
        let python = URL(fileURLWithPath: "/usr/bin/python3")
        guard FileManager.default.isExecutableFile(atPath: python.path) else {
            throw XCTSkip("A local Python interpreter is required for subprocess transport verification")
        }
        let root = FileManager.default.temporaryDirectory.appendingPathComponent("zhiliao-stdio-test-" + UUID().uuidString)
        try FileManager.default.createDirectory(at: root.appendingPathComponent("src"), withIntermediateDirectories: true)
        try Self.backend.write(to: root.appendingPathComponent("src/zhiliao_local.py"), atomically: true, encoding: .utf8)
        let client = try LocalWeChatClient(runtimeURL: root, executableURL: python,
                                          requestTimeout: timeout, longOperationTimeout: timeout)
        addTeardownBlock {
            client.close()
            try? FileManager.default.removeItem(at: root)
        }
        return (client, root)
    }

    func testConstructionDoesNotLaunchAndConcurrentRepliesStayCorrelatedInOneChild() async throws {
        let (client, root) = try client()
        XCTAssertFalse(FileManager.default.fileExists(atPath: root.appendingPathComponent("launched").path))
        let sample = """
        分条草稿
        中文 😀 "引用"
        """
        let results = try await withThrowingTaskGroup(of: LocalOperationResult.self) { group in
            for index in 0..<12 {
                group.addTask {
                    try await client.perform(action: "permissions", body: [
                        "index": .number(Double(index)), "delay": .number(index.isMultiple(of: 2) ? 0.1 : 0),
                        "text": .string(sample)
                    ])
                }
            }
            var rows: [LocalOperationResult] = []
            for try await value in group { rows.append(value) }
            return rows
        }
        XCTAssertEqual(Set(results.compactMap { $0.values["index"]?.numberValue }), Set((0..<12).map(Double.init)))
        XCTAssertEqual(Set(results.compactMap { $0.values["pid"]?.numberValue }).count, 1)
        XCTAssertTrue(results.allSatisfy { $0.values["text"] == .string(sample) })
        XCTAssertTrue(FileManager.default.fileExists(atPath: root.appendingPathComponent("launched").path))
    }

    func testLocalStartingStatusAndTypedActionsDoNotUseCloudValidation() async throws {
        let (client, _) = try client()
        let initial = try await client.status()
        XCTAssertEqual(initial.mode, "local_wechat")
        XCTAssertEqual(initial.state, "stopped")
        let starting = try await client.setRunning(true)
        XCTAssertEqual(starting.state, "starting")
        let contacts = try await client.contacts()
        XCTAssertEqual(contacts.items.map(\.name), ["隔离联系人"])
        let saved = try await client.saveContacts(selected: ["fake-peer"], revision: contacts.revision)
        XCTAssertTrue(try XCTUnwrap(saved.items.first).selected)
        let prompt = try await client.savePrompt("本人提示词\n按意思分条", revision: "one")
        XCTAssertEqual(prompt.prompt, "本人提示词\n按意思分条")
        let selftest = try await client.selftest()
        XCTAssertEqual(selftest.code, "selftest_started")
        let permissions = try await client.permissions()
        XCTAssertEqual(permissions.ok, true)
        let cleared = try await client.clear()
        XCTAssertEqual(cleared.ok, true)
    }

    func testRemoteErrorUsesCodeWithoutExposingBackendDiagnosticText() async throws {
        let (client, _) = try client()
        do {
            _ = try await client.perform(action: "permissions", body: ["behavior": .string("error")])
            XCTFail("Expected a safe operation error")
        } catch let failure as CloudFailure {
            XCTAssertEqual(failure, .server("isolated_test_error"))
            XCTAssertFalse((failure.errorDescription ?? "").contains("PRIVATE-TEST-DIAGNOSTIC"))
        }
        let status = try await client.status()
        XCTAssertEqual(status.mode, "local_wechat")
    }

    func testCancellationOnlyCancelsItsOwnRequestAndLateReplyIsIgnored() async throws {
        let (client, _) = try client()
        let waiting = Task { try await client.perform(action: "permissions", body: ["delay": .number(0.3)]) }
        try await Task.sleep(nanoseconds: 50_000_000)
        waiting.cancel()
        do { _ = try await waiting.value; XCTFail("Expected cancellation") }
        catch is CancellationError { }
        let first = try await client.status()
        XCTAssertEqual(first.mode, "local_wechat")
        try await Task.sleep(nanoseconds: 350_000_000)
        let afterLateReply = try await client.status()
        XCTAssertEqual(afterLateReply.mode, "local_wechat")
    }

    func testEOFCompletesAllPendingAndNeverRestartsTheOwnedBackend() async throws {
        let (client, _) = try client()
        _ = try await client.status()
        let waiting = Task { try await client.perform(action: "permissions", body: ["delay": .number(1)]) }
        let exiting = Task { try await client.perform(action: "permissions", body: ["behavior": .string("eof")]) }
        for task in [waiting, exiting] {
            do { _ = try await task.value; XCTFail("EOF must complete pending requests with failure") }
            catch { XCTAssertEqual(error as? CloudFailure, .server("local_connection_closed")) }
        }
        do { _ = try await client.status(); XCTFail("A closed connection must not silently launch again") }
        catch { XCTAssertEqual(error as? CloudFailure, .server("local_connection_closed")) }
    }

    func testTimeoutIsBoundedAndRetiresPotentiallyMutatedConnection() async throws {
        // Startup uses the fixture's normal budget; only the delayed mutation
        // gets a short deadline, so cold interpreter scheduling is not the test.
        let (client, _) = try client()
        _ = try await client.status()
        let before = Date()
        do {
            _ = try await client.perform(action: "permissions", body: ["delay": .number(2)], timeout: 0.2)
            XCTFail("Expected timeout")
        } catch { XCTAssertEqual(error as? CloudFailure, .server("local_request_timeout")) }
        XCTAssertLessThan(Date().timeIntervalSince(before), 1.5)
        do { _ = try await client.status(); XCTFail("Timed out mutations cannot be retried on the same transport") }
        catch { XCTAssertEqual(error as? CloudFailure, .server("local_connection_closed")) }
    }

    func testMalformedAndOversizedOutputAreBoundedAndNeverTreatedAsLogs() async throws {
        for behavior in ["malformed", "oversized", "wrong_id"] {
            let (client, _) = try client()
            do {
                _ = try await client.perform(action: "permissions", body: ["behavior": .string(behavior)])
                XCTFail("Expected protocol rejection for " + behavior)
            } catch { XCTAssertEqual(error as? CloudFailure, .invalidResponse) }
        }
    }

    func testExplicitCloseFailsWaitingRequestsAndIsIdempotent() async throws {
        let (client, _) = try client()
        _ = try await client.status()
        let waiting = Task { try await client.perform(action: "permissions", body: ["delay": .number(2)]) }
        try await Task.sleep(nanoseconds: 50_000_000)
        client.close(); client.close()
        do { _ = try await waiting.value; XCTFail("Expected owned shutdown") }
        catch { XCTAssertEqual(error as? CloudFailure, .server("local_connection_closed")) }
    }

    func testCloseAllowsBackendCleanupBeyondThreeSecondsAndLeavesOtherClientAlive() async throws {
        let (closing, root) = try client()
        let (unrelated, _) = try client()
        _ = try await unrelated.status()
        _ = try await closing.perform(action: "permissions", body: ["shutdown_delay": .number(3.6)])
        closing.close()
        let marker = root.appendingPathComponent("closed_cleanly")
        let deadline = Date().addingTimeInterval(6)
        while !FileManager.default.fileExists(atPath: marker.path), Date() < deadline {
            try await Task.sleep(nanoseconds: 100_000_000)
        }
        XCTAssertTrue(FileManager.default.fileExists(atPath: marker.path), "EOF must allow slow worker cleanup before bounded termination")
        let otherStatus = try await unrelated.status()
        XCTAssertEqual(otherStatus.mode, "local_wechat", "Closing one owned child must not terminate another local service")
    }

    private static let backend = #"""
import json, os, pathlib, sys, threading, time
pathlib.Path('launched').write_text('synthetic test backend')
write_lock = threading.Lock()
selected = False
shutdown_delay = 0
def emit(value):
    with write_lock:
        print(json.dumps(value, ensure_ascii=False), flush=True)
def handle(request):
    global selected, shutdown_delay
    action, body = request['action'], request.get('body', {})
    behavior = body.get('behavior')
    shutdown_delay = body.get('shutdown_delay', shutdown_delay)
    if behavior == 'eof':
        os._exit(0)
    if behavior == 'malformed':
        with write_lock:
            print('PRIVATE-TEST-DIAGNOSTIC: not a JSON response', flush=True)
        return
    if behavior == 'oversized':
        with write_lock:
            sys.stdout.write('x' * 2000001 + '\n')
            sys.stdout.flush()
        return
    if behavior == 'wrong_id':
        emit({'id': 9000000, 'result': {'ok': True}})
        return
    if behavior == 'error':
        emit({'id': request['id'], 'error': {'code': 'isolated_test_error', 'message': 'PRIVATE-TEST-DIAGNOSTIC'}})
        return
    time.sleep(body.get('delay', 0))
    if action in ('status', 'bot.start', 'bot.stop'):
        result = {'version':'15-test','mode':'local_wechat','state':'starting' if action == 'bot.start' else 'stopped',
                  'bound':True,'selected':1,'counts':{},'code':None,'model_configured':True}
    elif action in ('contacts','contacts.save'):
        if action == 'contacts.save':
            selected = 'fake-peer' in body['selected']
        result = {'items':[{'id':'fake-peer','name':'隔离联系人','selected':selected}],'revision':'synthetic-revision'}
    elif action in ('prompt','prompt.save'):
        result = {'prompt':body.get('prompt','synthetic prompt'),'revision':'two'}
    else:
        result = dict(body, ok=True, pid=os.getpid())
        if action == 'selftest':
            result['code'] = 'selftest_started'
    emit({'id': request['id'], 'result': result})
for line in sys.stdin:
    threading.Thread(target=handle, args=(json.loads(line),), daemon=True).start()
time.sleep(shutdown_delay)
pathlib.Path('closed_cleanly').write_text('synthetic backend cleanup completed')
"""#
}
