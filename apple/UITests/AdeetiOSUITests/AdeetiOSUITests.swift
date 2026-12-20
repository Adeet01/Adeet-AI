import XCTest

final class AdeetiOSUITests: XCTestCase {

    override func setUpWithError() throws {
        continueAfterFailure = false
    }

    @MainActor
    func testSimulatorNavigationOfflineClockAndSettings() throws {
        let app = XCUIApplication()
        app.launch()

        // 1. Chat tab initial state & offline local clock response
        let chatTab = app.tabBars.buttons["Chat"]
        let dotsTab = app.tabBars.buttons["Dots"]
        let settingsTab = app.tabBars.buttons["Settings"]

        XCTAssertTrue(chatTab.waitForExistence(timeout: 10))
        XCTAssertTrue(dotsTab.exists)
        XCTAssertTrue(settingsTab.exists)

        let chatInput = app.descendants(matching: .any)["ios-chat-input"].firstMatch
        XCTAssertTrue(chatInput.waitForExistence(timeout: 8))
        chatInput.tap()
        chatInput.typeText("What time is it?")

        let sendBtn = app.buttons["ios-send-btn"]
        XCTAssertTrue(sendBtn.waitForExistence(timeout: 5))
        sendBtn.tap()

        let utcText = app.staticTexts.containing(NSPredicate(format: "label CONTAINS 'UTC:'")).firstMatch
        XCTAssertTrue(utcText.waitForExistence(timeout: 8))

        // 2. Dots tab navigation & mode switching (coordinate tap avoids iOS 18 AXScrollToVisible quirk on tab bar)
        XCTAssertTrue(dotsTab.waitForExistence(timeout: 5))
        dotsTab.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).tap()
        let codeModeBtn = app.buttons["ios-mode-Code Mode"]
        XCTAssertTrue(codeModeBtn.waitForExistence(timeout: 8))
        codeModeBtn.tap()

        // 3. Settings tab Keychain + Provider Picker + Account controls
        XCTAssertTrue(settingsTab.waitForExistence(timeout: 5))
        settingsTab.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).tap()
        XCTAssertTrue(app.staticTexts["ios-active-account"].waitForExistence(timeout: 8))
        XCTAssertTrue(app.buttons["ios-save-gemini-btn"].exists)
        XCTAssertTrue(app.buttons["ios-test-gemini-btn"].exists)
        XCTAssertTrue(app.buttons["ios-voice-perm-btn"].exists)
        XCTAssertTrue(app.buttons["ios-delete-account-btn"].exists)
    }

    @MainActor
    func testMissingKeyErrorBannerAndDismissOnSimulator() throws {
        let app = XCUIApplication()
        app.launch()

        let chatInput = app.descendants(matching: .any)["ios-chat-input"].firstMatch
        XCTAssertTrue(chatInput.waitForExistence(timeout: 8))
        chatInput.tap()
        chatInput.typeText("Explain Swift concurrency")

        let sendBtn = app.buttons["ios-send-btn"]
        XCTAssertTrue(sendBtn.waitForExistence(timeout: 5))
        sendBtn.tap()

        let errBanner = app.descendants(matching: .any)["ios-error-banner"].firstMatch
        XCTAssertTrue(errBanner.waitForExistence(timeout: 8))

        let dismissBtn = app.buttons["Dismiss"]
        if dismissBtn.exists {
            dismissBtn.tap()
            XCTAssertFalse(errBanner.exists)
        }
    }
}
