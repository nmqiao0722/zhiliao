import Foundation
import CoreGraphics
import XCTest
@testable import ZhiliaoMobile

final class PetPlacementTests: XCTestCase {
    func testDisconnectedDisplayRecoversOnRemainingScreen() throws {
        let remaining = CGRect(x: 0, y: 25, width: 1440, height: 875)
        let old = CGRect(x: 2300, y: 400, width: 156, height: 174)
        let recovered = try XCTUnwrap(PetPlacement.recovered(old, visibleFrames: [remaining]))
        XCTAssertEqual(recovered.size, old.size)
        XCTAssertEqual(recovered.intersection(remaining), recovered)
        XCTAssertEqual(recovered.maxX, remaining.maxX - 8)
    }

    func testFarOffSavedCoordinatesAreClampedToNearestScreen() throws {
        let left = CGRect(x: -1920, y: 0, width: 1920, height: 1080)
        let right = CGRect(x: 0, y: 25, width: 1440, height: 875)
        let old = CGRect(x: 1_000_000_000, y: -1_000_000_000, width: 156, height: 174)
        let recovered = try XCTUnwrap(PetPlacement.recovered(old, visibleFrames: [left, right]))
        XCTAssertEqual(recovered.intersection(right), recovered)
        XCTAssertEqual(recovered.minY, right.minY + 8)
    }

    func testNegativeScreenOriginsKeepTheEntirePetVisible() throws {
        let screen = CGRect(x: -1920, y: -400, width: 1920, height: 1080)
        let recovered = try XCTUnwrap(PetPlacement.recovered(
            CGRect(x: -2500, y: -800, width: 156, height: 174), visibleFrames: [screen]))
        XCTAssertEqual(recovered.minX, screen.minX + 8)
        XCTAssertEqual(recovered.minY, screen.minY + 8)
        XCTAssertEqual(recovered.size, CGSize(width: 156, height: 174))
    }

    func testVerySmallVisibleFrameNeverProducesNegativeSizeOrAnOffscreenPet() {
        let screen = CGRect(x: -40, y: -30, width: 40, height: 30)
        let recovered = PetPlacement.homeFrame(size: CGSize(width: 156, height: 174), visible: screen)
        XCTAssertGreaterThan(recovered.width, 0)
        XCTAssertGreaterThan(recovered.height, 0)
        XCTAssertEqual(recovered.intersection(screen), recovered)
        XCTAssertEqual(PetPlacement.clamped(recovered, to: screen), recovered)
    }

    func testNonFiniteSavedOriginRecoversAndInvalidScreensAreSkipped() throws {
        let valid = CGRect(x: 0, y: 25, width: 1440, height: 875)
        let rect = CGRect(x: CGFloat.nan, y: CGFloat.infinity, width: 156, height: 174)
        let recovered = try XCTUnwrap(PetPlacement.recovered(rect, visibleFrames: [.zero, valid]))
        XCTAssertEqual(recovered.intersection(valid), recovered)
        XCTAssertTrue(recovered.origin.x.isFinite && recovered.origin.y.isFinite)
        XCTAssertEqual(PetPlacement.nearestScreen(to: .zero, frames: [.zero, valid]), 1)
    }

    func testNoDisplayDoesNotInventScreenCoordinates() {
        XCTAssertNil(PetPlacement.recovered(CGRect(x: 0, y: 0, width: 156, height: 174), visibleFrames: []))
        XCTAssertNil(PetPlacement.nearestScreen(to: .zero, frames: [.zero]))
    }

    func testMotionPreferenceDefaultsAndInvalidValuesUseNaturalMode() {
        let suite = "cn.zhiliao.public.preview.tests.pet-motion." + UUID().uuidString
        let defaults = UserDefaults(suiteName: suite)!
        defer { defaults.removePersistentDomain(forName: suite) }
        XCTAssertEqual(PetMotionPreference.read(from: defaults), .natural)
        defaults.set("unsupported-old-value", forKey: PetMotionPreference.storageKey)
        XCTAssertEqual(PetMotionPreference.read(from: defaults), .natural)
        defaults.set(PetMotionPreference.quiet.rawValue, forKey: PetMotionPreference.storageKey)
        XCTAssertEqual(PetMotionPreference.read(from: defaults), .quiet)
    }
}
