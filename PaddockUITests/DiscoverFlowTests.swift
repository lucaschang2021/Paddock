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
        inspectTrackCollection(in: app)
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
        waitForCar("W17", in: app)
        keepScreen("Atelier-Cockpit")
        app.buttons["atelier-view-3"].tap()
        waitForCar("W17", in: app)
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
        waitForCar("W17", in: app, tint: "#9DB5C6")
        keepScreen("Atelier-Glacier")
        app.buttons["paint-cf2033"].tap()
        XCTAssertTrue(app.staticTexts["#CF2033"].waitForExistence(timeout: 5))
        waitForCar("W17", in: app, tint: "#CF2033")
        keepScreen("Atelier-Paint")
        let next = app.buttons["atelier-next"]
        XCTAssertTrue(next.waitForExistence(timeout: 8))
        next.tap()
        XCTAssertTrue(app.staticTexts["SF-26"].waitForExistence(timeout: 8))
        XCTAssertTrue(app.staticTexts["#E10B19"].waitForExistence(timeout: 5))
        app.buttons["atelier-reset"].tap()
        waitForCar("SF-26", in: app)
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
            if code == "AMR26" {
                waitForCar(code, in: app)
                XCTAssertFalse(app.segmentedControls["atelier-louvers"].exists)
            }
            if code == "R26" {
                waitForCar(code, in: app)
                XCTAssertFalse(app.segmentedControls["atelier-sidepods"].exists)
                keepScreen("Atelier-Audi")
            }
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
        waitForCar("W17", in: app)
        keepScreen("Atelier-Full")
        let strip = app.scrollViews["atelier-views"]
        XCTAssertTrue(strip.waitForExistence(timeout: 8))
        let front = app.buttons["atelier-view-5"]
        for _ in 0..<3 where !front.isHittable { strip.swipeLeft(velocity: .slow) }
        XCTAssertTrue(front.isHittable)
        front.tap()
        XCTAssertTrue(front.isSelected)
        waitForCar("W17", in: app)
        keepScreen("Atelier-Front")
        app.buttons["atelier-photos"].tap()
        XCTAssertTrue(proof.waitForExistence(timeout: 10))
        XCTAssertTrue(angles.buttons.element(boundBy: 1).isSelected)
        app.buttons["atelier-close-print"].tap()
        let exploded = app.buttons["atelier-view-10"]
        for _ in 0..<4 where !exploded.isHittable { strip.swipeLeft() }
        XCTAssertTrue(exploded.isHittable)
        exploded.tap()
        waitForCar("W17", in: app)
        keepScreen("Atelier-Exploded")
        let sidepod = app.buttons["atelier-view-12"]
        if !sidepod.isHittable { strip.swipeLeft() }
        sidepod.tap()
        XCTAssertTrue(sidepod.isSelected)
        waitForCar("W17", in: app)
        keepScreen("Atelier-Sidepod")
        let detail = app.buttons["atelier-view-11"]
        if !detail.isHittable { strip.swipeLeft() }
        detail.tap()
        XCTAssertTrue(detail.isSelected)
        waitForCar("W17", in: app)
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
        app.buttons["atelier-play"].tap()
        XCTAssertTrue(movie.waitForExistence(timeout: 15))
        XCTAssertTrue(movie.label.contains("W17"))
        let position = app.staticTexts["atelier-film-position"]
        XCTAssertTrue(position.waitForExistence(timeout: 8))
        keepScreen("Atelier-Sweep")
        let previousFrame = app.buttons["atelier-prior-frame"]
        XCTAssertTrue(previousFrame.isEnabled)
        previousFrame.tap()
        let pausedPosition = position.label
        app.buttons["atelier-next-frame"].tap()
        XCTAssertNotEqual(pausedPosition, position.label)
        app.buttons["atelier-film-close"].tap()
        XCTAssertTrue(angles.buttons.element(boundBy: 3).isSelected)
        app.buttons["atelier-close-print"].tap()
        app.buttons["atelier-reset"].tap()
        app.buttons["atelier-full"].tap()
        XCTAssertTrue(entrance.waitForExistence(timeout: 10))
        chooseCollection("track", title: "赛道版", in: app)
        XCTAssertTrue(app.staticTexts["#CF2033"].waitForExistence(timeout: 5))
        app.buttons["atelier-factory"].tap()
        XCTAssertTrue(edition.buttons.element(boundBy: 1).isSelected)
        XCTAssertTrue(app.staticTexts["#CF2033"].waitForNonExistence(timeout: 5))
        app.buttons["tab-discover"].tap()
    }

    @MainActor
    private func waitForCar(_ code: String, in app: XCUIApplication, collection: String? = nil,
                            tint: String? = nil, sidepods: String? = nil) {
        var query = app.descendants(matching: .any).matching(identifier: "atelier-stage")
            .matching(NSPredicate(format: "value ENDSWITH %@", code))
        if let collection { query = query.matching(NSPredicate(format: "value BEGINSWITH %@", collection)) }
        if let tint { query = query.matching(NSPredicate(format: "value CONTAINS %@", tint)) }
        if let sidepods { query = query.matching(NSPredicate(format: "value CONTAINS %@", sidepods)) }
        XCTAssertTrue(query.firstMatch.waitForExistence(timeout: 20), "Missing Metal frame for \(code) \(tint ?? "")")
    }

    @MainActor
    private func chooseCollection(_ key: String, title: String, in app: XCUIApplication) {
        let picker = app.buttons["atelier-series"]
        XCTAssertTrue(picker.waitForExistence(timeout: 10))
        picker.tap()
        let option = app.descendants(matching: .any)
            .matching(NSPredicate(format: "label == %@ OR identifier == %@", title, "atelier-series-" + key)).firstMatch
        XCTAssertTrue(option.waitForExistence(timeout: 8))
        option.tap()
        XCTAssertTrue(picker.waitForExistence(timeout: 10))
        XCTAssertEqual(picker.value as? String, title)
        waitForCar("W17", in: app, collection: title)
    }

    @MainActor
    private func checkTrackPrint(_ key: String, title: String, in app: XCUIApplication, capture: String? = nil) {
        // This identifier belongs to the decoded image and names its actual
        // bundle resource. A selected button alone could mask a missing JPEG.
        let image = app.descendants(matching: .any)
            .matching(identifier: "atelier-track-print-W17-" + key).firstMatch
        let choice = app.buttons["atelier-print-choice-" + key]
        guard image.waitForExistence(timeout: 10), image.frame.intersects(app.frame),
              choice.waitForExistence(timeout: 5), choice.isSelected, choice.label == title else {
            XCTFail("Missing W17 track print \(key) or selected control \(title)\n\(app.debugDescription)")
            return
        }
        guard let capture else { return }
        // UIKit can expose the canvas before the first image has been composited.
        let deadline = Date().addingTimeInterval(3)
        repeat {
            if hasPrintDetail(image.screenshot()) {
                keepScreen(capture)
                return
            }
        } while Date() < deadline
        keepScreen(capture)
        XCTFail("Blank W17 track print \(key)")
    }

    @MainActor
    private func hasPrintDetail(_ shot: XCUIScreenshot) -> Bool {
        guard let cg = shot.image.cgImage else { return false }
        // Stay inside the fitted photo, excluding black bars in either orientation.
        let w = CGFloat(cg.width), h = CGFloat(cg.height), side = min(w, h)
        let center = CGRect(x: w / 2 - side * 0.4, y: h / 2 - side * 0.175,
                            width: side * 0.8, height: side * 0.35)
        guard let crop = cg.cropping(to: center) else { return false }
        var luma = [UInt8](repeating: 0, count: 64 * 32)
        luma.withUnsafeMutableBytes { bytes in
            let context = CGContext(data: bytes.baseAddress, width: 64, height: 32, bitsPerComponent: 8,
                                    bytesPerRow: 64, space: CGColorSpaceCreateDeviceGray(),
                                    bitmapInfo: CGImageAlphaInfo.none.rawValue)
            context?.draw(crop, in: CGRect(x: 0, y: 0, width: 64, height: 32))
        }
        // Ignore isolated bright pixels and tolerate dark bodywork.
        luma.sort()
        let low = luma[luma.count / 20], high = luma[luma.count * 19 / 20]
        return high >= 12 && high - low >= 8
    }

    @MainActor
    private func inspectTrackAlbum(in app: XCUIApplication) {
        let photos = app.buttons["atelier-photos"]
        guard photos.waitForExistence(timeout: 8) else {
            XCTFail("Missing W17 Track gallery")
            return
        }
        let factory = app.staticTexts["#C6C7C8"]
        let material = app.buttons["atelier-material"]
        XCTAssertTrue(factory.exists)
        XCTAssertEqual(material.value as? String, "金属银粉")
        photos.tap()
        checkTrackPrint("front", title: "正面", in: app, capture: "Atelier-Track-PrintFront")
        XCTAssertFalse(app.buttons["atelier-compare"].exists)
        let play = app.buttons["atelier-play"]
        if play.exists {
            XCTAssertEqual(play.label, "检漆短片")
            play.tap()
            XCTAssertTrue(app.staticTexts["atelier-film-time"].waitForExistence(timeout: 15))
            XCTAssertFalse(app.staticTexts["atelier-film-position"].exists)
            XCTAssertFalse(app.buttons["atelier-next-frame"].exists)
            app.buttons["atelier-film-close"].tap()
            checkTrackPrint("front", title: "正面", in: app)
        }
        let cameras = app.scrollViews["atelier-print-views"]
        let side = app.buttons["atelier-print-choice-side"]
        for _ in 0..<3 where !side.isHittable { cameras.swipeLeft(velocity: .slow) }
        XCTAssertTrue(side.isHittable)
        side.tap()
        checkTrackPrint("side", title: "侧面", in: app, capture: "Atelier-Track-PrintSide")
        let angle = app.buttons["atelier-print-choice-angle"]
        for _ in 0..<3 where !angle.isHittable { cameras.swipeLeft(velocity: .slow) }
        XCTAssertTrue(angle.isHittable)
        angle.tap()
        checkTrackPrint("angle", title: "赛道机位", in: app)
        let toggle = app.buttons["atelier-print-paints"]
        toggle.tap()
        checkTrackPrint("mix1", title: "冰川蓝银", in: app)
        XCTAssertFalse(play.exists)
        app.buttons["atelier-print-choice-mix2"].tap()
        checkTrackPrint("mix2", title: "曜石黑", in: app)
        toggle.tap()
        checkTrackPrint("angle", title: "赛道机位", in: app)
        let survey = app.buttons["atelier-print-choice-survey"]
        for _ in 0..<3 where !survey.isHittable { cameras.swipeLeft(velocity: .slow) }
        XCTAssertTrue(survey.isHittable)
        survey.tap()
        checkTrackPrint("survey", title: "结构机位", in: app, capture: "Atelier-Track-PrintSurvey")
        toggle.tap()
        checkTrackPrint("mix2", title: "曜石黑", in: app)
        toggle.tap()
        checkTrackPrint("survey", title: "结构机位", in: app)
        let close = app.buttons["atelier-close-print"]
        close.tap()
        XCTAssertTrue(photos.waitForExistence(timeout: 8))
        XCTAssertTrue(app.buttons["atelier-view-5"].isSelected)
        XCTAssertTrue(app.staticTexts["atelier-special"].exists)
        XCTAssertTrue(factory.exists)
        XCTAssertEqual(material.value as? String, "金属银粉")

        // Opening a selected team paint goes straight to its render. Browsing
        // other prints leaves both the live paint and the live camera alone.
        material.tap()
        let peacock = app.descendants(matching: .any)
            .matching(NSPredicate(format: "label BEGINSWITH %@ OR identifier == %@", "孔雀青", "atelier-mix-2")).firstMatch
        XCTAssertTrue(peacock.waitForExistence(timeout: 8))
        peacock.tap()
        let shade = app.staticTexts["#00AD9B"]
        XCTAssertTrue(shade.waitForExistence(timeout: 8))
        XCTAssertTrue(app.segmentedControls["atelier-edition"].buttons.element(boundBy: 0).isSelected)
        photos.tap()
        checkTrackPrint("mix3", title: "孔雀青", in: app, capture: "Atelier-Track-PrintPeacock")
        toggle.tap()
        checkTrackPrint("front", title: "正面", in: app)
        close.tap()
        XCTAssertTrue(shade.waitForExistence(timeout: 8))
        XCTAssertTrue(app.buttons["atelier-view-5"].isSelected)
        XCTAssertEqual(material.value as? String, "双色变色漆")
        app.buttons["atelier-factory"].tap()
        XCTAssertTrue(app.staticTexts["atelier-special"].waitForExistence(timeout: 5))
        XCTAssertTrue(shade.waitForNonExistence(timeout: 5))
        XCTAssertTrue(factory.exists)
        XCTAssertEqual(material.value as? String, "金属银粉")
    }

    @MainActor
    private func inspectNose(_ code: String, in app: XCUIApplication) {
        let controls = code == "R26" ? "sidepods" : (code == "A526" ? "alpine-nose" : "cadillac-nose")
        let picker = app.segmentedControls["atelier-" + controls]
        XCTAssertTrue(picker.waitForExistence(timeout: 8))
        let race = picker.buttons.element(boundBy: 0)
        let fitted = picker.buttons.element(boundBy: code == "R26" ? 2 : 1)
        XCTAssertTrue(race.isSelected)
        XCTAssertEqual(fitted.label, "展车鼻锥")
        let strip = app.scrollViews["atelier-views"]
        let front = app.buttons["atelier-view-3"]
        for _ in 0..<3 where !front.isHittable { strip.swipeLeft(velocity: .slow) }
        front.tap()
        let initial = code == "R26" ? "原版侧箱" : "赛道鼻锥"
        waitForCar(code, in: app, collection: "赛道版", sidepods: initial)
        keepScreen("Atelier-Track-" + code + "-Race-Nose")
        fitted.tap()
        waitForCar(code, in: app, collection: "赛道版", sidepods: "展车鼻锥")
        XCTAssertTrue(fitted.isSelected && front.isSelected)
        keepScreen("Atelier-Track-" + code + "-Show-Nose")
        race.tap()
        waitForCar(code, in: app, collection: "赛道版", sidepods: initial)
        XCTAssertTrue(race.isSelected && front.isSelected)
        app.buttons["atelier-reset"].tap()
        for _ in 0..<3 where !app.buttons["atelier-view-0"].isHittable { strip.swipeRight() }
        waitForCar(code, in: app, sidepods: initial)
    }

    @MainActor
    private func inspectR26Sidepods(in app: XCUIApplication) {
        inspectTrackKit("R26", id: "sidepods", names: ("原版侧箱", "巴林侧箱"),
                        camera: 1, view: "Side", printKey: "angle", in: app)
    }

    @MainActor
    private func inspectTrackKit(_ code: String, id: String, names: (original: String, bahrain: String),
                                 camera: Int, view: String, printKey: String, in app: XCUIApplication) {
        let options = app.segmentedControls["atelier-" + id]
        let capture = "Atelier-Track-" + code
        XCTAssertTrue(options.waitForExistence(timeout: 8))
        let original = options.buttons.element(boundBy: 0), bahrain = options.buttons.element(boundBy: 1)
        XCTAssertEqual(original.label, names.original)
        XCTAssertEqual(bahrain.label, names.bahrain)
        XCTAssertTrue(original.isSelected)
        let strip = app.scrollViews["atelier-views"]
        let preset = app.buttons["atelier-view-\(camera)"]
        for _ in 0..<3 where !preset.isHittable { strip.swipeLeft(velocity: .slow) }
        preset.tap()
        XCTAssertTrue(preset.isSelected)
        waitForCar(code, in: app, collection: "赛道版", sidepods: names.original)
        keepScreen(capture + "-Original-" + view)
        bahrain.tap()
        waitForCar(code, in: app, collection: "赛道版", sidepods: names.bahrain)
        XCTAssertTrue(bahrain.isSelected)
        XCTAssertTrue(preset.isSelected)
        keepScreen(capture + "-Bahrain-" + view)

        app.buttons["atelier-photos"].tap()
        let printBody = app.staticTexts["atelier-print-" + id]
        let angle = app.descendants(matching: .any)
            .matching(identifier: "atelier-track-print-" + code + "-" + printKey).firstMatch
        XCTAssertTrue(angle.waitForExistence(timeout: 10))
        XCTAssertEqual(printBody.label, names.bahrain)
        keepScreen(capture + "-Bahrain-Print")
        app.buttons["atelier-print-paints"].tap()
        XCTAssertEqual(printBody.label, names.original)
        app.buttons["atelier-print-paints"].tap()
        XCTAssertTrue(angle.waitForExistence(timeout: 10))
        XCTAssertEqual(printBody.label, names.bahrain)
        app.buttons["atelier-close-print"].tap()
        XCTAssertTrue(options.waitForExistence(timeout: 8))
        XCTAssertTrue(bahrain.isSelected)
        XCTAssertTrue(preset.isSelected)
        original.tap()
        waitForCar(code, in: app, sidepods: names.original)
        XCTAssertTrue(preset.isSelected)
        app.buttons["atelier-reset"].tap()
        for _ in 0..<3 where !app.buttons["atelier-view-0"].isHittable { strip.swipeRight() }
        waitForCar(code, in: app, sidepods: names.original)
        // Move to the next team while another fit may still be loading.
        bahrain.tap()
    }

    @MainActor
    private func inspectTrackCollection(in app: XCUIApplication) {
        let picker = app.buttons["atelier-series"]
        XCTAssertTrue(picker.waitForExistence(timeout: 10))
        XCTAssertEqual(picker.value as? String, "赛道版")
        let edition = app.segmentedControls["atelier-edition"]
        XCTAssertTrue(edition.buttons.element(boundBy: 1).isSelected)
        let next = app.buttons["atelier-next"]
        for code in ["W17", "SF-26", "MCL40", "RB22", "AMR26", "A526", "FW48",
                     "VCARB 03", "VF-26", "R26", "MAC-26"] {
            if code != "W17" { next.tap() }
            XCTAssertTrue(app.staticTexts[code].waitForExistence(timeout: 10), code)
            waitForCar(code, in: app)
            let trackName = "Atelier-Track-" + code.replacingOccurrences(of: " ", with: "-")
            keepScreen(trackName)
            // W17 has a side/print pair below. R26 records both sides of
            // its bodywork selector in inspectR26Sidepods. The other nine
            // need the same side preset to check the actual Metal lettering.
            if code != "W17" && code != "R26" {
                let side = app.buttons["atelier-view-1"]
                let strip = app.scrollViews["atelier-views"]
                for _ in 0..<3 where !side.isHittable { strip.swipeRight(velocity: .slow) }
                XCTAssertTrue(side.isHittable, code)
                side.tap()
                XCTAssertTrue(side.isSelected, code)
                waitForCar(code, in: app, collection: "赛道版")
                keepScreen(trackName + "-Side")
                app.buttons["atelier-reset"].tap()
                waitForCar(code, in: app, collection: "赛道版")
            }
            if code == "RB22" || code == "VF-26" {
                let intake = code == "RB22" ? "redbull-intake" : "haas-intake"
                inspectTrackKit(code, id: intake, names: ("原版进气口", "巴林短翼"),
                                camera: 4, view: "Cockpit", printKey: "survey", in: app)
            } else {
                XCTAssertFalse(app.segmentedControls["atelier-redbull-intake"].exists)
                XCTAssertFalse(app.segmentedControls["atelier-haas-intake"].exists)
            }
            if ["R26", "MAC-26", "A526"].contains(code) { inspectNose(code, in: app) }
            if code == "R26" { inspectR26Sidepods(in: app) }
            else { XCTAssertFalse(app.segmentedControls["atelier-sidepods"].exists) }
            if code == "AMR26" {
                inspectTrackKit(code, id: "louvers", names: ("原版百叶", "巴林百叶"),
                                camera: 4, view: "Cockpit", printKey: "survey", in: app)
            } else {
                XCTAssertFalse(app.segmentedControls["atelier-louvers"].exists)
            }
        }
        next.tap()
        waitForCar("W17", in: app)
        let views = app.scrollViews["atelier-views"]
        // Keep both the live W17 side and the decoded side print as evidence.
        let profile = app.buttons["atelier-view-1"]
        for _ in 0..<3 where !profile.isHittable { views.swipeRight(velocity: .slow) }
        for (index, name) in [(1, "Side"), (4, "Cockpit"), (5, "Front")] {
            let button = app.buttons["atelier-view-\(index)"]
            for _ in 0..<3 where !button.isHittable { views.swipeLeft(velocity: .slow) }
            XCTAssertTrue(button.isHittable)
            button.tap()
            XCTAssertTrue(button.isSelected)
            waitForCar("W17", in: app)
            keepScreen("Atelier-Track-" + name)
        }
        let lamp = app.buttons["atelier-lamp"]
        lamp.tap()
        let position = app.sliders["atelier-lamp-position"]
        XCTAssertTrue(position.waitForExistence(timeout: 8))
        position.adjust(toNormalizedSliderPosition: 0.28)
        keepScreen("Atelier-Track-Light")
        lamp.tap()
        inspectTrackAlbum(in: app)
        app.buttons["atelier-reset"].tap()
        for _ in 0..<3 where !app.buttons["atelier-view-0"].isHittable { views.swipeRight() }
        waitForCar("W17", in: app)
        let red = app.buttons["paint-cf2033"]
        red.tap()
        XCTAssertTrue(app.staticTexts["#CF2033"].waitForExistence(timeout: 5))
        XCTAssertTrue(edition.buttons.element(boundBy: 0).isSelected)
        waitForCar("W17", in: app, collection: "赛道版", tint: "#CF2033")
        keepScreen("Atelier-Track-Custom")
        edition.buttons.element(boundBy: 1).tap()
        XCTAssertTrue(app.staticTexts["#CF2033"].waitForNonExistence(timeout: 5))
        XCTAssertTrue(app.staticTexts["atelier-special"].exists)
        red.tap()
        chooseCollection("studio", title: "创意版", in: app)
        XCTAssertFalse(app.staticTexts["#CF2033"].exists)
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
