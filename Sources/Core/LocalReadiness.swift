import Foundation

/// A read-only installation check. It never launches Python, accesses credentials,
/// opens WeChat, or asks macOS for permissions.
struct LocalReadinessCheck: Identifiable, Equatable, Sendable {
    let id: String
    let title: String
    let detail: String
    let isReady: Bool
}

struct LocalRuntimeReadiness: Equatable, Sendable {
    let checks: [LocalReadinessCheck]

    init(checks: [LocalReadinessCheck]) {
        self.checks = checks
    }

    var canConnect: Bool { !checks.isEmpty && checks.allSatisfy(\.isReady) }

    var diagnosticCode: String? {
        guard !canConnect else { return nil }
        switch checks.first(where: { !$0.isReady })?.id {
        case "python": return "local_python_unavailable"
        case "worker": return "local_worker_missing"
        default: return "local_runtime_unavailable"
        }
    }

    var title: String {
        guard !canConnect else { return "本机组件已就绪" }
        switch diagnosticCode {
        case "local_python_unavailable": return "Python 运行环境尚未准备好"
        case "local_worker_missing": return "微信连接组件不完整"
        default: return "当前可体验离线演示"
        }
    }

    var detail: String {
        guard !canConnect else {
            return "可以尝试连接本机微信。账号、模型配置和收发状态仍将在连接后单独核对；此检查不会发送消息。"
        }
        switch diagnosticCode {
        case "local_python_unavailable":
            return "已找到组件目录，但没有可执行的 Python。请按开发说明准备运行环境，再重新检查；这不需要修改微信或系统权限。"
        case "local_worker_missing":
            return "本机组件缺少微信连接程序。请按开发说明补齐组件文件，再重新检查；已有演示和草稿可以继续使用。"
        default:
            return "公开预览包含界面与桌宠，未附带微信运行组件。可以直接体验离线演示；开发者配置好本机组件后，再检查真实连接。"
        }
    }

    static func inspect(runtimeURL: URL? = nil, executableURL: URL? = nil) -> LocalRuntimeReadiness {
        #if os(macOS)
        let runtime = runtimeURL ?? Bundle.main.resourceURL?.appendingPathComponent("Runtime", isDirectory: true)
        let fileManager = FileManager.default
        var directory: ObjCBool = false
        let hasRuntime = runtime.map {
            $0.isFileURL && fileManager.fileExists(atPath: $0.path, isDirectory: &directory) && directory.boolValue
        } ?? false
        let python = runtime.flatMap { folder in
            folder.isFileURL ? executableURL ?? LocalWeChatClient.defaultExecutable(runtimeURL: folder) : nil
        }
        var pythonIsDirectory: ObjCBool = false
        let hasPython = hasRuntime && (python.map {
            $0.isFileURL && fileManager.fileExists(atPath: $0.path, isDirectory: &pythonIsDirectory)
                && !pythonIsDirectory.boolValue && fileManager.isExecutableFile(atPath: $0.path)
        } ?? false)
        let worker = runtime?.appendingPathComponent("src/zhiliao_local.py")
        var workerIsDirectory: ObjCBool = false
        let hasWorker = hasRuntime && (worker.map {
            $0.isFileURL && fileManager.fileExists(atPath: $0.path, isDirectory: &workerIsDirectory)
                && !workerIsDirectory.boolValue && fileManager.isReadableFile(atPath: $0.path)
        } ?? false)
        return LocalRuntimeReadiness(checks: [
            LocalReadinessCheck(id: "runtime", title: "微信运行组件", detail: hasRuntime ? "已找到本机组件目录" : "此构建未附带本机微信组件", isReady: hasRuntime),
            LocalReadinessCheck(id: "python", title: "Python 运行环境", detail: hasPython ? "已找到可执行的 Python" : "尚未找到可用的执行环境", isReady: hasPython),
            LocalReadinessCheck(id: "worker", title: "微信连接程序", detail: hasWorker ? "已找到连接程序" : "尚未找到完整的连接程序", isReady: hasWorker),
        ])
        #else
        return LocalRuntimeReadiness(checks: [
            LocalReadinessCheck(id: "mobile", title: "原生移动端", detail: "手机与 iPad 可体验离线演示，或连接你配置的远程服务。", isReady: false)
        ])
        #endif
    }
}
