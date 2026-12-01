import XCTest

final class RadarFlowTests: XCTestCase {
    private let id = "82966a76-4601-4ebb-b95c-32aeebdb601a"

    @MainActor
    private func launch(_ base: String) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = ["-ephemeral-radar", "-AppleLanguages", "(zh-Hans)"]
        app.launchEnvironment["PADDOCK_API_BASE_URL"] = base
        app.launch()
        return app
    }

    @MainActor
    private func reveal(_ element: XCUIElement, in app: XCUIApplication) {
        for _ in 0..<9 {
            if element.exists && element.isHittable { return }
            app.swipeUp()
        }
        XCTAssertTrue(element.isHittable)
    }

    @MainActor
    func testServiceDetailPlanWallAndBookingHandoff() {
        let app = launch("https://localhost:18443")
        let feature = app.buttons["feature-" + id]
        XCTAssertTrue(feature.waitForExistence(timeout: 15))
        feature.tap()
        app.buttons["toggle-plan"].tap()
        let poster = app.buttons["toggle-poster"]
        reveal(poster, in: app)
        poster.tap()
        let attendance = app.buttons["toggle-attendance"]
        reveal(attendance, in: app)
        XCTAssertEqual(attendance.label, "记录我已到场")
        attendance.tap()
        XCTAssertEqual(attendance.label, "撤销到场记录")
        let intro = app.staticTexts["详情核验完成，观赛入口已更新。"]
        reveal(intro, in: app)
        let link = app.descendants(matching: .any).matching(identifier: "booking-link").firstMatch
        reveal(link, in: app)
        link.tap()
        let safari = XCUIApplication(bundleIdentifier: "com.apple.mobilesafari")
        XCTAssertTrue(safari.wait(for: .runningForeground, timeout: 10))
        app.activate()
        app.buttons["close-detail"].tap()
        app.buttons["tab-schedule"].tap()
        XCTAssertTrue(app.buttons["schedule-" + id].exists)
        app.buttons["tab-wall"].tap()
        XCTAssertTrue(app.buttons["wall-" + id].exists)
    }

    @MainActor
    func testCancelledEventSuppressesBookingAndCalendar() {
        let app = launch("https://localhost:18443/revised")
        let feature = app.buttons["feature-" + id]
        XCTAssertTrue(feature.waitForExistence(timeout: 15))
        feature.tap()
        let state = app.descendants(matching: .any).matching(identifier: "event-lifecycle").firstMatch
        XCTAssertTrue(state.waitForExistence(timeout: 5))
        XCTAssertEqual(state.value as? String, "已取消")
        XCTAssertFalse(app.buttons["写入日历"].isEnabled)
        app.swipeUp()
        app.swipeUp()
        XCTAssertFalse(app.descendants(matching: .any).matching(identifier: "booking-link").firstMatch.exists)
    }
}
