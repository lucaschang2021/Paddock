import UIKit
import XCTest

final class DiscoverFlowTests: XCTestCase {
    @MainActor
    func testAtelier() {
        let app = XCUIApplication()
        app.launchArguments = ["-ephemeral-edition", "-AppleLanguages", "(zh-Hans)"]
        app.launch()
        let entrance = app.buttons["tab-atelier"]
        XCTAssertTrue(entrance.waitForExistence(timeout: 40))
        entrance.tap()
        let stage = app.descendants(matching: .any).matching(identifier: "atelier-stage").firstMatch
        XCTAssertTrue(stage.waitForExistence(timeout: 25), app.debugDescription)
        XCTAssertTrue(app.staticTexts["W17"].waitForExistence(timeout: 8))
        keepScreen("Atelier-W17")
        app.buttons["atelier-photos"].tap()
        let proof = app.descendants(matching: .any).matching(identifier: "atelier-print").firstMatch
        XCTAssertTrue(proof.waitForExistence(timeout: 10))
        keepScreen("Atelier-PrintHero")
        let angles = app.segmentedControls["atelier-print-views"]
        angles.buttons.element(boundBy: 1).tap()
        XCTAssertTrue(proof.waitForExistence(timeout: 10))
        keepScreen("Atelier-PrintFront")
        proof.doubleTap()
        keepScreen("Atelier-Print")
        angles.buttons.element(boundBy: 2).tap()
        XCTAssertTrue(proof.waitForExistence(timeout: 10))
        keepScreen("Atelier-PrintCockpit")
        app.buttons["atelier-compare"].tap()
        let divider = app.sliders["atelier-compare-slider"]
        XCTAssertTrue(divider.waitForExistence(timeout: 10))
        divider.adjust(toNormalizedSliderPosition: 0.35)
        keepScreen("Atelier-Finishes")
        app.buttons["atelier-compare-close"].tap()
        XCTAssertTrue(angles.buttons.element(boundBy: 2).isSelected)
        app.buttons["atelier-play"].tap()
        let movie = app.descendants(matching: .any).matching(identifier: "atelier-film").firstMatch
        XCTAssertTrue(movie.waitForExistence(timeout: 15))
        keepScreen("Atelier-Film")
        app.buttons["atelier-film-close"].tap()
        XCTAssertTrue(angles.buttons.element(boundBy: 2).isSelected)
        app.buttons["atelier-print-paints"].tap()
        let mixPrints = app.segmentedControls["atelier-print-mixes"]
        XCTAssertTrue(mixPrints.waitForExistence(timeout: 10))
        XCTAssertTrue(mixPrints.buttons.element(boundBy: 0).isSelected)
        keepScreen("Atelier-PrintGlacier")
        proof.doubleTap()
        mixPrints.buttons.element(boundBy: 2).tap()
        XCTAssertTrue(mixPrints.buttons.element(boundBy: 2).isSelected)
        keepScreen("Atelier-PrintPeacock")
        app.buttons["atelier-print-paints"].tap()
        XCTAssertTrue(angles.waitForExistence(timeout: 10))
        XCTAssertTrue(angles.buttons.element(boundBy: 2).isSelected)
        app.buttons["atelier-close-print"].tap()
        app.buttons["atelier-view-4"].tap()
        keepScreen("Atelier-Cockpit")
        app.buttons["atelier-view-3"].tap()
        keepScreen("Atelier-Wolf")
        app.buttons["atelier-reset"].tap()
        stage.swipeRight()
        app.buttons["atelier-material"].tap()
        let glacier = app.descendants(matching: .any)
            .matching(NSPredicate(format: "label BEGINSWITH %@ OR identifier == %@", "冰川蓝银", "atelier-mix-0")).firstMatch
        XCTAssertTrue(glacier.waitForExistence(timeout: 8))
        glacier.tap()
        XCTAssertTrue(app.staticTexts["#9DB5C6"].waitForExistence(timeout: 8))
        XCTAssertTrue(app.staticTexts["冰川蓝银"].waitForExistence(timeout: 5))
        keepScreen("Atelier-Glacier")
        app.buttons["paint-cf2033"].tap()
        XCTAssertTrue(app.staticTexts["#CF2033"].waitForExistence(timeout: 5))
        keepScreen("Atelier-Paint")
        let next = app.buttons["atelier-next"]
        XCTAssertTrue(next.waitForExistence(timeout: 8))
        next.tap()
        XCTAssertTrue(app.staticTexts["SF-26"].waitForExistence(timeout: 8))
        XCTAssertTrue(app.staticTexts["#E10B19"].waitForExistence(timeout: 5))
        app.buttons["atelier-reset"].tap()
        keepScreen("Atelier-Ferrari")
        let material = app.buttons["atelier-material"]
        XCTAssertTrue(material.waitForExistence(timeout: 5))
        material.tap()
        let chrome = app.descendants(matching: .any)
            .matching(NSPredicate(format: "label == %@ OR identifier == %@", "液态铬", "atelier-finish-5")).firstMatch
        XCTAssertTrue(chrome.waitForExistence(timeout: 5))
        chrome.tap()
        XCTAssertTrue(material.waitForExistence(timeout: 5))
        XCTAssertEqual(material.value as? String, "液态铬")
        for code in ["MCL40","RB22","AMR26","A526","FW48","VCARB 03","VF-26","R26","MAC-26","W17"] {
            next.tap()
            XCTAssertTrue(app.staticTexts[code].waitForExistence(timeout: 5), code)
            if code == "R26" { keepScreen("Atelier-Audi") }
        }
        XCTAssertTrue(app.staticTexts["#CF2033"].waitForExistence(timeout: 5))
        XCTAssertEqual(material.value as? String, "金属银粉")
        next.tap()
        XCTAssertEqual(material.value as? String, "液态铬")
        app.buttons["atelier-factory"].tap()
        app.buttons["atelier-previous"].tap()
        app.buttons["atelier-factory"].tap()
        let edition = app.segmentedControls["atelier-edition"]
        edition.buttons.element(boundBy: 0).tap()
        XCTAssertTrue(app.staticTexts["atelier-season"].waitForExistence(timeout: 8))
        edition.buttons.element(boundBy: 1).tap()
        app.buttons["atelier-full"].tap()
        XCTAssertFalse(entrance.exists)
        keepScreen("Atelier-Full")
        let strip = app.scrollViews["atelier-views"]
        XCTAssertTrue(strip.waitForExistence(timeout: 8))
        let front = app.buttons["atelier-view-5"]
        for _ in 0..<3 where !front.isHittable { strip.swipeLeft(velocity: .slow) }
        XCTAssertTrue(front.isHittable)
        front.tap()
        XCTAssertTrue(front.isSelected)
        keepScreen("Atelier-Front")
        app.buttons["atelier-photos"].tap()
        XCTAssertTrue(proof.waitForExistence(timeout: 10))
        XCTAssertTrue(angles.buttons.element(boundBy: 1).isSelected)
        app.buttons["atelier-close-print"].tap()
        let exploded = app.buttons["atelier-view-10"]
        for _ in 0..<4 where !exploded.isHittable { strip.swipeLeft() }
        XCTAssertTrue(exploded.isHittable)
        exploded.tap()
        keepScreen("Atelier-Exploded")
        let detail = app.buttons["atelier-view-11"]
        if !detail.isHittable { strip.swipeLeft() }
        detail.tap()
        XCTAssertTrue(detail.isSelected)
        keepScreen("Atelier-Feature")
        let lamp = app.buttons["atelier-lamp"]
        lamp.tap()
        let rail = app.sliders["atelier-lamp-position"]
        XCTAssertTrue(rail.waitForExistence(timeout: 8))
        rail.adjust(toNormalizedSliderPosition: 0.35)
        let firstPosition = rail.value as? String
        keepScreen("Atelier-LightForward")
        rail.adjust(toNormalizedSliderPosition: 0.70)
        XCTAssertNotEqual(firstPosition, rail.value as? String)
        keepScreen("Atelier-LightAft")
        lamp.tap()
        XCTAssertTrue(rail.waitForNonExistence(timeout: 8))
        XCTAssertTrue(detail.isSelected)
        app.buttons["atelier-photos"].tap()
        XCTAssertTrue(proof.waitForExistence(timeout: 10))
        XCTAssertTrue(angles.buttons.element(boundBy: 3).isSelected)
        keepScreen("Atelier-PrintFeature")
        app.buttons["atelier-close-print"].tap()
        app.buttons["atelier-reset"].tap()
        app.buttons["atelier-full"].tap()
        XCTAssertTrue(entrance.waitForExistence(timeout: 10))
        app.buttons["tab-discover"].tap()
    }

    @MainActor
    func testEnglishDiscoverLayoutAtStandardAndLargeTextSizes() {
        let app = XCUIApplication()
        for (size, name) in [("UICTContentSizeCategoryL", "English-Discover"),
                             ("UICTContentSizeCategoryXXXL", "English-Discover-Large")] {
            app.launchArguments = ["-ephemeral-edition", "-paddock.reader.language", "en",
                                   "-UIPreferredContentSizeCategoryName", size]
            app.launch()
            let first = app.buttons["feature-silver-arrows"]
            XCTAssertTrue(first.waitForExistence(timeout: 15))
            XCTAssertTrue(first.label.contains("Mercedes-AMG Shanghai Pop-up"))
            let left = app.buttons["grid-pit-coffee"]
            let right = app.buttons["grid-monza"]
            let mini = app.buttons["global-mini-drop"]
            let bottom = mini.exists ? mini.frame.minY : app.buttons["tab-discover"].frame.minY
            for _ in 0..<5 {
                if right.isHittable && right.frame.maxY <= bottom { break }
                app.swipeUp()
            }
            XCTAssertTrue(left.isHittable && right.isHittable)
            XCTAssertEqual(left.frame.minY, right.frame.minY, accuracy: 1)
            XCTAssertTrue(right.label.contains("Monza Tifosi Watch Party"))
            for (id, title) in [("discover", "Discover"), ("schedule", "Schedule"),
                                ("wall", "My Wall"), ("profile", "Me")] {
                let tab = app.buttons["tab-" + id]
                XCTAssertTrue(tab.isHittable)
                XCTAssertEqual(tab.label, title)
                XCTAssertGreaterThanOrEqual(tab.frame.height, 44)
            }
            keepScreen(name)
            app.terminate()
        }
    }

    @MainActor
    func testLanguageChangesImmediatelyAndSurvivesRelaunch() {
        let app = XCUIApplication()
        app.launchArguments = ["-ephemeral-edition", "-AppleLanguages", "(zh-Hans)"]
        app.launch()
        func choose(_ code: String) {
            let profile = app.buttons["tab-profile"]
            XCTAssertTrue(profile.waitForExistence(timeout: 12))
            profile.tap()
            app.buttons["profile-settings"].tap()
            app.buttons["settings-language"].tap()
            let row = app.buttons["language-" + code]
            XCTAssertTrue(row.waitForExistence(timeout: 5))
            row.tap()
            let selected = XCTNSPredicateExpectation(predicate: NSPredicate(format: "selected == YES"), object: row)
            // Switching scripts can rebuild the accessibility tree before XCTest can read the row.
            XCTAssertEqual(XCTWaiter.wait(for: [selected], timeout: 30), .completed, "Selected language: " + code)
        }
        func closeLanguage() {
            app.navigationBars.buttons.element(boundBy: 0).tap()
            app.buttons["close-settings"].tap()
        }
        choose("en")
        XCTAssertTrue(app.navigationBars["Language"].waitForExistence(timeout: 15))
        closeLanguage()
        XCTAssertEqual(app.buttons["tab-schedule"].label, "Schedule")
        app.terminate()
        app.launch()
        XCTAssertTrue(app.staticTexts["Featured"].waitForExistence(timeout: 12))
        XCTAssertEqual(app.buttons["tab-wall"].label, "My Wall")
        choose("zh-Hant")
        XCTAssertTrue(app.navigationBars["語言"].waitForExistence(timeout: 15))
        closeLanguage()
        XCTAssertEqual(app.buttons["tab-wall"].label, "收藏牆")
        choose("zh-Hans")
        XCTAssertTrue(app.navigationBars["语言"].waitForExistence(timeout: 15))
        closeLanguage()
        XCTAssertEqual(app.buttons["tab-wall"].label, "收藏墙")
        choose("system")
        closeLanguage()
        XCTAssertEqual(app.buttons["tab-wall"].label, "收藏墙")
    }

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
        app.segmentedControls["wall-section"].buttons["收藏活动"].tap()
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
        let editions = ["silver-arrows", "team-kit", "pit-coffee", "monza"]
        func sampleArtwork(_ shot: XCUIScreenshot) throws -> [UInt8] {
            let cg = try XCTUnwrap(shot.image.cgImage)
            let w = CGFloat(cg.width)
            let h = min(CGFloat(cg.height), w / 1.55)
            let top = (CGFloat(cg.height) - h) / 2
            let region = try XCTUnwrap(cg.cropping(to: CGRect(x: 0.14 * w, y: top + 0.15 * h,
                                                              width: 0.83 * w, height: 0.70 * h)))
            let side = 160
            var rgba = [UInt8](repeating: 0, count: side * side * 4)
            try rgba.withUnsafeMutableBytes { bytes in
                let context = try XCTUnwrap(CGContext(data: bytes.baseAddress, width: side, height: side,
                    bitsPerComponent: 8, bytesPerRow: side * 4, space: CGColorSpaceCreateDeviceRGB(),
                    bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue))
                context.draw(region, in: CGRect(x: 0, y: 0, width: side, height: side))
            }
            return rgba
        }
        func capture(_ pose: String) throws -> [String: [UInt8]] {
            app.launchEnvironment["PADDOCK_TEST_REFLECTION"] = pose
            app.launch()
            let wall = app.buttons["tab-wall"]
            XCTAssertTrue(wall.waitForExistence(timeout: 8))
            wall.tap()
            app.buttons["sample-keepsake"].tap()
            var frames: [String: [UInt8]] = [:]
            for edition in editions {
                let row = app.buttons["sample-" + edition]
                for _ in 0..<4 where !row.isHittable { app.swipeUp() }
                XCTAssertTrue(row.isHittable)
                row.tap()
                let card = app.descendants(matching: .any).matching(identifier: "keepsake-face").firstMatch
                XCTAssertTrue(card.waitForExistence(timeout: 8))
                let shot = card.screenshot()
                let attachment = XCTAttachment(screenshot: shot)
                attachment.name = "Keepsake-\(edition)-\(pose)"
                attachment.lifetime = .keepAlways
                add(attachment)
                frames[edition] = try sampleArtwork(shot)
                app.buttons["close-detail"].tap()
            }
            app.terminate()
            return frames
        }
        let left = try capture("left")
        let right = try capture("right")
        for edition in editions {
            let a = try XCTUnwrap(left[edition])
            let b = try XCTUnwrap(right[edition])
            let visiblyChanged = stride(from: 0, to: a.count, by: 4).filter { i in
                (0..<3).contains { abs(Int(a[i + $0]) - Int(b[i + $0])) > 28 }
            }
            XCTAssertGreaterThan(visiblyChanged.count, a.count / 4 / 80, edition)
        }
    }

    @MainActor
    func testKeepsakeCanOrbitAcrossBothEdgesAndReadTheBack() {
        let app = XCUIApplication()
        app.launchArguments = ["-ephemeral-edition", "-AppleLanguages", "(zh-Hans)"]
        app.launch()
        let wall = app.buttons["tab-wall"]
        XCTAssertTrue(wall.waitForExistence(timeout: 8))
        wall.tap()
        app.buttons["sample-keepsake"].tap()
        let sample = app.buttons["sample-pit-coffee"]
        for _ in 0..<4 where !sample.isHittable { app.swipeUp() }
        sample.tap()
        let card = app.descendants(matching: .any).matching(identifier: "keepsake-face").firstMatch
        XCTAssertTrue(card.waitForExistence(timeout: 5))
        let width = app.windows.firstMatch.frame.width / 1.21
        func drag(_ x: CGFloat, _ y: CGFloat) {
            let center = card.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5))
            let start = center.withOffset(CGVector(dx: -x * width / 2, dy: -y * width / 2))
            let end = center.withOffset(CGVector(dx: x * width / 2, dy: y * width / 2))
            start.press(forDuration: 0.12, thenDragTo: end)
        }
        func expect(_ side: String) {
            let state = XCTNSPredicateExpectation(predicate: NSPredicate(format: "value == %@", side), object: card)
            XCTAssertEqual(XCTWaiter.wait(for: [state], timeout: 3), .completed, side)
        }
        expect("正面")
        keepScreen("Orbit-front")
        drag(0.19, -0.08)
        keepScreen("Orbit-oblique")
        let reset = app.buttons["keepsake-reset"]
        reset.tap()
        let upright = XCTNSPredicateExpectation(predicate: NSPredicate(format: "enabled == false"), object: reset)
        XCTAssertEqual(XCTWaiter.wait(for: [upright], timeout: 3), .completed)
        expect("正面")
        drag(0.36, 0)
        expect("卡边")
        keepScreen("Orbit-edge")
        drag(0.36, 0)
        expect("背面")
        keepScreen("Orbit-back")
        drag(0.72, 0)
        expect("正面")
        drag(0, 0.72)
        expect("背面")
        app.buttons["keepsake-flip"].tap()
        expect("正面")
        app.buttons["close-detail"].tap()
        XCTAssertTrue(wall.waitForExistence(timeout: 4))
    }

    @MainActor
    private func keepScreen(_ name: String) {
        let attachment = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
    }

    @MainActor
    func testDiscoverLocationFiltersFeaturedAndDirectory() {
        let app = XCUIApplication()
        app.launchArguments = ["-ephemeral-edition", "-AppleLanguages", "(zh-Hans)"]
        app.launch()

        let location = app.buttons["filter-location"]
        XCTAssertTrue(location.waitForExistence(timeout: 8))
        XCTAssertLessThan(location.frame.midX, app.buttons["appearance-menu"].frame.midX)
        XCTAssertEqual(location.value as? String, "全球")
        func choose(_ country: String, _ cityID: String) {
            location.tap()
            let search = app.searchFields.firstMatch
            XCTAssertTrue(search.waitForExistence(timeout: 8))
            search.tap()
            search.typeText(country)
            let region = app.buttons["country-" + country]
            XCTAssertTrue(region.waitForExistence(timeout: 8))
            if country == "CN" { keepScreen("Discover-countries") }
            region.tap()
            let city = app.buttons["city-" + cityID]
            XCTAssertTrue(city.waitForExistence(timeout: 8))
            if country == "CN" { keepScreen("Discover-cities") }
            city.tap()
        }
        choose("CN", "1796236")
        XCTAssertTrue(app.buttons["feature-silver-arrows"].waitForExistence(timeout: 8))
        XCTAssertTrue((location.value as? String)?.contains("上海") == true)
        XCTAssertTrue(app.buttons["grid-pit-coffee"].exists)
        XCTAssertTrue(app.buttons["grid-silver-arrows"].exists)
        XCTAssertFalse(app.buttons["grid-team-kit"].exists)
        keepScreen("Discover-Shanghai")

        choose("JP", "1850147")
        XCTAssertTrue(app.buttons["选择其他城市"].waitForExistence(timeout: 8))
        XCTAssertFalse(app.buttons["feature-silver-arrows"].exists)
        location.tap()
        app.buttons["all-cities"].tap()
        XCTAssertTrue(app.buttons["feature-silver-arrows"].waitForExistence(timeout: 8))
        XCTAssertEqual(location.value as? String, "全球")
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
