import XCTest
import UIKit

final class MobileFlowTests: XCTestCase {
    private var app: XCUIApplication!
    override func setUpWithError() throws {
        continueAfterFailure = false
        XCUIDevice.shared.orientation = .portrait
        app = XCUIApplication()
        app.launchArguments = ["--ui-testing", "--reset-demo"]
        app.launch()
    }
    // Use one touch with no click retries; assert the resulting state.
    private func go(_ section: String, _ title: String) {
        if section == "home" && app.staticTexts["run-state"].exists { return }
        if section == "review" && app.staticTexts["review-run-state"].exists { return }
        if section == "settings" && app.buttons["settings-prompt"].exists { return }
        if section == "chats" && button(prefix: "contact-open-").exists { return }
        if app.tabBars.firstMatch.exists {
            let tab = app.tabBars.buttons[title]
            XCTAssertTrue(tab.waitForExistence(timeout: 5), "Missing native navigation: " + title)
            tab.touch()
            return
        }
        let identifier = "nav-" + section
        let sidebar = app.buttons[identifier]
        let reveal = app.buttons["显示边栏"]
        if (!sidebar.exists || !sidebar.hasTouchFrame) && reveal.exists { reveal.touch() }
        XCTAssertTrue(sidebar.waitForExistence(timeout: 5), "Missing iPad sidebar: " + title)
        expectation(for: NSPredicate { _, _ in sidebar.hasTouchFrame }, evaluatedWith: sidebar)
        waitForExpectations(timeout: 5)
        sidebar.touch()
    }
    private func capture(_ name: String) {
        let attachment = XCTAttachment(screenshot: app.screenshot())
        attachment.name = name; attachment.lifetime = .keepAlways; add(attachment)
    }
    private func button(prefix: String) -> XCUIElement {
        app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH %@", prefix)).firstMatch
    }

    func testNativeNavigationHoldEditAndBackgroundPause() throws {
        go("home", "智了")
        capture("01-native-home")
        let demo = app.buttons["demo-two-peers"]
        XCTAssertTrue(demo.waitForExistence(timeout: 5))
        if app.tabBars.firstMatch.exists && demo.frame.maxY > app.tabBars.firstMatch.frame.minY - 12 {
            app.scrollViews.firstMatch.swipeUp()
        }
        XCTAssertTrue(demo.isHittable); demo.touch()
        let hold = button(prefix: "review-hold-")
        XCTAssertTrue(hold.waitForExistence(timeout: 2)); hold.touch()
        let editor = app.textViews["reply-editor"]
        XCTAssertTrue(editor.waitForExistence(timeout: 3))
        editor.touch(); editor.typeText("接手草稿保留")
        XCTAssertTrue(app.buttons["reply-submit-top"].hasTouchFrame)
        let dismissKeyboard = app.buttons["reply-keyboard-dismiss"]
        if dismissKeyboard.exists { dismissKeyboard.touch() }
        capture("02-held-editor")
        app.buttons["reply-close"].touch()
        XCUIDevice.shared.press(.home)
        sleep(4)
        app.activate()
        go("review", "待回复")
        XCTAssertTrue(app.staticTexts["review-run-state"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.staticTexts["review-run-state"].label.contains("已暂停"))
        capture("03-background-paused")
        app.buttons["review-run-toggle"].touch()
        expectation(for: NSPredicate(format: "label CONTAINS %@", "正在运行"), evaluatedWith: app.staticTexts["review-run-state"])
        waitForExpectations(timeout: 5)
        let resume = button(prefix: "review-hold-")
        XCTAssertTrue(resume.waitForExistence(timeout: 3))
        XCTAssertTrue(resume.isEnabled && resume.hasTouchFrame); resume.touch()
        XCTAssertTrue(editor.waitForExistence(timeout: 3))
        XCTAssertTrue((editor.value as? String ?? "").contains("接手草稿保留"))
        let confirm = app.buttons["reply-submit-top"]
        XCTAssertTrue(confirm.isEnabled && confirm.hasTouchFrame); confirm.touch()
        expectation(for: NSPredicate(format: "exists == false"), evaluatedWith: editor)
        waitForExpectations(timeout: 5)
        go("chats", "会话")
        XCTAssertTrue(button(prefix: "contact-open-").waitForExistence(timeout: 3))
        capture("04-native-contacts")
        if UIDevice.current.userInterfaceIdiom == .pad {
            XCUIDevice.shared.orientation = .landscapeLeft
            // App frame can rotate before the device has rendered its resized
            // windows. Verify the display, then capture the full test device.
            expectation(for: NSPredicate { _, _ in
                let size = XCUIScreen.main.screenshot().image.size
                return size.width > size.height
            }, evaluatedWith: app)
            waitForExpectations(timeout: 10)
            XCTAssertTrue(app.descendants(matching: .any).matching(identifier: "nav-chats").firstMatch.exists)
            XCTAssertTrue(button(prefix: "contact-open-").exists)
            let landscape = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
            landscape.name = "05-ipad-landscape"; landscape.lifetime = .keepAlways; add(landscape)
            XCUIDevice.shared.orientation = .portrait
        }
    }

    func testPromptDraftSurvivesNavigationAndRelaunchWithoutStarting() throws {
        go("settings", "设置")
        app.buttons["settings-prompt"].touch()
        let editor = app.textViews["prompt-editor"]
        XCTAssertTrue(editor.waitForExistence(timeout: 5))
        editor.touch(); editor.typeText("我的持久提示词草稿")
        let back = app.navigationBars["提示词"].buttons["设置"]
        XCTAssertTrue(back.waitForExistence(timeout: 3)); back.touch()
        app.buttons["settings-prompt"].touch()
        XCTAssertTrue(editor.waitForExistence(timeout: 3))
        XCTAssertTrue((editor.value as? String ?? "").contains("我的持久提示词草稿"))
        capture("06-prompt-draft")
        app.terminate()
        app.launchArguments = ["--ui-testing"]
        app.launch()
        go("home", "智了")
        XCTAssertTrue(app.staticTexts["run-state"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.staticTexts["run-state"].label.contains("已暂停"))
        go("settings", "设置")
        app.buttons["settings-prompt"].touch()
        XCTAssertTrue(editor.waitForExistence(timeout: 3))
        XCTAssertTrue((editor.value as? String ?? "").contains("我的持久提示词草稿"))
    }
}

private extension XCUIElement {
    var hasTouchFrame: Bool {
        let rect = frame
        return rect.origin.x.isFinite && rect.origin.y.isFinite && rect.width.isFinite && rect.height.isFinite
            && rect.width > 0 && rect.height > 0
    }
    func touch() {
        // iPad's accessibility activation point can be invalid after scene
        // restoration while the rendered button frame remains valid. Touch its
        // observed centre, without retrying or changing application state.
        if UIDevice.current.userInterfaceIdiom == .pad {
            XCTAssertTrue(hasTouchFrame)
            coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).press(forDuration: 0.15)
        }
        else { tap() }
    }
}
