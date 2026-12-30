import XCTest

final class LaunchTests: XCTestCase {
    @MainActor func testLaunchesNativeRoot() {
        let app = XCUIApplication()
        app.launch()
        XCTAssertTrue(app.navigationBars["reef"].waitForExistence(timeout: 10))
        XCTAssertTrue(app.staticTexts["Your notes and files, together."].exists)
    }
}
