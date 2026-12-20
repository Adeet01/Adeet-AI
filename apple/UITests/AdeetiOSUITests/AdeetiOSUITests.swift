import XCTest

final class AdeetiOSUITests: XCTestCase {

    override func setUpWithError() throws {
        continueAfterFailure = false
    }

    @MainActor
    func testSimulatorNavigationOfflineClockAndSettings() throws {
        let app = XCUIApplication()
        app.launch()

        // 1. Chat tab initial state
        XCTAssertTrue(app.tabBars.buttons["Chat"].waitForExistence(timeout: 10))
        XCTAssertTrue(app.tabBars.buttons["Dots"].exists)
        XCTAssertTrue(app.tabBars.buttons["Settings"].exists)

        let chatInput = app.descendants(matching: .any)["ios-chat-input"].firstMatch
        XCTAssertTrue(chatInput.waitForExistence(timeout: 8))
        chatInput.tap()
        chatInput.typeText("What time is it?")

        let sendBtn = app.buttons["ios-send-btn"]
        XCTAssertTrue(sendBtn.waitForExistence(timeout: 5))
        sendBtn.tap()

        let utcText = app.staticTexts.containing(NSPredicate(format: "label CONTAINS 'UTC:'")).firstMatch
        XCTAssertTrue(utcText.waitForExistence(timeout: 5))

        // 2. Dots tab navigation & mode switching
        app.tabBars.buttons["Dots"].tap()
        let codeModeBtn = app.buttons["ios-mode-Code Mode"]
        XCTAssertTrue(codeModeBtn.waitForExistence(timeout: 5))
        codeModeBtn.tap()

        // 3. Settings tab Keychain + Provider Picker + Account controls
        app.tabBars.buttons["Settings"].tap()
        XCTAssertTrue(app.staticTexts["ios-active-account"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.buttons["ios-save-gemini-btn"].exists)
        XCTAssertTrue(app.buttons["ios-voice-perm-btn"].exists)
    }
}
