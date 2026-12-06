import Foundation
import XCTest
@testable import ZhiliaoMobile

final class LocalReadinessTests: XCTestCase {
    private func directory() throws -> URL {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("zhiliao-readiness-" + UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        addTeardownBlock { try? FileManager.default.removeItem(at: url) }
        return url
    }

    private func makePython(_ runtime: URL, executable: Bool = true) throws -> URL {
        let python = runtime.appendingPathComponent(".venv/bin/python")
        try FileManager.default.createDirectory(at: python.deletingLastPathComponent(), withIntermediateDirectories: true)
        // A valid executable bit is enough for readiness. If the checker launches
        // this fixture, the test will observe its unexpected marker file.
        let marker = runtime.appendingPathComponent("unexpected-execution").path
        try Data("#!/bin/sh\ntouch '\(marker)'\n".utf8).write(to: python)
        try FileManager.default.setAttributes([.posixPermissions: executable ? 0o700 : 0o600], ofItemAtPath: python.path)
        return python
    }

    private func makeWorker(_ runtime: URL) throws {
        let worker = runtime.appendingPathComponent("src/zhiliao_local.py")
        try FileManager.default.createDirectory(at: worker.deletingLastPathComponent(), withIntermediateDirectories: true)
        try Data("raise RuntimeError('readiness must not execute this file')\n".utf8).write(to: worker)
    }

    func testMissingRuntimeExplainsOfflinePreviewAndCreatesNothing() throws {
        let parent = try directory()
        let missing = parent.appendingPathComponent("missing-runtime")
        let report = LocalRuntimeReadiness.inspect(runtimeURL: missing)
        XCTAssertFalse(report.canConnect)
        XCTAssertEqual(report.diagnosticCode, "local_runtime_unavailable")
        XCTAssertEqual(report.checks.count, 3)
        XCTAssertTrue(report.checks.allSatisfy { !$0.isReady })
        XCTAssertTrue(report.detail.contains("离线演示"))
        XCTAssertFalse(report.detail.contains("辅助功能"))
        XCTAssertFalse(FileManager.default.fileExists(atPath: missing.path))
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: parent.path), [])
    }

    func testRegularFileCannotStandInForRuntimeDirectory() throws {
        let root = try directory()
        let file = root.appendingPathComponent("runtime")
        try Data().write(to: file)
        XCTAssertFalse(LocalRuntimeReadiness.inspect(runtimeURL: file).canConnect)
    }

    func testNonExecutablePythonIsReportedWithoutBlamingPermissions() throws {
        let runtime = try directory()
        try makeWorker(runtime)
        let python = try makePython(runtime, executable: false)
        let report = LocalRuntimeReadiness.inspect(runtimeURL: runtime, executableURL: python)
        XCTAssertFalse(report.canConnect)
        XCTAssertEqual(report.diagnosticCode, "local_python_unavailable")
        XCTAssertEqual(report.checks.map(\.isReady), [true, false, true])
        XCTAssertFalse(report.detail.contains("辅助功能"))
        XCTAssertFalse(report.detail.contains("密码"))
    }

    func testMissingWorkerIsSeparateFromUsablePython() throws {
        let runtime = try directory()
        let python = try makePython(runtime)
        let report = LocalRuntimeReadiness.inspect(runtimeURL: runtime, executableURL: python)
        XCTAssertFalse(report.canConnect)
        XCTAssertEqual(report.diagnosticCode, "local_worker_missing")
        XCTAssertEqual(report.checks.map(\.isReady), [true, true, false])
        XCTAssertFalse(FileManager.default.fileExists(atPath: runtime.appendingPathComponent("unexpected-execution").path))
    }

    func testAllReadyDoesNotLaunchPythonOrReadWorkerContents() throws {
        let runtime = try directory()
        let python = try makePython(runtime)
        try makeWorker(runtime)
        let report = LocalRuntimeReadiness.inspect(runtimeURL: runtime, executableURL: python)
        XCTAssertTrue(report.canConnect)
        XCTAssertNil(report.diagnosticCode)
        XCTAssertTrue(report.checks.allSatisfy(\.isReady))
        XCTAssertTrue(report.detail.contains("仍将在连接后"))
        XCTAssertFalse(FileManager.default.fileExists(atPath: runtime.appendingPathComponent("unexpected-execution").path))
    }

    func testNetworkURLIsNotTreatedAsInstallAndReportHasNoMachinePath() throws {
        let runtime = try directory()
        let report = LocalRuntimeReadiness.inspect(runtimeURL: URL(string: "https://invalid.example/runtime")!, executableURL: runtime)
        XCTAssertFalse(report.canConnect)
        XCTAssertTrue(report.checks.allSatisfy { !$0.isReady })
        let displayed = ([report.title, report.detail] + report.checks.flatMap { [$0.title, $0.detail] }).joined(separator: "\n")
        XCTAssertFalse(displayed.contains(runtime.path))
        XCTAssertFalse(displayed.contains("invalid.example"))
    }

    func testEmptyInjectedChecklistIsNotReady() {
        let report = LocalRuntimeReadiness(checks: [])
        XCTAssertFalse(report.canConnect)
        XCTAssertEqual(report.diagnosticCode, "local_runtime_unavailable")
    }
}
