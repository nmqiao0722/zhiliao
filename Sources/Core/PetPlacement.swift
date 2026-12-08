import Foundation
import CoreGraphics

/// Screen-coordinate calculations are kept separate from AppKit so recovery
/// after unplugging a display can be verified without opening any windows.
enum PetPlacement {
    static func clamped(_ rect: CGRect, to visible: CGRect, inset: CGFloat = 8) -> CGRect {
        guard isUsable(visible) else { return rect }
        let padding = inset.isFinite ? max(0, inset) : 0
        let box = visible.insetBy(dx: min(padding, visible.width / 4),
                                 dy: min(padding, visible.height / 4))
        let width = min(rect.width.isFinite && rect.width > 0 ? rect.width : 156, box.width)
        let height = min(rect.height.isFinite && rect.height > 0 ? rect.height : 174, box.height)
        let x = rect.origin.x.isFinite ? rect.origin.x : box.minX
        let y = rect.origin.y.isFinite ? rect.origin.y : box.minY
        return CGRect(x: min(max(x, box.minX), box.maxX - width),
                      y: min(max(y, box.minY), box.maxY - height), width: width, height: height)
    }

    static func nearestScreen(to point: CGPoint, frames: [CGRect]) -> Int? {
        let valid = frames.indices.filter { isUsable(frames[$0]) }
        guard point.x.isFinite, point.y.isFinite else { return valid.first }
        return valid.min { distance(from: point, to: frames[$0]) < distance(from: point, to: frames[$1]) }
    }

    static func recovered(_ rect: CGRect, visibleFrames: [CGRect]) -> CGRect? {
        let center = CGPoint(x: rect.origin.x + rect.width / 2, y: rect.origin.y + rect.height / 2)
        guard let index = nearestScreen(to: center, frames: visibleFrames) else { return nil }
        return clamped(rect, to: visibleFrames[index])
    }

    static func homeFrame(size: CGSize, visible: CGRect) -> CGRect {
        clamped(CGRect(x: visible.maxX - size.width - 20, y: visible.minY + 80,
                       width: size.width, height: size.height), to: visible)
    }

    private static func isUsable(_ rect: CGRect) -> Bool {
        [rect.origin.x, rect.origin.y, rect.width, rect.height, rect.maxX, rect.maxY].allSatisfy(\.isFinite)
            && rect.width > 0 && rect.height > 0
    }

    private static func distance(from point: CGPoint, to rect: CGRect) -> CGFloat {
        let dx = max(rect.minX - point.x, 0, point.x - rect.maxX)
        let dy = max(rect.minY - point.y, 0, point.y - rect.maxY)
        return hypot(dx, dy)
    }
}
