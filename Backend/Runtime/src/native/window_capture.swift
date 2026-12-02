// Exact-window ScreenCaptureKit capture. No keyboard, mouse or setting changes.
import AppKit
import CoreGraphics
import Foundation
import ImageIO
import ScreenCaptureKit
import UniformTypeIdentifiers

func finish(_ object: [String: Any], _ status: Int32 = 0) -> Never {
    if let data = try? JSONSerialization.data(withJSONObject: object, options: [.sortedKeys]) {
        FileHandle.standardOutput.write(data)
    }
    exit(status)
}

func colorRange(_ image: CGImage) -> Int {
    var pixels = [UInt8](repeating: 0, count: 24*24*4)
    var spread = 0
    pixels.withUnsafeMutableBytes { buffer in
        if let context = CGContext(data: buffer.baseAddress, width: 24, height: 24,
            bitsPerComponent: 8, bytesPerRow: 24*4, space: CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) {
            context.draw(image, in: CGRect(x: 0, y: 0, width: 24, height: 24))
            context.flush()
            let colors = buffer.bindMemory(to: UInt8.self)
            var low = 255, high = 0
            for i in 0..<(24*24) { for channel in 0..<3 {
                let value = Int(colors[i*4+channel]); low = min(low,value); high = max(high,value)
            }}
            spread = high-low
        }
    }
    return spread
}

@main struct WindowCapture {
    @MainActor
    static func main() async {
        func stage(_ name: String) {
            FileHandle.standardError.write(Data(("capture-stage:" + name + "\n").utf8))
        }
        stage("arguments")
        if CommandLine.arguments.count == 3, CommandLine.arguments[1] == "--analyze-image" {
            let url = URL(fileURLWithPath: CommandLine.arguments[2])
            guard let source = CGImageSourceCreateWithURL(url as CFURL,nil),
                  let image = CGImageSourceCreateImageAtIndex(source,0,nil) else {
                finish(["ok": false, "reason": "invalid_image"],2)
            }
            finish(["ok":true,"color_range":colorRange(image),"width":image.width,"height":image.height])
        }
        let foregroundBeforeAppKit = NSWorkspace.shared.frontmostApplication?.bundleIdentifier == "com.tencent.xinWeChat"
        // The CLI must establish its own AppKit/WindowServer connection before
        // constructing a content filter. It never creates or activates a UI.
        _ = NSApplication.shared
        NSApplication.shared.setActivationPolicy(.prohibited)
        guard CommandLine.arguments.count == 4,
              let identifier = UInt32(CommandLine.arguments[1]), identifier > 0,
              let values = try? JSONDecoder().decode([Double].self, from: Data(CommandLine.arguments[2].utf8)),
              values.count == 4, values.allSatisfy({ $0.isFinite && abs($0) < 1_000_000 }) else {
            finish(["ok": false, "reason": "invalid_arguments"], 2)
        }
        stage("permission")
        guard CGPreflightScreenCaptureAccess() else {
            finish(["ok": false, "reason": "screen_permission_missing"], 3)
        }
        do {
            stage("window-anchor")
            let ownPIDs = Set(NSRunningApplication.runningApplications(withBundleIdentifier:"com.tencent.xinWeChat").map { Int($0.processIdentifier) })
            let windows = CGWindowListCopyWindowInfo([.optionOnScreenOnly,.excludeDesktopElements],kCGNullWindowID) as? [[String:Any]] ?? []
            let matches = windows.filter { row in
                (row[kCGWindowNumber as String] as? NSNumber)?.uint32Value == identifier &&
                ownPIDs.contains((row[kCGWindowOwnerPID as String] as? NSNumber)?.intValue ?? -1)
            }
            guard matches.count == 1, let window = matches.first,
                  let dictionary = window[kCGWindowBounds as String] as? [String:Any],
                  let frame = CGRect(dictionaryRepresentation:dictionary as CFDictionary),
                  abs(frame.minX-values[0]) <= 2, abs(frame.minY-values[1]) <= 2,
                  abs(frame.width-values[2]) <= 2, abs(frame.height-values[3]) <= 2,
                  frame.width >= 300, frame.height >= 300 else {
                finish(["ok":false,"reason":"window_anchor_lost"],4)
            }
            guard NSWorkspace.shared.frontmostApplication?.bundleIdentifier == "com.tencent.xinWeChat" else {
                finish(["ok":false,"reason":"wechat_not_frontmost"],4)
            }
            stage("visible-screen-rect")
            let image: CGImage
            if #available(macOS 15.2, *) {
                // The screenshot rectangle API uses desktop coordinates and
                // returns this rectangle at native scale, without stream
                // sourceRect scaling/letterboxing or a blank Qt texture.
                image = try await SCScreenshotManager.captureImage(in:frame)
            } else {
                finish(["ok":false,"reason":"capture_os_unsupported"],4)
            }
            guard NSWorkspace.shared.frontmostApplication?.bundleIdentifier == "com.tencent.xinWeChat" else {
                finish(["ok":false,"reason":"wechat_not_frontmost"],4)
            }
            stage("validate-image")
            let spread = colorRange(image)
            guard spread >= 12 else {
                finish(["ok":false,"reason":"window_capture_blank","color_range":spread,
                        "foreground_before":foregroundBeforeAppKit],5)
            }
            let output = URL(fileURLWithPath:CommandLine.arguments[3])
            guard let destination = CGImageDestinationCreateWithURL(output as CFURL,UTType.png.identifier as CFString,1,nil) else {
                finish(["ok":false,"reason":"capture_write_failed"],6)
            }
            CGImageDestinationAddImage(destination,image,nil)
            guard CGImageDestinationFinalize(destination) else {finish(["ok":false,"reason":"capture_write_failed"],6)}
            try FileManager.default.setAttributes([.posixPermissions:0o600],ofItemAtPath:output.path)
            finish(["ok":true,"window_id":identifier,"width":image.width,"height":image.height,
                    "color_range":spread,"mode":"desktop-window-rect"])
        } catch {
            finish(["ok": false, "reason": "window_capture_unavailable"], 7)
        }
    }
}
