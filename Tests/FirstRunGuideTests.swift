import Foundation
import XCTest
@testable import ZhiliaoMobile

final class FirstRunGuideTests: XCTestCase {
    private func defaults() -> UserDefaults {
        let name = "cn.zhiliao.public.preview.tests.guide." + UUID().uuidString
        let value = UserDefaults(suiteName: name)!
        addTeardownBlock { value.removePersistentDomain(forName: name) }
        return value
    }

    @MainActor
    func testFirstLaunchShowsGuideAndSkippingPersistsAcrossLaunches() {
        let store = defaults()
        let first = FirstRunGuide(defaults: store)
        XCTAssertTrue(first.isPresented)
        XCTAssertEqual(first.stepIndex, 0)
        first.next()
        first.complete()
        XCTAssertFalse(FirstRunGuide(defaults: store).isPresented)
    }

    @MainActor
    func testUnfinishedGuideReturnsAtTheBeginningAndStepsStayInRange() {
        let store = defaults()
        let first = FirstRunGuide(defaults: store)
        first.previous()
        XCTAssertEqual(first.stepIndex, 0)
        for _ in 0..<5 { first.next() }
        XCTAssertEqual(first.step, .setup)
        XCTAssertEqual(first.stepIndex, first.stepCount - 1)
        let reopened = FirstRunGuide(defaults: store)
        XCTAssertTrue(reopened.isPresented)
        XCTAssertEqual(reopened.stepIndex, 0)
    }

    @MainActor
    func testReplayingGuideDoesNotResetCompletionOrOtherAppPreferences() {
        let store = defaults()
        store.set("keep this draft", forKey: "existing-draft")
        let guide = FirstRunGuide(defaults: store)
        guide.complete()
        guide.restart()
        XCTAssertTrue(guide.isPresented)
        XCTAssertEqual(guide.stepIndex, 0)
        XCTAssertFalse(FirstRunGuide(defaults: store).isPresented,
                       "Closing the app during a voluntary replay must not force onboarding next launch")
        guide.complete()
        XCTAssertEqual(store.string(forKey: "existing-draft"), "keep this draft")
    }
}
