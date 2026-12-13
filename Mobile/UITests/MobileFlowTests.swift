import XCTest
import UIKit

final class MobileFlowTests: XCTestCase {
    private var app: XCUIApplication!
    override func setUpWithError() throws {
        continueAfterFailure = false
        XCUIDevice.shared.orientation = .portrait
        app = XCUIApplication()
        app.launchArguments = ["--ui-testing", "--reset-demo"]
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

    private func skipGuide() {
        let skip = app.buttons["guide-skip"]
        if skip.waitForExistence(timeout: 3) { skip.touch() }
    }

    private func advanceGuideToLastStep() {
        XCTAssertTrue(app.staticTexts["guide-step"].waitForExistence(timeout: 5))
        for step in 2...4 {
            app.buttons["guide-next"].touchObservedCentre()
            expectation(for: NSPredicate(format: "label == %@", "\(step) / 4"), evaluatedWith: app.staticTexts["guide-step"])
            waitForExpectations(timeout: 5)
        }
    }

    func testFirstRunGuideCanBeSkippedAndReopenedWithoutRestartingReplies() {
        app.launch()
        let step = app.staticTexts["guide-step"]
        XCTAssertTrue(step.waitForExistence(timeout: 5))
        XCTAssertEqual(step.label, "1 / 4")
        capture("07-first-run-guide")
        app.buttons["guide-next"].touch()
        XCTAssertEqual(step.label, "2 / 4")
        app.buttons["guide-back"].touch()
        XCTAssertEqual(step.label, "1 / 4")
        app.buttons["guide-skip"].touch()
        XCTAssertTrue(app.staticTexts["run-state"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.staticTexts["run-state"].label.contains("已暂停"))
        capture("08-simple-home")
        app.terminate()
        app.launchArguments = ["--ui-testing"]
        app.launch()
        XCTAssertFalse(app.buttons["guide-skip"].exists)
        go("settings", "设置")
        let reopen = app.buttons["guide-reopen"]
        XCTAssertTrue(reopen.waitForExistence(timeout: 5)); reopen.touch()
        XCTAssertTrue(step.waitForExistence(timeout: 5))
        XCTAssertEqual(step.label, "1 / 4")
        app.buttons["guide-skip"].touch()
        go("home", "智了")
        XCTAssertTrue(app.staticTexts["run-state"].label.contains("已暂停"))
    }

    func testGuideDemoRequiresExplicitChoiceAndOpensReplyReview() {
        app.launch()
        advanceGuideToLastStep()
        let demo = app.buttons["guide-demo"]
        XCTAssertTrue(demo.waitForExistence(timeout: 5)); demo.touchObservedCentre()
        XCTAssertTrue(app.staticTexts["review-run-state"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.staticTexts["review-run-state"].label.contains("正在运行"))
        let edit = button(prefix: "review-hold-")
        XCTAssertTrue(edit.waitForExistence(timeout: 5))
        XCTAssertEqual(edit.label, "继续编辑")
        edit.touch()
        XCTAssertTrue(app.textViews["reply-editor"].waitForExistence(timeout: 5))
    }

    func testGuideSetupOnlyOpensSettingsAndLeavesDemoPaused() {
        app.launch()
        advanceGuideToLastStep()
        app.buttons["guide-setup"].touch()
        XCTAssertTrue(app.buttons["settings-connection"].waitForExistence(timeout: 5))
        go("home", "智了")
        XCTAssertTrue(app.staticTexts["run-state"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.staticTexts["run-state"].label.contains("已暂停"))
        XCTAssertFalse(app.textFields["connection-url"].exists)
    }

    func testCandidateTextAndSimulatedSendAreSeparateActions() {
        app.launchArguments.append("--ui-review-fixture")
        app.launch()
        let defaultText = app.staticTexts["它还挺会挑地方"]
        XCTAssertTrue(defaultText.waitForExistence(timeout: 5))
        defaultText.touch()
        XCTAssertTrue(defaultText.exists, "Tapping the candidate text must keep it pending")
        XCTAssertFalse(app.staticTexts["模拟已提交"].exists)

        let send = app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@",
                                                     "模拟发送：默认候选，它还挺会挑地方")).firstMatch
        XCTAssertTrue(send.isHittable)
        send.touch()
        expectation(for: NSPredicate(format: "exists == false"), evaluatedWith: defaultText)
        waitForExpectations(timeout: 5)

        let history = app.buttons["历史"]
        XCTAssertTrue(history.isHittable)
        history.touch()
        XCTAssertTrue(app.staticTexts["模拟已提交"].waitForExistence(timeout: 5))
        let copy = button(prefix: "review-copy-")
        XCTAssertTrue(copy.isHittable)
        copy.touch()
        XCTAssertTrue(copy.label.contains("已复制"))
    }

    func testNativeNavigationHoldEditAndBackgroundPause() throws {
        app.launch()
        skipGuide()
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
        app.launch()
        skipGuide()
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
        if UIDevice.current.userInterfaceIdiom == .pad {
            touchObservedCentre()
        } else {
            tap()
        }
    }
    func touchObservedCentre() {
        // XCTest can resolve an activation point outside the visible guide
        // button. Tap the observed frame once without retrying the action.
        XCTAssertTrue(hasTouchFrame)
        let observed = frame
        let root = XCUIApplication()
        let bounds = root.frame
        let centre = CGPoint(x: observed.midX, y: observed.midY)
        XCTAssertTrue(root.hasTouchFrame && bounds.contains(centre))
        root.coordinate(withNormalizedOffset: .zero)
            .withOffset(CGVector(dx: centre.x - bounds.minX, dy: centre.y - bounds.minY))
            .tap()
    }
}
