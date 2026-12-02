// Apple Vision over a pane-sized crop, with coordinates mapped to the window.
import Foundation
import ImageIO
import Vision
import CoreGraphics

struct Observation: Encodable {
    let text: String
    let x, y, width, height: Double
    let alternatives: [String]
}
struct Result: Encodable {
    let width, height: Int
    let sidebarRight: Double
    let observations: [Observation]
}

guard CommandLine.arguments.count == 4,
      let source = CGImageSourceCreateWithURL(URL(fileURLWithPath: CommandLine.arguments[1]) as CFURL, nil),
      let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else { exit(2) }
let mode = CommandLine.arguments[2]
guard ["sidebar", "title"].contains(mode) else { exit(2) }
let words = (try? JSONDecoder().decode([String].self, from: Data(CommandLine.arguments[3].utf8))) ?? []
let w = image.width, h = image.height
guard w > 200, h > 200, w < 20000, h < 20000 else { exit(3) }
// The list/chat divider is a persistent vertical colour edge. A median over
// rows ignores avatars, one selected row, message bubbles and text strokes.
var bytes = [UInt8](repeating: 0, count: w * h * 4)
var split = Int(Double(w) * 0.34)
var best = 0.0
bytes.withUnsafeMutableBytes { buffer in
    let pixels = buffer.bindMemory(to: UInt8.self)
    guard let context = CGContext(data: buffer.baseAddress, width: w, height: h,
        bitsPerComponent: 8, bytesPerRow: w * 4, space: CGColorSpaceCreateDeviceRGB(),
        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return }
    context.draw(image, in: CGRect(x: 0, y: 0, width: w, height: h))
    for x in Int(Double(w) * 0.20)...Int(Double(w) * 0.49) {
        var differences: [Double] = []
        for step in 0..<35 {
            let y = Int(Double(h) * (0.18 + Double(step) * 0.019))
            let left = (y * w + x - 2) * 4, right = (y * w + x + 2) * 4
            let delta = (0..<3).reduce(0.0) { $0 + abs(Double(pixels[left+$1]) - Double(pixels[right+$1])) } / 3
            differences.append(delta)
        }
        differences.sort()
        let score = differences[differences.count / 2]
        if score > best && score >= 7 { best = score; split = x }
    }
}
let pane = Double(split) / Double(w)
let rect: CGRect
if mode == "sidebar" {
    rect = CGRect(x: Int(Double(w) * 0.065), y: Int(Double(h) * 0.075),
        width: split - Int(Double(w) * 0.065) - 3, height: Int(Double(h) * 0.91))
} else {
    rect = CGRect(x: split + 8, y: 0, width: Int(Double(w) * 0.92) - split - 8,
        height: min(Int(Double(h) * 0.085), 180))
}
guard rect.width > 20, rect.height > 20, let crop = image.cropping(to: rect) else { exit(4) }
let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.usesLanguageCorrection = false
request.recognitionLanguages = ["zh-Hans", "en-US"]
request.customWords = Array(words.prefix(512))
do { try VNImageRequestHandler(cgImage: crop, options: [:]).perform([request]) } catch { exit(5) }
let observations = (request.results ?? []).compactMap { item -> Observation? in
    let candidates = item.topCandidates(3)
    guard let first = candidates.first else { return nil }
    let b = item.boundingBox
    return Observation(text: first.string,
        x: (rect.minX + b.minX * rect.width) / Double(w),
        y: (rect.minY + (1-b.maxY) * rect.height) / Double(h),
        width: b.width * rect.width / Double(w), height: b.height * rect.height / Double(h),
        alternatives: candidates.map { $0.string })
}
do {
    let data = try JSONEncoder().encode(Result(width: w, height: h, sidebarRight: pane, observations: observations))
    FileHandle.standardOutput.write(data)
} catch { exit(6) }
