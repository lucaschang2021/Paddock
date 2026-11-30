import XCTest

final class DiscoverFlowTests: XCTestCase {
    @MainActor
    private func keepScreen(_ name: String) {
        let attachment = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
    }

    @MainActor
    func testFeaturedAndGlobalMiniBarOpenTheSameDrop() {
        let app = XCUIApplication()
        app.launchArguments = ["-ephemeral-edition", "-AppleLanguages", "(zh-Hans)"]
        app.launch()
        let featured = app.buttons["feature-silver-arrows"]
        XCTAssertTrue(featured.waitForExistence(timeout: 8))
        keepScreen("Discover")
        featured.tap()
        XCTAssertTrue(app.buttons["close-detail"].waitForExistence(timeout: 3))
        XCTAssertTrue(app.staticTexts["梅赛德斯-AMG 上海站快闪"].exists)
        keepScreen("Silver-Arrows")
        app.buttons["toggle-plan"].tap()
        app.buttons["close-detail"].tap()

        app.buttons["tab-schedule"].tap()
        XCTAssertTrue(app.buttons["schedule-silver-arrows"].exists)
        app.buttons["global-mini-drop"].tap()
        XCTAssertTrue(app.buttons["close-detail"].waitForExistence(timeout: 3))
        XCTAssertTrue(app.staticTexts["梅赛德斯-AMG 上海站快闪"].exists)
        app.buttons["close-detail"].tap()
        XCTAssertTrue(app.buttons["tab-schedule"].exists)
    }

    @MainActor
    func testUndatedGridDropCannotCreateCalendarEvent() {
        let app = XCUIApplication()
        app.launchArguments = ["-ephemeral-edition", "-AppleLanguages", "(zh-Hans)"]
        app.launch()
        let card = app.buttons["grid-pit-coffee"]
        XCTAssertTrue(app.buttons["global-mini-drop"].waitForExistence(timeout: 8))
        for _ in 0..<5 {
            if card.isHittable { break }
            app.swipeUp()
        }
        XCTAssertTrue(card.isHittable)
        card.tap()
        XCTAssertTrue(app.buttons["close-detail"].waitForExistence(timeout: 3))
        XCTAssertFalse(app.buttons["写入日历"].isEnabled)
        keepScreen("Pit-Stop-Cafe")
        app.buttons["复制预约信息"].tap()
        XCTAssertTrue(app.buttons["已复制"].exists)
    }
}
