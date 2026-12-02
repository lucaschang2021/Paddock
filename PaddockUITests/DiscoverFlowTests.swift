import UIKit
import XCTest

final class DiscoverFlowTests: XCTestCase {
    @MainActor
    func testWallCollectionWithoutManualLighting() {
        let app = XCUIApplication()
        app.launchArguments = ["-ephemeral-edition", "-AppleLanguages", "(zh-Hans)"]
        app.launch()
        XCTAssertTrue(app.buttons["feature-silver-arrows"].waitForExistence(timeout: 8))
        app.buttons["feature-silver-arrows"].tap()
        XCTAssertTrue(app.buttons["close-detail"].waitForExistence(timeout: 4))
        XCTAssertFalse(app.sliders["poster-light"].exists)
        let collect = app.buttons["toggle-poster"]
        for _ in 0..<5 {
            if collect.isHittable { break }
            app.swipeUp()
        }
        collect.tap()
        app.buttons["close-detail"].tap()
        app.buttons["tab-wall"].tap()
        let poster = app.buttons["wall-silver-arrows"]
        XCTAssertTrue(poster.waitForExistence(timeout: 4))
        XCTAssertFalse(app.buttons["keepsake-silver-arrows"].exists)
        poster.tap()
        XCTAssertTrue(app.buttons["close-detail"].waitForExistence(timeout: 4))
        app.buttons["close-detail"].tap()
        app.buttons["tab-profile"].tap()
        XCTAssertTrue(app.buttons["profile-team"].exists)
        XCTAssertTrue(app.buttons["appearance-menu"].exists)
    }

    @MainActor
    func testSouvenirFoilChangesBetweenTwoSimulatedPhoneAngles() throws {
        let app = XCUIApplication()
        app.launchArguments = ["-ephemeral-edition", "-AppleLanguages", "(zh-Hans)"]
        func capture(_ pose: String) throws -> [UInt8] {
            app.launchEnvironment["PADDOCK_TEST_REFLECTION"] = pose
            app.launch()
            let wall = app.buttons["tab-wall"]
            XCTAssertTrue(wall.waitForExistence(timeout: 8))
            wall.tap()
            app.buttons["sample-keepsake"].tap()
            let card = app.descendants(matching: .any).matching(identifier: "keepsake-face").firstMatch
            XCTAssertTrue(card.waitForExistence(timeout: 8))
            let shot = card.screenshot()
            let attachment = XCTAttachment(screenshot: shot)
            attachment.name = "Keepsake-\(pose)"
            attachment.lifetime = .keepAlways
            add(attachment)
            let cg = try XCTUnwrap(shot.image.cgImage)
            // Sample only the engraved section of the artwork, above the changing event metadata.
            let w = CGFloat(cg.width)
            let h = CGFloat(cg.height)
            let region = try XCTUnwrap(cg.cropping(to: CGRect(x: 0.39 * w, y: 0.36 * h,
                                                             width: 0.54 * w, height: 0.53 * h)))
            let side = 128
            var rgba = [UInt8](repeating: 0, count: side * side * 4)
            try rgba.withUnsafeMutableBytes { bytes in
                let context = try XCTUnwrap(CGContext(data: bytes.baseAddress, width: side, height: side,
                    bitsPerComponent: 8, bytesPerRow: side * 4, space: CGColorSpaceCreateDeviceRGB(),
                    bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue))
                context.draw(region, in: CGRect(x: 0, y: 0, width: side, height: side))
            }
            app.terminate()
            return rgba
        }
        let left = try capture("left")
        let right = try capture("right")
        let visiblyChanged = stride(from: 0, to: left.count, by: 4).filter { i in
            (0..<3).contains { abs(Int(left[i + $0]) - Int(right[i + $0])) > 32 }
        }
        XCTAssertGreaterThan(visiblyChanged.count, left.count / 4 / 50)
    }

    @MainActor
    private func keepScreen(_ name: String) {
        let attachment = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
    }

    @MainActor
    func testAppearanceMenuSwitchesBetweenSystemLightAndDark() {
        let app = XCUIApplication()
        app.launchArguments = ["-ephemeral-edition", "-AppleLanguages", "(zh-Hans)"]
        app.launch()
        let menu = app.buttons["appearance-menu"]
        XCTAssertTrue(menu.waitForExistence(timeout: 8))
        XCTAssertEqual(menu.value as? String, "跟随系统")
        for mode in ["深色", "浅色", "跟随系统"] {
            menu.tap()
            let option = app.buttons[mode]
            XCTAssertTrue(option.waitForExistence(timeout: 3))
            option.tap()
            let selected = NSPredicate(format: "value == %@", mode)
            let updated = XCTNSPredicateExpectation(predicate: selected, object: menu)
            XCTAssertEqual(XCTWaiter.wait(for: [updated], timeout: 4), .completed)
            keepScreen("Appearance-" + mode)
        }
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
        XCTAssertEqual(app.buttons["toggle-plan"].label, "移出行程")
        app.buttons["close-detail"].tap()
        XCTAssertTrue(app.buttons["tab-schedule"].waitForExistence(timeout: 4))
        app.buttons["tab-schedule"].tap()
        XCTAssertTrue(app.buttons["schedule-silver-arrows"].exists)
        app.buttons["global-mini-drop"].tap()
        XCTAssertTrue(app.buttons["close-detail"].waitForExistence(timeout: 3))
        XCTAssertTrue(app.staticTexts["梅赛德斯-AMG 上海站快闪"].exists)
        app.buttons["close-detail"].tap()
        XCTAssertTrue(app.buttons["tab-schedule"].exists)
    }

    @MainActor
    func testMerchAndMonzaOpenWithTheirOwnPoster() {
        let app = XCUIApplication()
        app.launchArguments = ["-ephemeral-edition", "-AppleLanguages", "(zh-Hans)"]
        app.launch()
        XCTAssertTrue(app.buttons["global-mini-drop"].waitForExistence(timeout: 8))
        for (poster, title) in [("team-kit", "adidas × Mercedes-AMG 围场系列"), ("monza", "蒙扎 · Tifosi 观赛之夜")] {
            let card = app.buttons["grid-\(poster)"]
            for _ in 0..<5 {
                if card.isHittable { break }
                app.swipeUp()
            }
            XCTAssertTrue(card.isHittable)
            card.tap()
            XCTAssertTrue(app.buttons["close-detail"].waitForExistence(timeout: 3))
            XCTAssertTrue(app.staticTexts[title].exists)
            keepScreen(poster)
            app.buttons["close-detail"].tap()
            XCTAssertTrue(app.buttons["tab-discover"].waitForExistence(timeout: 4))
        }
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
