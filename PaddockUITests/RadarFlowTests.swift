import XCTest
#if PADDOCK_CLOUD_TEST && targetEnvironment(simulator)
import CryptoKit
import UIKit
#endif

final class RadarFlowTests: XCTestCase {
    private let id = "82966a76-4601-4ebb-b95c-32aeebdb601a"

    @MainActor
    private func launch(_ base: String, pushes: Bool = false, replay: Bool = false) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = ["-ephemeral-radar", "-AppleLanguages", "(zh-Hans)"]
        app.launchEnvironment["PADDOCK_API_BASE_URL"] = base
        #if MUSE_INTEGRATION
        if pushes {
            app.launchEnvironment["PADDOCK_SIMULATED_PUSH"] = "1"
        }
        // The replay must negotiate live updates on the same list endpoint as
        // the app. No injected feature flag may hide a missing server capability.
        else if !replay { app.launchEnvironment["PADDOCK_LIVE_HINTS"] = "1" }
        if replay { app.launchEnvironment["PADDOCK_PUSH_REPLAY_DAY"] = "2026-12-19" }
        #endif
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

    #if MUSE_INTEGRATION
    #if PADDOCK_CLOUD_TEST && targetEnvironment(simulator)
    @MainActor
    private func approvedPilot() throws -> (String, String) {
        continueAfterFailure = false
        let environment = ProcessInfo.processInfo.environment
        let host = try XCTUnwrap(environment["PADDOCK_CLOUD_HOST"])
        let presence = try XCTUnwrap(environment["PADDOCK_CLOUD_PRESENCE"])
        let digest = SHA256.hash(data: Data(host.utf8)).map { String(format: "%02x", $0) }.joined()
        struct UnapprovedOrigin: Error {}
        guard digest == "55b5d9a8d45851d555f38f552a8936b93b7d5c43435290f694e63d317570804c",
              ["both", "munich", "trio"].contains(presence) else { throw UnapprovedOrigin() }
        return (host, presence)
    }

    /// iOS 26 can put the Safari toolbar tutorial in front of both the
    /// outbound prompt and WebKit. Only close the named native tutorial on
    /// the disposable simulator. Never tap a button on the external ticket site.
    @MainActor
    private func dismissToolbarTip(_ safari: XCUIApplication) -> Bool {
        let title = NSPredicate(format: "label CONTAINS[c] %@ AND label CONTAINS[c] %@",
                                "View Bookmarks", "Share Menu")
        let item = safari.descendants(matching: .any).matching(title).firstMatch
        guard item.exists, !safari.webViews.descendants(matching: .any)
            .matching(title).firstMatch.exists else { return false }
        let button = NSPredicate(format:
            "label BEGINSWITH[c] %@ OR label BEGINSWITH[c] %@ OR identifier CONTAINS[c] %@ OR identifier CONTAINS[c] %@",
            "Dismiss", "Close", "tipclose", "closebutton")
        let options = safari.buttons.matching(button).allElementsBoundByIndex
        let box = item.frame
        let close = options.filter { choice in
            let point = choice.frame
            return point.midX > box.midX && point.midY > box.minY - 40 &&
                point.midY < box.minY + 65 && choice.isHittable
        }
        print("SAFARI_TOOLBAR_TIP named=true close=\(close.count)")
        if close.count == 1, !safari.webViews.buttons.matching(button).firstMatch.exists {
            close[0].tap()
        } else {
            // Tapping the tutorial's own non-interactive illustration dismisses
            // some presentations. It may also be a single accessibility button.
            guard item.isHittable, item.elementType == .button else { return false }
            item.tap()
        }
        return item.waitForNonExistence(timeout: 5)
    }

    /// A grid button can be hittable through a strip above the tab bar.
    /// Frame the entire poster and its facts before capturing or tapping.
    @MainActor
    private func frameDirectoryCard(_ row: XCUIElement, in app: XCUIApplication) {
        reveal(row, in: app)
        let screen = app.frame
        let usable = screen.inset(by: UIEdgeInsets(top: 58, left: 0, bottom: 92, right: 0))
        for _ in 0..<6 {
            let box = row.frame
            if box.width > screen.width * 0.3, box.height > box.width,
               usable.contains(box), row.isHittable {
                print("DISCOVER_CARD top=\(Int(box.minY)) bottom=\(Int(box.maxY)) viewport=\(Int(screen.height))")
                return
            }
            let travel = min(screen.height * 0.42, max(80, abs(box.midY - usable.midY)))
            let upwards = box.midY >= usable.midY
            let start = app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: upwards ? 0.72 : 0.22))
            let end = start.withOffset(CGVector(dx: 0, dy: upwards ? -travel : travel))
            start.press(forDuration: 0.08, thenDragTo: end, withVelocity: .slow, thenHoldForDuration: 0.15)
        }
        XCTFail("Expected a fully visible public event card above the tab bar")
    }

    /// One web view must match every ticket condition in a single query,
    /// twice. Avoid copying the entire external page into the test process.
    @MainActor
    private func stableTicket(_ safari: XCUIApplication, name: String,
                              forbidden: [String]) -> Int64? {
        let title = NSPredicate(format: "label CONTAINS[c] %@ AND label CONTAINS[c] %@",
                                "Formula 1", "Munich")
        let venue = NSPredicate(format: "label CONTAINS[c] %@", "Pineapple Park")
        let action = NSPredicate(format: "label CONTAINS[c] %@ OR label CONTAINS[c] %@",
                                 "Get tickets", "Tickets kaufen")
        let target = safari.webViews.containing(title).containing(venue).containing(action).firstMatch
        let other = NSCompoundPredicate(orPredicateWithSubpredicates:
            forbidden.map { NSPredicate(format: "label CONTAINS %@", $0) })
        // Safari can report foreground before its first window gets a frame.
        // Never reuse that launch-time rectangle after a toolbar/tip change.
        let expiry = Date().addingTimeInterval(125)
        var first: Int64?
        let started = Date()
        var passes = 0
        var queryMS = 0
        var printed = Set<String>()
        repeat {
            // The ticket check is read-only. No app-opening prompt needs a tap
            // here. Searching the whole Safari tree for a toolbar lesson on
            // every load also stalls while a large page is being constructed.
            let began = Date()
            passes += 1
            var visible = false
            if safari.state == .runningForeground && target.exists {
                let bounds = safari.frame
                let web = target.frame
                let viewport = bounds.isEmpty
                    ? CGRect(origin: .zero, size: XCUIScreen.main.screenshot().image.size) : bounds
                let pageInView = !web.intersection(viewport).isEmpty
                // Some WebKit roots expose only a virtual accessibility
                // container. Its actual title must then intersect the screen.
                let heading = target.descendants(matching: .any).matching(title).firstMatch
                let inView = pageInView || (web.isEmpty && heading.exists &&
                    !heading.frame.intersection(viewport).isEmpty)
                let marker = "TICKET_VIEW appEmpty=\(bounds.isEmpty) webEmpty=\(web.isEmpty) visible=\(inView)"
                if printed.insert(marker).inserted { print(marker) }
                visible = inView && !target.descendants(matching: .any).matching(other).firstMatch.exists
            }
            queryMS += Int(Date().timeIntervalSince(began) * 1000)
            if visible && safari.state == .runningForeground {
                if let first {
                    let total = Int(Date().timeIntervalSince(started) * 1000)
                    print("TICKET_QUERY passes=\(passes) queries_ms=\(queryMS) total_ms=\(total)")
                    return first
                }
                first = Int64(Date().timeIntervalSince1970 * 1000)
            } else { first = nil }
            RunLoop.current.run(until: Date().addingTimeInterval(1))
        } while Date() < expiry
        XCTFail("\(name) did not show the Munich title, Pineapple Park and a ticket action together")
        return nil
    }

    /// Require two complete, consecutive, visible snapshots of a single tab.
    @MainActor
    private func stablePage(_ safari: XCUIApplication, name: String, required: [String],
                            forbidden: [String], ticket: Bool) -> Int64? {
        guard safari.wait(for: .runningForeground, timeout: 40) else {
            XCTFail("Safari did not present " + name)
            return nil
        }
        if ticket { return stableTicket(safari, name: name, forbidden: forbidden) }
        let web = safari.webViews.firstMatch
        let limit = Date().addingTimeInterval(75)
        var missing = required, shown: [String] = []
        var consecutiveSince: Int64?
        var checkedTip = false
        repeat {
            if let snapshot = try? web.snapshot(), !snapshot.frame.intersection(safari.frame).isEmpty {
                var labels: [String] = []
                @MainActor func collect(_ node: any XCUIElementSnapshot) {
                    labels.append(node.label)
                    if let value = node.value as? String { labels.append(value) }
                    for child in node.children { collect(child) }
                }
                collect(snapshot)
                let content = labels.joined(separator: " ").split(whereSeparator: { $0.isWhitespace })
                    .joined(separator: " ")
                missing = required.filter { !content.localizedCaseInsensitiveContains($0) }
                shown = forbidden.filter { content.contains($0) }
                if missing.isEmpty && shown.isEmpty {
                    if let first = consecutiveSince { return first }
                    consecutiveSince = Int64(Date().timeIntervalSince1970 * 1000)
                } else { consecutiveSince = nil }
            } else {
                consecutiveSince = nil
                if !checkedTip { checkedTip = dismissToolbarTip(safari) }
            }
            RunLoop.current.run(until: Date().addingTimeInterval(0.45))
        } while Date() < limit
        XCTFail("\(name) unstable. Missing \(missing). Unexpected \(shown)")
        return nil
    }

    /// Real iOS Safari, using public URLs only. No notification permission or
    /// credentials. Stop after confirming the public ticket page.
    @MainActor
    func testPublicMobileLanding() throws {
        let (host, presence) = try approvedPilot()
        let safari = XCUIApplication(bundleIdentifier: "com.apple.mobilesafari")
        let munich = "e76a8fbb-9e35-4148-b87f-905d3478c54b"
        let singapore = "5e46daba-5424-4301-b6d0-834269f2efa7"

        let action = "前往官方预约"
        func confirm(_ name: String, required: [String], forbidden: [String], ticket: Bool = false) {
            guard stablePage(safari, name: "Mobile-" + name, required: required,
                             forbidden: forbidden, ticket: ticket) != nil else { return }
            let frame = XCTAttachment(data: XCUIScreen.main.screenshot().pngRepresentation,
                                      uniformTypeIdentifier: "public.png")
            frame.name = "Mobile-" + name + ".png"
            frame.lifetime = .keepAlways
            add(frame)
        }
        func visit(_ path: String, _ name: String, primary: String, expecting: [String], booking: Bool) throws {
            let url = try XCTUnwrap(URL(string: "https://" + host + path))
            safari.open(url)
            confirm(name, required: [primary] + expecting + (booking ? [action] : []),
                    forbidden: ["允许通知并配对"] + (booking ? [] : [action]))
        }
        // Complete the web-only safety checks first. The first navigation on
        // a clean simulator can still be presenting Safari's toolbar tutorial.
        // Never launch the viewer or give it the URL as test input.
        if presence != "munich" {
            try visit("/?event=" + singapore, "Singapore", primary: "B1 Atrium",
                      expecting: ["Bburago F1 Model Cars", "预约待确认", "截至", "2027",
                                  "暂无已核实的预约入口"], booking: false)
        }
        // The pilot is pinned to revision 1. This address must return to the
        // card and ask for a fresh decision, never continue on to ticketing.
        try visit("/api/book/" + munich + "?revision=0", "Stale", primary: "原预约入口已变更",
                  expecting: ["Pineapple Park", "请重新确认当前状态"], booking: true)
        try visit("/?event=missing", "Missing", primary: "暂时找不到这条活动",
                  expecting: ["查看全部活动"], booking: false)
        if presence == "trio" {
            let app = XCUIApplication()
            // A fresh simulator has the pinned reader installed, but no
            // running Paddock scene, XCTest launch environment or return link.
            XCTAssertEqual(app.state, .notRunning)
            try visit("/?event=90ae0b87-455d-4d0b-9bfa-391b5707c75a", "Milan", primary: "Allianz MiCo",
                      expecting: ["F1 FanFest", "2027.02.18", "2027.02.20", "预约待确认",
                                  "免费入场", "暂无已核实的预约入口", "在「围场实测」中查看纪念卡"], booking: false)
            if dismissToolbarTip(safari) {
                print("SAFARI_TOOLBAR_TIP closed before handoff")
            }
            // Use the deployed anchor, never inject a scheme URL into the app.
            let nativeLink = safari.webViews.firstMatch.descendants(matching: .link)
                .matching(NSPredicate(format: "label CONTAINS %@", "在「围场实测」中查看纪念卡")).firstMatch
            XCTAssertTrue(nativeLink.waitForExistence(timeout: 12))
            XCTAssertTrue(nativeLink.isHittable)
            XCTAssertEqual(safari.state, .runningForeground)
            XCTAssertEqual(safari.alerts.count, 0)
            let bounds = safari.frame
            let area = nativeLink.frame.intersection(bounds)
            guard !area.isEmpty, area.width > 60, area.height >= 12 else {
                XCTFail("The public link is outside the visible Safari window")
                return
            }
            XCTAssertEqual(app.state, .notRunning)
            let origin = safari.coordinate(withNormalizedOffset: .zero)
            let center = origin.withOffset(CGVector(dx: area.midX - bounds.minX,
                                                    dy: area.midY - bounds.minY))
            print("MOBILE_LINK_CENTER x=\(Int(area.midX)) y=\(Int(area.midY))")
            let tapped = Date()
            center.tap()
            if !app.wait(for: .runningForeground, timeout: 1) {
                let dialog = XCTAttachment(data: XCUIScreen.main.screenshot().pngRepresentation,
                                           uniformTypeIdentifier: "public.png")
                dialog.name = "Mobile-First-Response.png"
                dialog.lifetime = .deleteOnSuccess
                add(dialog)
                // On the verified public pilot Safari can nest its compact
                // Open-in prompt inside the WebView accessibility subtree.
                // Require the exact app name and both system actions together.
                let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")
                let actions = ["Open", "打开", "打開", "Open in App", "在 App 中打开"]
                let open = NSPredicate(format: "label IN %@", actions)
                let cancel = NSPredicate(format: "label IN %@", ["Cancel", "取消"])
                let question = NSPredicate(format:
                    "label CONTAINS %@ AND (label CONTAINS[c] %@ OR label CONTAINS %@ OR label CONTAINS %@)",
                    "围场实测", "open", "打开", "打開")
                let limit = Date().addingTimeInterval(55)
                var confirmed = false
                var closedTip = false
                var printed = Set<String>()
                repeat {
                    if app.state == .runningForeground { break }
                    if !closedTip && dismissToolbarTip(safari) {
                        closedTip = true
                        print("SAFARI_TOOLBAR_TIP closed")
                        continue
                    }
                    for hostApp in [safari, springboard] {
                        let allow = hostApp.buttons.matching(open)
                        let decline = hostApp.buttons.matching(cancel)
                        let options = allow.count
                        let cancels = decline.count
                        let named = hostApp.descendants(matching: .any).matching(question)
                        let target = named.firstMatch.exists
                        let marker = "HANDOFF_UI safari=\(hostApp === safari) target=\(target) options=\(options) cancel=\(cancels)"
                        if printed.insert(marker).inserted { print(marker) }
                        guard target, options == 1, cancels == 1 else { continue }
                        // Do not use a generic interruption handler or tap
                        // coordinates guessed from a previously captured screen.
                        let yes = allow.firstMatch.frame, no = decline.firstMatch.frame
                        guard safari.state == .runningForeground, app.state == .notRunning,
                              bounds.contains(CGPoint(x: yes.midX, y: yes.midY)),
                              abs(yes.midY - no.midY) < 28, yes.midX > no.midX,
                              allow.firstMatch.isEnabled, allow.firstMatch.isHittable,
                              decline.firstMatch.isHittable, named.firstMatch.exists else { continue }
                        print("HANDOFF_PROMPT matched verified viewer and paired controls")
                        allow.firstMatch.tap()
                        confirmed = true
                        break
                    }
                    if !confirmed { RunLoop.current.run(until: Date().addingTimeInterval(0.4)) }
                } while !confirmed && Date() < limit
            }
            guard app.wait(for: .runningForeground, timeout: 45) else {
                let frame = XCTAttachment(data: XCUIScreen.main.screenshot().pngRepresentation,
                                          uniformTypeIdentifier: "public.png")
                frame.name = "Mobile-Handoff-Blocked.png"
                frame.lifetime = .keepAlways
                add(frame)
                for screen in [safari, XCUIApplication(bundleIdentifier: "com.apple.springboard")] {
                    let candidates = screen.buttons.matching(NSPredicate(
                        format: "label CONTAINS[c] 'open' OR label CONTAINS '打开' OR label CONTAINS '打開'"))
                    print("HANDOFF_DIAG safari=\(screen === safari) open=\(candidates.count) alerts=\(screen.alerts.count) sheets=\(screen.sheets.count)")
                }
                XCTFail("The isolated Paddock app did not enter the foreground after the Safari action")
                return
            }
            let preview = app.buttons["event-slab-preview"].firstMatch
            XCTAssertTrue(preview.waitForExistence(timeout: 90))
            let reached = Date()
            XCTAssertFalse(app.buttons["collect-now"].exists)
            preview.tap()
            let face = app.descendants(matching: .any).matching(identifier: "keepsake-face").firstMatch
            XCTAssertTrue(face.waitForExistence(timeout: 25))
            XCTAssertTrue(face.label.contains("F1 FanFest") && face.label.contains("Allianz MiCo"))
            XCTAssertFalse(app.buttons["share-keepsake"].exists)
            let proof = XCTAttachment(data: XCUIScreen.main.screenshot().pngRepresentation,
                                      uniformTypeIdentifier: "public.png")
            proof.name = "Mobile-Native-Preview.png"
            proof.lifetime = .keepAlways
            add(proof)
            print("MOBILE_TO_APP tap_to_detail_xctest_ms=\(Int(reached.timeIntervalSince(tapped) * 1000)) cold_start=true")
        }
        try visit("/?event=" + munich, "Munich", primary: "Pineapple Park",
                  expecting: ["The Formula 1 Exhibition", "2026.07.31", "2027.04.04", "开放预约",
                              "添加到主屏幕"], booking: true)
        let book = safari.webViews.firstMatch.descendants(matching: .any)
            .matching(NSPredicate(format: "label CONTAINS %@", action)).firstMatch
        guard book.exists, book.isHittable else {
            XCTFail("The current Munich booking action is not accessible")
            return
        }
        let tapped = Date()
        book.tap()
        confirm("Ticket", required: ["Formula 1", "Munich", "Pineapple Park"],
                forbidden: [action, "允许通知并配对"], ticket: true)
        print("MOBILE_TICKET tap_to_xctest_ms=\(Int(-tapped.timeIntervalSinceNow * 1000))")
    }

    /// Replay just the public destination of each automatically published
    /// notice. Never fabricate a receipt, acknowledge a click or pair a device.
    @MainActor
    func testPublicNoticeDestinations() throws {
        let (host, _) = try approvedPilot()
        let safari = XCUIApplication(bundleIdentifier: "com.apple.mobilesafari")
        let action = "前往官方预约"
        func capture(_ name: String) {
            let image = XCTAttachment(data: XCUIScreen.main.screenshot().pngRepresentation,
                                      uniformTypeIdentifier: "public.png")
            image.name = "Mobile-" + name + ".png"
            image.lifetime = .keepAlways
            add(image)
        }
        func visit(_ id: String, _ name: String, _ fields: [String], bookable: Bool) throws {
            let url = try XCTUnwrap(URL(string: "https://" + host + "/?event=" + id))
            let started = Int64(Date().timeIntervalSince1970 * 1000)
            safari.open(url)
            let result = stablePage(safari, name: name, required: fields + (bookable ? [action] : []),
                                    forbidden: ["允许通知并配对", "暂时找不到这条活动"] +
                                        (bookable ? [] : [action, "开放预约"]), ticket: false)
            let seen = try XCTUnwrap(result)
            let actions = safari.webViews.firstMatch.descendants(matching: .link)
                .matching(NSPredicate(format: "label CONTAINS %@", action))
            XCTAssertEqual(actions.count, bookable ? 1 : 0)
            if bookable { XCTAssertTrue(actions.firstMatch.isHittable) }
            print("PUBLIC_NOTICE_PAGE \(name) open_to_xctest_ms=\(seen - started)")
            capture(name)
        }
        try visit("d042143d-4946-86c2-a6b4-4438c88ee7da", "Watch", [
            "F1 The Show Official Watch Party", "Allianz MiCo", "Milan", "2027 年 2 月 18 日",
            "门票尚未开售", "F1 Unlocked", "预登记不保证入场"], bookable: false)
        try visit("6c646648-1312-8028-a66e-449172cdd43d", "Casa", [
            "Casa F1", "Milan", "Automobile Club Milano", "2027.02.17", "2027.02.20",
            "预约待确认", "暂无已核实的预约入口"], bookable: false)
        try visit("4fe16460-38eb-85ed-a6e4-0293e082fd3e", "London", [
            "W50 Live: Williams, 50 Years of F1 Racing", "London", "26 Leake Street, Waterloo",
            "2027.02.11", "2027.02.28", "开放预约"], bookable: true)
        let book = safari.webViews.firstMatch.descendants(matching: .link)
            .matching(NSPredicate(format: "label CONTAINS %@", action)).firstMatch
        guard book.isHittable else {
            XCTFail("No immediately usable W50 booking")
            return
        }
        let tap = Int64(Date().timeIntervalSince1970 * 1000)
        book.tap()
        let first = try XCTUnwrap(stablePage(safari, name: "Universe", required: [
            "Williams", "W50 Live", "Leake St", "London", "Get Tickets"],
            forbidden: [action, "允许通知并配对"], ticket: false))
        let confirmed = Int64(Date().timeIntervalSince1970 * 1000)
        print("PUBLIC_NOTICE_UNIVERSE tap_to_xctest_ms=\(first-tap) confirm_again_ms=\(confirmed-first)")
        capture("Universe")
    }

    /// An opt-in, read-only check of the signed public projection. No fixture,
    /// simulated clock, push authorization, live-stream override or order flow.
    @MainActor
    func testUnattendedPilotDiscovery() throws {
        let (host, _) = try approvedPilot()
        let app = XCUIApplication()
        app.launchArguments = ["-AppleLanguages", "(zh-Hans)"]
        app.launchEnvironment["PADDOCK_API_BASE_URL"] = "https://" + host
        app.launch()
        let first = app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH %@", "feature-")).firstMatch
        let action = app.descendants(matching: .any).matching(identifier: "booking-link").firstMatch
        let status = app.descendants(matching: .any).matching(identifier: "event-lifecycle").firstMatch
        let close = app.buttons["close-detail"].firstMatch
        func proof(_ label: String) {
            let shot = XCTAttachment(data: XCUIScreen.main.screenshot().pngRepresentation,
                                     uniformTypeIdentifier: "public.png")
            shot.name = "Radar-Public-" + label + ".png"
            shot.lifetime = .keepAlways
            add(shot)
        }
        func card(_ id: String, fields: [String], ticket: Bool, announced: Bool = false) -> XCUIElement {
            // Use the full directory, independent of the current featured pair.
            let rows = app.buttons.matching(identifier: "grid-" + id)
            let row = rows.firstMatch
            reveal(row, in: app)
            XCTAssertEqual(rows.count, 1)
            let description = row.label
            let booking = ticket ? "可预约" : (announced ? "预约尚未开放" : "预约状态待公布")
            for field in fields + ["已公布", booking] {
                XCTAssertTrue(description.contains(field), "Missing public field \(field)")
            }
            XCTAssertEqual(description.contains("提供预约入口"), ticket)
            return row
        }
        XCTAssertTrue(first.waitForExistence(timeout: 65))
        XCTAssertFalse(app.buttons["重新连接"].exists)
        XCTAssertFalse(app.buttons["feature-silver-arrows"].exists)
        proof("Discover")
        // The official Watch Party and FanFest overlap at the same venue.
        // Only the latter spans three days and has confirmed free admission.
        let party = card("d042143d-4946-86c2-a6b4-4438c88ee7da", fields: [
            "F1 The Show Official Watch Party", "Allianz MiCo", "2027-02-18"], ticket: false, announced: true)
        XCTAssertFalse(party.label.contains("2027-02-20"))
        XCTAssertFalse(party.label.contains("免费入场"))
        party.tap()
        XCTAssertTrue(status.waitForExistence(timeout: 20))
        XCTAssertEqual(status.value as? String, "已公布")
        reveal(app.staticTexts["暂无可用预约入口"].firstMatch, in: app)
        XCTAssertFalse(action.exists)
        XCTAssertFalse(app.buttons["collect-now"].exists)
        proof("Pending")
        close.tap()
        XCTAssertTrue(status.waitForNonExistence(timeout: 15))
        for _ in 0..<3 where !first.isHittable { app.swipeDown() }
        let festival = card("90ae0b87-455d-4d0b-9bfa-391b5707c75a", fields: [
            "F1 FanFest", "Allianz MiCo", "2027-02-18", "2027-02-20", "免费入场"], ticket: false)
        XCTAssertFalse(festival.label.contains("F1 Unlocked"))
        for _ in 0..<3 where !first.isHittable { app.swipeDown() }
        let pending = card("6c646648-1312-8028-a66e-449172cdd43d", fields: [
            "Casa F1", "Automobile Club Milano", "2027-02-17", "2027-02-20"], ticket: false)
        pending.tap()
        XCTAssertTrue(status.waitForExistence(timeout: 20))
        XCTAssertEqual(status.value as? String, "已公布")
        reveal(app.staticTexts["暂无可用预约入口"].firstMatch, in: app)
        XCTAssertFalse(action.exists)
        XCTAssertFalse(app.buttons["collect-now"].exists)
        close.tap()
        XCTAssertTrue(status.waitForNonExistence(timeout: 15))
        for _ in 0..<3 where !first.isHittable { app.swipeDown() }
        let london = card("4fe16460-38eb-85ed-a6e4-0293e082fd3e", fields: [
            "W50 Live", "26 Leake Street", "London", "2027-02-11", "2027-02-28"], ticket: true)
        london.tap()
        XCTAssertTrue(status.waitForExistence(timeout: 20))
        XCTAssertEqual(status.value as? String, "已公布")
        XCTAssertFalse(app.buttons["collect-now"].exists)
        XCTAssertTrue(action.isHittable, "W50 ticket must be visible without scrolling")
        let dates = app.staticTexts.matching(NSPredicate(format: "label CONTAINS %@", "举办时间，2027-02-11 — 2027-02-28")).firstMatch
        XCTAssertTrue(dates.isHittable, "Show the venue-local dates before leaving for Universe")
        XCTAssertTrue(app.buttons["写入日历"].isHittable)
        proof("London")
        XCTAssertEqual(action.value as? String, "https://www.universe.com/events/w50-live-tickets-SRLPTM")
        proof("Ticket")
        action.tap()
        let safari = XCUIApplication(bundleIdentifier: "com.apple.mobilesafari")
        XCTAssertTrue(safari.wait(for: .runningForeground, timeout: 35))
        // SpringBoard may foreground Safari while the app is suspended
        // before the openURL completion. Check the actual ticket, then
        // resume the same detail so the OS can finish the handoff.
        guard let firstSeen = stablePage(safari, name: "W50 Live official ticket",
            required: ["Williams", "W50 Live", "Leake St", "London", "Get Tickets"],
            forbidden: ["前往官方预约", "允许通知并配对"], ticket: false) else { return }
        XCTAssertEqual(safari.state, .runningForeground)
        proof("Safari")
        let confirmed = Int64(Date().timeIntervalSince1970 * 1000)
        print("RADAR_TICKET_PAGE first=\(firstSeen) confirmed=\(confirmed)")
        app.activate()
        XCTAssertTrue(app.wait(for: .runningForeground, timeout: 20))
        XCTAssertTrue(status.waitForExistence(timeout: 20))
        reveal(action, in: app)
        XCTAssertEqual(action.value as? String, "https://www.universe.com/events/w50-live-tickets-SRLPTM")
        XCTAssertFalse(app.buttons["重新连接"].exists)
        print("RADAR_PUBLIC_SAFARI true")
    }

    @MainActor
    func testPublicCloudDiscovery() throws {
        let (host, presence) = try approvedPilot()
        let app = XCUIApplication()
        // This suite runs on a fresh throwaway simulator. Use its real
        // SwiftData store so persistence survives an actual process exit.
        app.launchArguments = ["-AppleLanguages", "(zh-Hans)"]
        app.launchEnvironment["PADDOCK_API_BASE_URL"] = "https://" + host
        app.launch()
        let features = app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH %@", "feature-"))
        let link = app.descendants(matching: .any).matching(identifier: "booking-link").firstMatch
        let lifecycle = app.descendants(matching: .any).matching(identifier: "event-lifecycle").firstMatch
        let close = app.buttons["close-detail"].firstMatch
        XCTAssertTrue(features.firstMatch.waitForExistence(timeout: 70))

        func capture(_ name: String) {
            let image = XCTAttachment(data: XCUIScreen.main.screenshot().pngRepresentation,
                                      uniformTypeIdentifier: "public.png")
            image.name = "Cloud-" + name + ".png"
            image.lifetime = .keepAlways
            add(image)
        }

        func open(_ id: String, _ name: String, fields: [String], date: String, bookable: Bool) {
            XCTAssertTrue(features.firstMatch.waitForExistence(timeout: 12))
            var card = features.matching(identifier: "feature-" + id).firstMatch
            // The selected page is not necessarily the first API item. Account
            // for the narrow sliver of the next card exposed by the carousel.
            func centered(_ item: XCUIElement) -> Bool {
                item.exists && item.isHittable && abs(item.frame.midX - app.frame.midX) < app.frame.width * 0.2
            }
            // Only the two highlights use the carousel. A third real item
            // must be independently discoverable from the full directory.
            for _ in 0..<4 where !features.allElementsBoundByIndex.contains(where: centered) {
                app.swipeDown()
            }
            for left in [true, false] where !centered(card) {
                guard let visible = features.allElementsBoundByIndex.first(where: centered) else { break }
                if left { visible.swipeLeft() } else { visible.swipeRight() }
            }
            if !centered(card) {
                card = app.buttons["grid-" + id].firstMatch
                frameDirectoryCard(card, in: app)
            }
            XCTAssertTrue(card.isHittable, "Expected the reviewed Discover card")
            XCTAssertFalse(app.buttons["重新连接"].exists)
            XCTAssertFalse(app.buttons["feature-silver-arrows"].exists)
            let label = card.label
            for fact in fields + ["已公布", date, bookable ? "可预约" : "预约状态待公布"] {
                XCTAssertTrue(label.contains(fact), "Missing public fact on \(name): \(fact)")
            }
            XCTAssertEqual(label.contains("提供预约入口"), bookable)
            capture(name + "-Discover")
            card.tap()
            XCTAssertTrue(lifecycle.waitForExistence(timeout: 15))
            XCTAssertEqual(lifecycle.value as? String, "已公布")
            if bookable {
                XCTAssertTrue(link.isHittable, "Expose the verified booking in the first screen")
                XCTAssertEqual(app.descendants(matching: .any).matching(identifier: "booking-link").count, 1)
                XCTAssertTrue(app.buttons["写入日历"].isHittable)
            } else {
                XCTAssertFalse(link.exists, "A poster or announcement is not a booking")
            }
            if presence == "trio" {
                let official = app.descendants(matching: .any).matching(identifier: "event-official-artwork").firstMatch
                let proof = app.descendants(matching: .any).matching(identifier: "event-preview-artwork").firstMatch
                let expectsOfficial = name != "Singapore"
                let visible = expectsOfficial ? official : proof
                XCTAssertTrue(visible.waitForExistence(timeout: 12), "Missing expected artwork on \(name)")
                XCTAssertFalse((expectsOfficial ? proof : official).exists)
                XCTAssertTrue(app.buttons["event-slab-preview"].exists)
                capture(name + "-Cover")
            }
            let timing = app.staticTexts.matching(NSPredicate(format: "label CONTAINS %@", "举办时间，" + date)).firstMatch
            XCTAssertTrue(timing.isHittable, "Dates or the explicit unknown date belong on the first screen")
            XCTAssertTrue(app.buttons["写入日历"].exists)
            capture(name + "-Dates")
        }

        if presence == "trio" {
            let festival = "90ae0b87-455d-4d0b-9bfa-391b5707c75a"
            open(festival, "Milan", fields: ["F1 FanFest", "Milan", "Allianz MiCo", "Italy", "免费入场"],
                 date: "2027-02-18 — 2027-02-20", bookable: false)
            XCTAssertTrue(app.buttons["写入日历"].isEnabled)
            reveal(app.staticTexts["暂无可用预约入口"].firstMatch, in: app)
            XCTAssertFalse(link.exists)
            XCTAssertFalse(app.buttons["collect-now"].exists)
            XCTAssertFalse(app.buttons["toggle-attendance"].exists)
            capture("Milan-No-Booking")
            close.tap()
            let route = try XCTUnwrap(URL(string: "paddock-radar-v1://event/" + festival))
            app.open(route)
            XCTAssertTrue(lifecycle.waitForExistence(timeout: 30))
            let preview = app.buttons["event-slab-preview"].firstMatch
            XCTAssertTrue(preview.waitForExistence(timeout: 12))
            preview.tap()
            let face = app.descendants(matching: .any).matching(identifier: "keepsake-face").firstMatch
            XCTAssertTrue(face.waitForExistence(timeout: 12))
            XCTAssertFalse(app.buttons["share-keepsake"].exists)
            capture("Milan-Preview")
            app.buttons["close-detail"].firstMatch.tap()
            XCTAssertTrue(lifecycle.waitForExistence(timeout: 12))
            close.tap()
        }
        if presence != "munich" {
            open("5e46daba-5424-4301-b6d0-834269f2efa7", "Singapore",
                 fields: ["Bburago F1 Model Cars Pop-Up", "Jewel Changi Airport", "B1 Atrium", "Singapore"],
                 date: "截至 2027-01-03，开始日期待公布", bookable: false)
            XCTAssertFalse(app.buttons["写入日历"].isEnabled)
            reveal(app.staticTexts["暂无可用预约入口"].firstMatch, in: app)
            XCTAssertFalse(link.exists)
            XCTAssertFalse(app.buttons["toggle-attendance"].exists)
            XCTAssertFalse(app.buttons["collect-now"].exists)
            capture("Singapore-No-Booking")
            close.tap()
        }
        open("e76a8fbb-9e35-4148-b87f-905d3478c54b", "Munich",
             fields: ["The Formula 1 Exhibition - Munich", "Pineapple Park", "Germany"],
             date: "2026-07-31 — 2027-04-04", bookable: true)
        XCTAssertTrue(app.buttons["写入日历"].isEnabled)
        reveal(link, in: app)
        guard link.isEnabled, link.isHittable,
              link.value as? String == "https://feverup.com/m/595215/en" else {
            XCTFail("Unexpected or unavailable official booking destination")
            return
        }
        capture("Munich-Booking")
        close.tap()
        XCTAssertTrue(features.firstMatch.waitForExistence(timeout: 12))
        let id = "e76a8fbb-9e35-4148-b87f-905d3478c54b"
        let address = try XCTUnwrap(URL(string: "paddock-radar-v1://event/" + id))
        app.open(address)
        XCTAssertTrue(app.wait(for: .runningForeground, timeout: 12))
        XCTAssertTrue(lifecycle.waitForExistence(timeout: 30))
        let preview = app.buttons["event-slab-preview"].firstMatch
        XCTAssertTrue(preview.waitForExistence(timeout: 12))
        preview.tap()
        let face = app.descendants(matching: .any).matching(identifier: "keepsake-face").firstMatch
        XCTAssertTrue(face.waitForExistence(timeout: 8))
        XCTAssertFalse(app.buttons["share-keepsake"].exists)
        capture("Munich-Preview")
        app.buttons["close-detail"].firstMatch.tap()
        let collect = app.buttons["collect-now"].firstMatch
        reveal(collect, in: app)
        XCTAssertFalse(app.buttons["toggle-attendance"].exists)
        capture("Munich-Visit")
        let start = Date()
        collect.tap()
        XCTAssertTrue(app.buttons["share-keepsake"].waitForExistence(timeout: 30))
        XCTAssertTrue(face.exists)
        print("CHECK_IN_UI_MS \(Int(Date().timeIntervalSince(start) * 1000))")
        let local = DateFormatter()
        local.locale = Locale(identifier: "en_US_POSIX")
        local.timeZone = try XCTUnwrap(TimeZone(identifier: "Europe/Berlin"))
        local.dateFormat = "yyyy-MM-dd"
        let possibleDays = [start, Date()].map { local.string(from: $0) }
        XCTAssertTrue(possibleDays.contains(where: { face.label.contains($0) }),
                      "The issued card must carry the visit day in Munich")
        capture("Munich-Issued")
        app.buttons["keepsake-flip"].firstMatch.tap()
        let flipped = NSPredicate(format: "value == %@", "背面")
        XCTAssertEqual(XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: flipped, object: face)], timeout: 7), .completed)
        capture("Munich-Reverse")
        app.buttons["keepsake-event-details"].firstMatch.tap()
        XCTAssertTrue(close.waitForExistence(timeout: 10))
        XCTAssertFalse(collect.exists)
        close.tap()
        app.buttons["tab-wall"].tap()
        let cards = app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH %@", "keepsake-"))
        XCTAssertTrue(cards.firstMatch.waitForExistence(timeout: 12))
        XCTAssertEqual(cards.count, 1)
        XCTAssertTrue(cards.firstMatch.label.contains("Munich"))
        XCTAssertTrue(app.buttons["monthly-recap"].exists)
        XCTAssertTrue(app.buttons["season-yearbook"].exists)
        capture("Munich-Wall")
        let originalLabel = cards.firstMatch.label
        app.terminate()
        XCTAssertTrue(app.wait(for: .notRunning, timeout: 20))
        let relaunch = Date()
        app.launch()
        let wall = app.buttons["tab-wall"].firstMatch
        XCTAssertTrue(wall.waitForExistence(timeout: 60))
        wall.tap()
        XCTAssertTrue(cards.firstMatch.waitForExistence(timeout: 25))
        XCTAssertEqual(cards.count, 1)
        XCTAssertEqual(cards.firstMatch.label, originalLabel)
        print("COLD_ARCHIVE count=1 restored_ms=\(Int(-relaunch.timeIntervalSinceNow * 1000))")
        capture("Munich-Restored")
        app.buttons["monthly-recap"].tap()
        let totals = app.staticTexts["archive-totals"]
        XCTAssertTrue(totals.waitForExistence(timeout: 8))
        XCTAssertTrue(totals.label.contains("1"))
        let archived = app.buttons["archive-card-" + id].firstMatch
        XCTAssertTrue(archived.waitForExistence(timeout: 8))
        capture("Munich-Monthly")
        app.buttons["完成"].firstMatch.tap()
        app.buttons["season-yearbook"].tap()
        app.buttons["卡墙"].firstMatch.tap()
        XCTAssertTrue(archived.waitForExistence(timeout: 8))
        capture("Munich-Yearbook")
        archived.tap()
        XCTAssertTrue(app.buttons["share-keepsake"].waitForExistence(timeout: 8))
        XCTAssertTrue(possibleDays.contains(where: { face.label.contains($0) }))
        app.buttons["close-detail"].firstMatch.tap()
        app.buttons["完成"].firstMatch.tap()
    }

    /// A slow external provider must not prevent verifying local custody of
    /// the card. This separate case still requires a real tap and live UI.
    @MainActor
    func testPublicTicketDestination() throws {
        let (host, _) = try approvedPilot()
        let app = XCUIApplication()
        app.launchArguments = ["-ephemeral-radar", "-AppleLanguages", "(zh-Hans)"]
        app.launchEnvironment["PADDOCK_API_BASE_URL"] = "https://" + host
        app.launch()
        XCTAssertTrue(app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH %@", "feature-"))
            .firstMatch.waitForExistence(timeout: 90))
        let munich = "e76a8fbb-9e35-4148-b87f-905d3478c54b"
        app.open(try XCTUnwrap(URL(string: "paddock-radar-v1://event/" + munich)))
        let close = app.buttons["close-detail"].firstMatch
        XCTAssertTrue(close.waitForExistence(timeout: 45))
        let link = app.descendants(matching: .any).matching(identifier: "booking-link").firstMatch
        guard link.isEnabled, link.isHittable,
              link.value as? String == "https://feverup.com/m/595215/en" else {
            XCTFail("Missing current official Munich ticket action")
            return
        }
        func capture(_ name: String) {
            let image = XCTAttachment(data: XCUIScreen.main.screenshot().pngRepresentation,
                                      uniformTypeIdentifier: "public.png")
            image.name = "Cloud-" + name + ".png"
            image.lifetime = .keepAlways
            add(image)
        }
        link.tap()
        let returned = Int64(Date().timeIntervalSince1970 * 1000)
        let safari = XCUIApplication(bundleIdentifier: "com.apple.mobilesafari")
        XCTAssertTrue(safari.wait(for: .runningForeground, timeout: 45))
        let foreground = Int64(Date().timeIntervalSince1970 * 1000)
        guard let first = stablePage(safari, name: "Munich ticket page",
            required: ["Formula 1", "Munich", "Pineapple Park"],
            forbidden: ["前往官方预约", "允许通知并配对"], ticket: true) else { return }
        let pageConfirmed = Int64(Date().timeIntervalSince1970 * 1000)
        XCTAssertEqual(safari.state, .runningForeground)
        // Upper bounds on the first complete and the confirmed ticket page.
        capture("Munich-Safari-\(pageConfirmed)-\(returned)-\(foreground)-\(first)")
        print("PUBLIC_TICKET_PAGE stable_snapshots=2 validation_ms=\(pageConfirmed - first)")
        safari.terminate()
        app.activate()
        XCTAssertTrue(app.wait(for: .runningForeground, timeout: 12))
        XCTAssertTrue(close.waitForExistence(timeout: 12))
        XCTAssertTrue(link.waitForExistence(timeout: 12))
        XCTAssertEqual(link.value as? String, "https://feverup.com/m/595215/en")
        XCTAssertFalse(app.buttons["重新连接"].exists)
        capture("Munich-Returned")
        close.tap()
    }
    #endif

    @MainActor
    func testCloudArrival() throws {
        try verifyArrival("Cloud", timeout: 700)
    }

    @MainActor
    func testAttachmentArrival() throws {
        try verifyArrival("Attachment", timeout: 120)
    }

    @MainActor
    private func verifyArrival(_ source: String, timeout: TimeInterval) throws {
        let app = launch("https://127.0.0.1:19443")
        let features = app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH %@", "feature-"))
        let card = features.firstMatch
        let empty = app.descendants(matching: .any).matching(identifier: "discover-empty").firstMatch
        let initiallyEmpty = empty.waitForExistence(timeout: 35)
        print("MUSE_INITIAL_EMPTY \(initiallyEmpty)")
        guard initiallyEmpty else {
            XCTFail("\(source) verification needs an empty Discover screen before delivery")
            return
        }
        let baseline = XCTAttachment(screenshot: app.screenshot())
        baseline.name = "\(source)-Initial-Empty"
        baseline.lifetime = .keepAlways
        add(baseline)
        guard card.waitForExistence(timeout: timeout) else {
            XCTFail("No event arrived from \(source)")
            return
        }
        let ms = Int64(Date().timeIntervalSince1970 * 1000)
        let receipt = "MUSE_CARD_MS \(ms) \(card.identifier) initially_empty=\(initiallyEmpty)"
        print(receipt)
        let timing = XCTAttachment(string: receipt)
        timing.name = "\(source)-Card-Time"
        timing.lifetime = .keepAlways
        add(timing)
        XCTAssertEqual(features.count, 1)
        for field in ["The Formula 1 Exhibition - Munich", "Pineapple Park", "2026-07-31",
                      "2027-04-04", "已公布", "可预约", "提供预约入口"] {
            XCTAssertTrue(card.label.contains(field), card.label)
        }
        func capture(_ name: String) {
            let attachment = XCTAttachment(screenshot: app.screenshot())
            attachment.name = name
            attachment.lifetime = .keepAlways
            add(attachment)
        }
        capture("\(source)-Discover")
        card.tap()
        let link = app.descendants(matching: .any).matching(identifier: "booking-link").firstMatch
        reveal(link, in: app)
        capture("\(source)-Booking")
        guard link.value as? String == "https://feverup.com/m/595215/en" else {
            XCTFail("Incorrect ticket destination")
            return
        }
        link.tap()
        let safari = XCUIApplication(bundleIdentifier: "com.apple.mobilesafari")
        XCTAssertTrue(safari.wait(for: .runningForeground, timeout: 20))
        print("MUSE_TICKET_HANDOFF \(safari.state == .runningForeground)")
    }

    // Public organizer facts projected by the isolated Worker. This is a
    // loopback replay on a clean simulator, never a physical push claim.
    @MainActor
    func testRadarPublicBatch() async throws {
        continueAfterFailure = false
        let base = "https://127.0.0.1:19443"
        let app = launch(base, replay: true)
        let festival = "90ae0b87-455d-4d0b-9bfa-391b5707c75a"
        let casa = "6c646648-1312-8028-a66e-449172cdd43d"
        let williams = "4fe16460-38eb-85ed-a6e4-0293e082fd3e"
        let link = app.descendants(matching: .any).matching(identifier: "booking-link").firstMatch
        let lifecycle = app.descendants(matching: .any).matching(identifier: "event-lifecycle").firstMatch
        let close = app.buttons["close-detail"].firstMatch
        func card(_ id: String) -> XCUIElement { app.buttons["feature-" + id].firstMatch }
        func shot(_ label: String) {
            let a = XCTAttachment(data: XCUIScreen.main.screenshot().pngRepresentation, uniformTypeIdentifier: "public.png")
            a.name = "Radar-" + label + ".png"
            a.lifetime = .keepAlways
            add(a)
        }
        XCTAssertTrue(card(festival).waitForExistence(timeout: 65))
        XCTAssertFalse(card(williams).exists)
        XCTAssertFalse(card(casa).exists)
        shot("Before")
        struct Commit: Decodable { let committed: Int64; let seq: Int }
        func publish() async throws -> Commit {
            var request = URLRequest(url: try XCTUnwrap(URL(string: base + "/test/publish")))
            request.httpMethod = "POST"
            request.timeoutInterval = 30
            let (data, response) = try await URLSession.shared.data(for: request)
            XCTAssertEqual((response as? HTTPURLResponse)?.statusCode, 200)
            return try JSONDecoder().decode(Commit.self, from: data)
        }
        let first = try await publish()
        XCTAssertEqual(first.seq, 3)
        let visible = card(williams)
        guard visible.waitForExistence(timeout: 40) else {
            shot("Missing")
            XCTFail("The source batch did not appear in Discover")
            return
        }
        let measured = Int64(Date().timeIntervalSince1970 * 1000) - first.committed
        print("RADAR_XCTEST_VISIBLE_MS \(measured)")
        let duplicate = try await publish()
        XCTAssertEqual(first.committed, duplicate.committed)
        for field in ["W50 Live", "26 Leake Street", "London", "2027-02-11", "2027-02-28",
                      "已公布", "可预约", "提供预约入口"] {
            XCTAssertTrue(visible.label.contains(field), "Missing \(field) on \(visible.label)")
        }
        XCTAssertEqual(app.buttons.matching(identifier: "feature-" + williams).count, 1)
        XCTAssertTrue(visible.isHittable)
        shot("London")
        visible.tap()
        XCTAssertTrue(lifecycle.waitForExistence(timeout: 20))
        XCTAssertFalse(app.buttons["collect-now"].exists)
        reveal(link, in: app)
        XCTAssertEqual(link.value as? String, "https://www.universe.com/events/w50-live-tickets-SRLPTM")
        shot("Ticket")
        close.tap()
        let target = app.buttons["grid-" + casa].firstMatch
        reveal(target, in: app)
        XCTAssertEqual(app.buttons.matching(identifier: "grid-" + casa).count, 1)
        for field in ["Casa F1", "Automobile Club Milano", "2027-02-17", "2027-02-20", "预约状态待公布"] {
            XCTAssertTrue(target.label.contains(field), "Missing \(field) on \(target.label)")
        }
        XCTAssertFalse(target.label.contains("提供预约入口"))
        shot("Directory")
        target.tap()
        XCTAssertTrue(lifecycle.waitForExistence(timeout: 20))
        reveal(app.staticTexts["暂无可用预约入口"].firstMatch, in: app)
        XCTAssertFalse(link.exists)
        XCTAssertFalse(app.buttons["collect-now"].exists)
        shot("Pending")
        close.tap()
        // The production pilot URL scheme is intentionally rejected on
        // loopback. Return via the same public directory used by the reader.
        XCTAssertTrue(lifecycle.waitForNonExistence(timeout: 15))
        let london = app.buttons["grid-" + williams].firstMatch
        for _ in 0..<3 where !london.isHittable { app.swipeDown() }
        reveal(london, in: app)
        XCTAssertTrue(london.label.contains("26 Leake Street"))
        london.tap()
        XCTAssertTrue(lifecycle.waitForExistence(timeout: 25))
        reveal(link, in: app)
        XCTAssertEqual(link.value as? String, "https://www.universe.com/events/w50-live-tickets-SRLPTM")
        link.tap()
        let accepted = XCUIApplication(bundleIdentifier: "com.apple.mobilesafari")
            .wait(for: .runningForeground, timeout: 30)
        print("RADAR_BOOKING_HANDOFF \(accepted)")
        XCTAssertTrue(accepted)
    }

    @MainActor
    func testReviewedBookingReplay() async throws {
        try await verifyReplay(pushes: false)
    }

    @MainActor
    func testSandboxPushReplay() async throws {
        try await verifyReplay(pushes: true)
    }

    @MainActor
    private func verifyReplay(pushes: Bool) async throws {
        let base = "https://127.0.0.1:19443"
        let app = launch(base, pushes: pushes, replay: true)
        let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")
        if pushes {
            let allow = springboard.alerts.buttons.matching(NSPredicate(
                format: "label IN %@", ["Allow", "允许", "允許"])).firstMatch
            // iOS only presents this prompt after the reader's initial
            // request finishes. Allow time for bounded transport retries.
            if allow.waitForExistence(timeout: 75) { allow.tap() }
        }
        let empty = app.descendants(matching: .any).matching(identifier: "discover-empty").firstMatch
        guard empty.waitForExistence(timeout: 35) else {
            let diagnostic = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
            diagnostic.name = "Replay-initial-read-failed"
            diagnostic.lifetime = .keepAlways
            add(diagnostic)
            XCTFail("Replay must start from an empty account")
            return
        }
        print("REPLAY_INITIAL_EMPTY true")
        let features = app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH %@", "feature-"))
        let link = app.descendants(matching: .any).matching(identifier: "booking-link").firstMatch
        var identity: String?
        func capture(_ name: String) {
            let shot = XCTAttachment(screenshot: app.screenshot())
            shot.name = "Replay-" + name
            shot.lifetime = .keepAlways
            add(shot)
        }
        func inspectPreview(_ name: String) {
            let preview = app.buttons["event-slab-preview"].firstMatch
            XCTAssertTrue(preview.waitForExistence(timeout: 10))
            if !preview.isHittable { reveal(preview, in: app) }
            preview.tap()
            let face = app.descendants(matching: .any).matching(identifier: "keepsake-face").firstMatch
            XCTAssertTrue(face.waitForExistence(timeout: 10))
            XCTAssertFalse(app.buttons["share-keepsake"].exists)
            XCTAssertEqual(face.value as? String, "正面")
            let shot = XCTAttachment(screenshot: face.screenshot())
            shot.name = "Live-preview-" + name
            shot.lifetime = .keepAlways
            add(shot)
            capture("Live-" + name)
            app.buttons["close-detail"].firstMatch.tap()
            XCTAssertTrue(preview.waitForExistence(timeout: 8))
        }
        struct Confirmation: Decodable { let id: String; let step: Int }
        func trigger(_ step: Int) async throws -> String {
            var request = URLRequest(url: URL(string: base + "/test/replay/\(step)")!)
            request.httpMethod = "POST"
            request.timeoutInterval = 350
            let (data, response) = try await URLSession.shared.data(for: request)
            XCTAssertEqual((response as? HTTPURLResponse)?.statusCode, 200)
            let receipt = try JSONDecoder().decode(Confirmation.self, from: data)
            XCTAssertEqual(receipt.step, step)
            return "feature-" + receipt.id
        }
        continueAfterFailure = false
        for revision in 1...3 {
            let key = try await trigger(revision)
            let state = ["已公布", "已延期", "已取消"][revision - 1]
            let predicate = NSPredicate(format: "label CONTAINS %@", state)
            let card = app.buttons.matching(identifier: key).matching(predicate).firstMatch
            guard card.waitForExistence(timeout: 75) else {
                capture("Missing-\(revision)")
                XCTFail("Missing replay revision \(revision): \(app.debugDescription)")
                return
            }
            let ms = Int64(Date().timeIntervalSince1970 * 1000)
            let receipt = "REPLAY_CARD_MS \(ms) \(revision) \(card.identifier)"
            print(receipt)
            let time = XCTAttachment(string: receipt)
            time.name = "Replay-Time-\(revision)"
            time.lifetime = .keepAlways
            add(time)
            if identity == nil { identity = card.identifier }
            XCTAssertEqual(card.identifier, identity)
            XCTAssertEqual(card.identifier, key)
            XCTAssertEqual(features.count, 1)
            for field in ["The Formula 1 Exhibition - Munich", "Pineapple Park", "2026-07-31",
                          "2027-04-04", revision == 1 ? "可预约" : "预约已关闭"] {
                XCTAssertTrue(card.label.contains(field), card.label)
            }
            XCTAssertEqual(card.label.contains("提供预约入口"), revision == 1)
            capture(revision == 1 ? "Discover" : "Simulated-\(revision)")
            XCTAssertTrue(card.isHittable)
            // Tap the visible feature once. No injected route or retry tap.
            let tapStarted = Date()
            card.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).tap()
            print("REPLAY_TAP \(revision) gesture_ms=\(Int(-tapStarted.timeIntervalSinceNow * 1000))")
            // A scroll during the zoom can be consumed by Discover. Confirm
            // the updated detail before looking for its booking controls.
            let detail = app.descendants(matching: .any).matching(identifier: "event-lifecycle").firstMatch
            guard detail.waitForExistence(timeout: 25) else {
                capture("Missing-detail-\(revision)")
                XCTFail("The revised activity did not open on the first tap")
                return
            }
            print("REPLAY_DETAIL \(revision) tap_to_detail_ms=\(Int(-tapStarted.timeIntervalSinceNow * 1000))")
            XCTAssertEqual(detail.value as? String, state)
            if revision == 1 {
                inspectPreview("Munich")
                reveal(link, in: app)
                capture("Booking")
                guard link.value as? String == "https://feverup.com/m/595215/en" else {
                    XCTFail("Wrong ticket URL or missing value: \(link.debugDescription)")
                    return
                }
                guard link.isHittable else {
                    XCTFail("The official booking button must be reachable")
                    return
                }
                link.tap()
                let safari = XCUIApplication(bundleIdentifier: "com.apple.mobilesafari")
                let handedOff = safari.wait(for: .runningForeground, timeout: 45)
                print("REPLAY_TICKET_HANDOFF \(handedOff)")
                guard handedOff else {
                    let diagnostic = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
                    diagnostic.name = "Safari-handoff-failed"
                    diagnostic.lifetime = .keepAlways
                    add(diagnostic)
                    XCTFail("Official ticket link did not open Safari")
                    return
                }
                // Only on this disposable replay simulator. The independent
                // mobile and cloud checks verify the real ticket page itself.
                safari.terminate()
                app.activate()
                XCTAssertTrue(app.wait(for: .runningForeground, timeout: 30))
            } else {
                reveal(app.staticTexts["暂无可用预约入口"].firstMatch, in: app)
                XCTAssertFalse(link.exists)
                XCTAssertFalse(app.buttons["event-slab-preview"].exists)
            }
            let close = app.buttons["close-detail"].firstMatch
            XCTAssertTrue(close.waitForExistence(timeout: 12))
            close.tap()
            XCTAssertTrue(detail.waitForNonExistence(timeout: 12))
            XCTAssertTrue(card.waitForExistence(timeout: 10))
        }

        // A second real announcement has no verified standalone booking.
        let original = try XCTUnwrap(identity)
        if pushes {
            XCUIDevice.shared.press(.home)
            // On a loaded runner Home can take several seconds, or the app
            // can go straight to suspended. Observe either state before
            // allowing the service to publish. A crash is never background.
            let deadline = ProcessInfo.processInfo.systemUptime + 30
            var state = app.state
            while state == .runningForeground && ProcessInfo.processInfo.systemUptime < deadline {
                try await Task.sleep(for: .milliseconds(150))
                state = app.state
            }
            guard state == .runningBackground || state == .runningBackgroundSuspended else {
                let diagnostic = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
                diagnostic.name = "Notification-background-failed"
                diagnostic.lifetime = .keepAlways
                add(diagnostic)
                XCTFail("Expected Paddock in background before delivery, state \(state.rawValue)")
                return
            }
            print("PUSH_BACKGROUND_MS", Int64(Date().timeIntervalSince1970 * 1000), state.rawValue)
        }
        let popupKey = try await trigger(4)
        if pushes {
            let banner = springboard.descendants(matching: .any).matching(
                NSPredicate(format: "label CONTAINS %@", "Silverstone")).firstMatch
            // Allow a single loaded simulator injection to finish. The server
            // logs injection duration separately from the in-app response.
            guard banner.waitForExistence(timeout: 165) else {
                let diagnostic = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
                diagnostic.name = "Simulator-notification-missing"
                diagnostic.lifetime = .keepAlways
                add(diagnostic)
                XCTFail("No simulator notification with the Silverstone title")
                return
            }
            print("PUSH_BANNER_MS", Int64(Date().timeIntervalSince1970 * 1000), popupKey)
            // Record arrival before waiting for the banner to finish sliding in.
            try await Task.sleep(for: .milliseconds(550))
            let notice = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
            notice.name = "Simulator-Silverstone-notification"
            notice.lifetime = .keepAlways
            add(notice)
            banner.tap()
            guard app.wait(for: .runningForeground, timeout: 25) else {
                let diagnostic = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
                diagnostic.name = "Notification-resume-failed"
                diagnostic.lifetime = .keepAlways
                add(diagnostic)
                XCTFail("Notification failed to resume Paddock, app state \(app.state.rawValue)")
                return
            }
            let close = app.buttons["close-detail"].firstMatch
            guard close.waitForExistence(timeout: 20),
                  app.staticTexts.matching(NSPredicate(format: "label CONTAINS %@", "Silverstone")).firstMatch.exists else {
                capture("Notification-route-failed")
                XCTFail("Notification must open the published popup, not the old exhibition")
                return
            }
            print("PUSH_OPENED_MS", Int64(Date().timeIntervalSince1970 * 1000), popupKey)
            capture("Push-Opened")
            inspectPreview("Silverstone")
            close.tap()
        }
        let popup = app.buttons.matching(identifier: popupKey).firstMatch
        // A hidden second card is insufficient. No swiping, refresh, deep
        // link or test-only selection is allowed to expose the foreground addition.
        guard popup.waitForExistence(timeout: 32) else {
            capture("Missing-4")
            XCTFail("Reviewed popup missing: \(app.debugDescription)")
            return
        }
        let layoutDeadline = ProcessInfo.processInfo.systemUptime + 8
        while ProcessInfo.processInfo.systemUptime < layoutDeadline {
            if popup.isHittable, abs(popup.frame.midX - app.frame.midX) < app.frame.width * 0.20 { break }
            try await Task.sleep(for: .milliseconds(180))
        }
        XCTAssertLessThan(abs(popup.frame.midX - app.frame.midX), app.frame.width * 0.20)
        if !pushes { XCTAssertTrue(app.staticTexts["新收录"].firstMatch.waitForExistence(timeout: 5)) }
        let ms = Int64(Date().timeIntervalSince1970 * 1000)
        let observed = "POPUP_CARD_MS \(ms) \(popup.identifier)"
        print(observed)
        let timing = XCTAttachment(string: observed)
        timing.name = "Replay-Time-4"
        timing.lifetime = .keepAlways
        add(timing)
        capture("Popup")
        XCTAssertTrue(popup.isHittable)
        XCTAssertEqual(popup.identifier, popupKey)
        XCTAssertNotEqual(popup.identifier, original)
        for field in ["Silverstone Museum Pop-Up", "Silverstone Circuit", "2026-12-11",
                      "2026-12-31", "已公布", "预约状态待公布", "25 日闭馆"] {
            XCTAssertTrue(popup.label.contains(field), popup.label)
        }
        XCTAssertFalse(popup.label.contains("提供预约入口"))
        popup.tap()
        if !pushes { inspectPreview("Silverstone") }
        reveal(app.staticTexts["暂无可用预约入口"].firstMatch, in: app)
        XCTAssertFalse(link.exists)
        XCTAssertTrue(app.links["官方公告"].exists || app.buttons["官方公告"].exists)
        capture("Popup-Details")
        app.buttons["close-detail"].firstMatch.tap()
        let wall = app.buttons["tab-wall"]
        XCTAssertTrue(wall.waitForExistence(timeout: 12))
        wall.tap()
        let studio = app.buttons["open-studio"]
        XCTAssertTrue(studio.waitForExistence(timeout: 10))
        XCTAssertEqual(app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH %@", "keepsake-")).count, 0)
        XCTAssertTrue(app.buttons["monthly-recap"].exists && app.buttons["season-yearbook"].exists)
        if !studio.isHittable { reveal(studio, in: app) }
        studio.tap()
        let live = app.buttons["studio-live-" + String(popupKey.dropFirst("feature-".count))]
        XCTAssertTrue(live.waitForExistence(timeout: 18))
        XCTAssertTrue(live.label.contains("Silverstone"))
        XCTAssertFalse(app.buttons["studio-live-" + String(original.dropFirst("feature-".count))].exists)
        XCTAssertEqual(app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH %@", "studio-live-")).count, 1)
        capture("Studio-Published")
        print("STUDIO_VERIFIED one_published_no_attendance")
    }

    @MainActor
    func testMuseDiscover() async throws {
        struct Receipt: Decodable { let id: String; let revision: Int }
        let base = "https://127.0.0.1:19443"
        let app = launch(base)
        let empty = app.descendants(matching: .any).matching(identifier: "discover-empty").firstMatch
        XCTAssertTrue(empty.waitForExistence(timeout: 30))
        var firstID: String?
        for revision in 1...3 {
            let start = Date()
            var request = URLRequest(url: URL(string: base + "/test/advance/\(revision)")!)
            request.httpMethod = "POST"
            let (data, response) = try await URLSession.shared.data(for: request)
            XCTAssertEqual((response as? HTTPURLResponse)?.statusCode, 200)
            let receipt = try JSONDecoder().decode(Receipt.self, from: data)
            XCTAssertEqual(receipt.revision, revision)
            if firstID == nil { firstID = receipt.id }
            XCTAssertEqual(firstID, receipt.id)
            let feature = app.buttons["feature-" + receipt.id]
            let state = ["已公布", "已延期", "已取消"][revision - 1]
            let predicate = revision == 1
                ? NSPredicate(format: "label CONTAINS %@ OR label CONTAINS %@", state, "已结束")
                : NSPredicate(format: "label CONTAINS %@", state)
            let updated = app.buttons.matching(identifier: "feature-" + receipt.id).matching(predicate).firstMatch
            guard updated.waitForExistence(timeout: 30) else {
                XCTFail("Revision \(revision) missing. \(app.debugDescription)")
                return
            }
            let elapsed = Int(-start.timeIntervalSinceNow * 1000)
            let measurement = "MUSE_UI revision=\(revision) id=\(receipt.id) trigger_to_card_ms=\(elapsed)"
            print(measurement)
            let timing = XCTAttachment(string: measurement)
            timing.name = "Muse-Latency-\(revision)"
            timing.lifetime = .keepAlways
            add(timing)
            XCTAssertEqual(app.buttons.matching(identifier: "feature-" + receipt.id).count, 1)
            for fact in ["From Track To You The Champions Edition", "Plaza PETRONAS, KLCC",
                         "2026-12-11", "2026-12-13", "预约已关闭"] {
                XCTAssertTrue(feature.label.contains(fact), feature.label)
            }
            if revision == 1 { XCTAssertTrue(feature.label.contains("仅限持证者"), feature.label) }
            XCTAssertFalse(feature.label.contains("提供预约入口"))
            let image = XCTAttachment(screenshot: app.screenshot())
            image.name = "Muse-Discover-\(revision)"
            image.lifetime = .keepAlways
            add(image)
            if revision == 1 {
                feature.tap()
                let unavailable = app.staticTexts["暂无可用预约入口"]
                reveal(unavailable, in: app)
                XCTAssertFalse(app.descendants(matching: .any).matching(identifier: "booking-link").firstMatch.exists)
                XCTAssertTrue(app.links["官方公告"].exists || app.buttons["官方公告"].exists)
                app.buttons["close-detail"].tap()
                XCTAssertTrue(feature.waitForExistence(timeout: 10))
            }
        }
    }
    #endif

    @MainActor
    func testPublishedDiscoverCompletesWithoutSampleFallback() {
        let app = launch("https://paddock-api.vercel.app")
        let feature = app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH %@", "feature-")).firstMatch
        let empty = app.descendants(matching: .any).matching(identifier: "discover-empty").firstMatch
        let settled = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
            feature.exists || empty.exists
        }, object: nil)
        XCTAssertEqual(XCTWaiter.wait(for: [settled], timeout: 45), .completed)
        XCTAssertFalse(app.buttons["feature-silver-arrows"].exists)
        XCTAssertFalse(app.buttons["重新连接"].exists)
        if feature.exists {
            feature.tap()
            XCTAssertTrue(app.descendants(matching: .any).matching(identifier: "event-lifecycle").firstMatch.waitForExistence(timeout: 10))
        }
        let attachment = XCTAttachment(screenshot: app.screenshot())
        attachment.name = "Published-reader"
        attachment.lifetime = .keepAlways
        add(attachment)
    }

    @MainActor
    func testStudioRapidFlipStress() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["-ephemeral-edition", "-AppleLanguages", "(zh-Hans)"]
        app.launchEnvironment["PADDOCK_TEST_REFLECTION"] = "tilt-right"
        app.launch()
        let wall = app.buttons["tab-wall"]
        XCTAssertTrue(wall.waitForExistence(timeout: 15))
        wall.tap()
        let studio = app.buttons["open-studio"]
        reveal(studio, in: app)
        studio.tap()
        let proof = app.descendants(matching: .any).matching(identifier: "studio-001").firstMatch
        let face = app.descendants(matching: .any).matching(identifier: "keepsake-face").firstMatch
        let flip = app.buttons["keepsake-flip"]
        let reset = app.buttons["keepsake-reset"]
        func expectSide(_ side: String) {
            let match = XCTNSPredicateExpectation(predicate: NSPredicate(format: "value == %@", side), object: face)
            XCTAssertEqual(XCTWaiter.wait(for: [match], timeout: 5), .completed, side)
            XCTAssertEqual(app.state, .runningForeground)
        }
        for _ in 0..<2 {
            XCTAssertTrue(proof.waitForExistence(timeout: 8))
            proof.tap()
            XCTAssertTrue(face.waitForExistence(timeout: 8))
            expectSide("正面")
            // Single tap() calls can wait for the app to idle between events.
            // Multi-taps exercise interruption and reversal during a single turn.
            for _ in 0..<3 {
                flip.tap(withNumberOfTaps: 5, numberOfTouches: 1)
                expectSide("背面")
                reset.tap()
                let upright = XCTNSPredicateExpectation(predicate: NSPredicate(format: "enabled == false"), object: reset)
                XCTAssertEqual(XCTWaiter.wait(for: [upright], timeout: 5), .completed)
                expectSide("正面")
            }
            let center = face.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5))
            center.press(forDuration: 0.08, thenDragTo: center.withOffset(CGVector(dx: 48, dy: -22)))
            XCTAssertTrue(reset.isEnabled)
            flip.tap()
            expectSide("背面")
            flip.tap()
            expectSide("正面")
            app.buttons["close-detail"].firstMatch.tap()
            XCTAssertTrue(app.buttons["完成"].waitForExistence(timeout: 5))
        }
    }

    @MainActor
    func testStudioLightProofs() {
        continueAfterFailure = false
        for pose in ["left", "right"] {
            let app = XCUIApplication()
            app.launchArguments = ["-ephemeral-edition", "-AppleLanguages", "(zh-Hans)"]
            app.launchEnvironment["PADDOCK_TEST_REFLECTION"] = pose
            app.launch()
            XCTAssertTrue(app.buttons["tab-wall"].waitForExistence(timeout: 15))
            app.buttons["tab-wall"].tap()
            let studio = app.buttons["open-studio"]
            reveal(studio, in: app)
            studio.tap()
            XCTAssertTrue(app.buttons["完成"].waitForExistence(timeout: 8))
            for code in ["001", "002", "003", "004", "005", "006", "007", "008", "009", "010"] {
                let proof = app.descendants(matching: .any).matching(identifier: "studio-" + code).firstMatch
                let scroll = app.scrollViews.firstMatch
                for _ in 0..<14 {
                    let viewport = app.windows.firstMatch.frame
                    if proof.exists, proof.isHittable, proof.frame.minY > viewport.minY + 104,
                       proof.frame.maxY < viewport.maxY - 8 { break }
                    let reverse = proof.exists && proof.frame.minY <= viewport.minY + 104
                    let start = scroll.coordinate(withNormalizedOffset: CGVector(dx: 0.56, dy: reverse ? 0.31 : 0.72))
                    let end = scroll.coordinate(withNormalizedOffset: CGVector(dx: 0.56, dy: reverse ? 0.64 : 0.39))
                    start.press(forDuration: 0.05, thenDragTo: end, withVelocity: .slow, thenHoldForDuration: 0.12)
                }
                guard proof.exists && proof.isHittable else {
                    XCTFail("Couldn’t reach proof " + code)
                    return
                }
                proof.tap()
                let card = app.descendants(matching: .any).matching(identifier: "keepsake-face").firstMatch
                XCTAssertTrue(card.waitForExistence(timeout: 8))
                XCTAssertEqual(card.value as? String, "正面")
                func keep(_ position: String) {
                    let image = XCTAttachment(screenshot: card.screenshot())
                    image.name = "Slab-" + code + "-" + position
                    image.lifetime = .keepAlways
                    add(image)
                }
                keep(pose)
                XCTAssertFalse(app.buttons["share-keepsake"].exists)
                if pose == "left" && ["004", "009"].contains(code) {
                    let center = card.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5))
                    center.press(forDuration: 0.12, thenDragTo: center.withOffset(CGVector(dx: 52, dy: -13)))
                    keep("inclined")
                    app.buttons["keepsake-flip"].tap()
                    let back = XCTNSPredicateExpectation(predicate: NSPredicate(format: "value == %@", "背面"), object: card)
                    XCTAssertEqual(XCTWaiter.wait(for: [back], timeout: 6), .completed)
                    keep("back")
                    app.buttons["keepsake-reset"].tap()
                    let front = XCTNSPredicateExpectation(predicate: NSPredicate(format: "value == %@", "正面"), object: card)
                    XCTAssertEqual(XCTWaiter.wait(for: [front], timeout: 6), .completed)
                }
                app.buttons["close-detail"].firstMatch.tap()
                XCTAssertTrue(app.buttons["完成"].waitForExistence(timeout: 5))
            }
            app.buttons["完成"].tap()
            app.terminate()
        }
    }

    @MainActor
    func testStudioProofsRemainSeparateFromOwnedCards() {
        let app = launch("https://localhost:18443")
        let wall = app.buttons["tab-wall"]
        XCTAssertTrue(wall.waitForExistence(timeout: 15))
        wall.tap()
        app.buttons["open-studio"].tap()
        for code in ["001", "002", "003"] {
            let proof = app.descendants(matching: .any).matching(identifier: "studio-" + code).firstMatch
            reveal(proof, in: app)
            // XCTest can hit a sliver of a card that is still below the fold.
            for _ in 0..<3 where proof.frame.maxY > app.windows.firstMatch.frame.maxY - 16 {
                app.swipeUp()
            }
            XCTAssertLessThanOrEqual(proof.frame.maxY, app.windows.firstMatch.frame.maxY)
            let image = XCTAttachment(screenshot: proof.screenshot())
            image.name = "Studio-" + code
            image.lifetime = .keepAlways
            add(image)
            proof.tap()
            let card = app.descendants(matching: .any).matching(identifier: "keepsake-face").firstMatch
            XCTAssertTrue(card.waitForExistence(timeout: 8))
            XCTAssertEqual(card.value as? String, "正面")
            let center = card.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5))
            let shift = center.withOffset(CGVector(dx: app.windows.firstMatch.frame.width * 0.17, dy: -12))
            center.press(forDuration: 0.1, thenDragTo: shift)
            let oblique = XCTAttachment(screenshot: card.screenshot())
            oblique.name = "Inclined-" + code
            oblique.lifetime = .keepAlways
            add(oblique)
            app.buttons["keepsake-flip"].tap()
            let back = XCTNSPredicateExpectation(predicate: NSPredicate(format: "value == %@", "背面"), object: card)
            XCTAssertEqual(XCTWaiter.wait(for: [back], timeout: 5), .completed)
            let reverse = XCTAttachment(screenshot: card.screenshot())
            reverse.name = "Reverse-" + code
            reverse.lifetime = .keepAlways
            add(reverse)
            app.buttons["keepsake-reset"].tap()
            let front = XCTNSPredicateExpectation(predicate: NSPredicate(format: "value == %@", "正面"), object: card)
            XCTAssertEqual(XCTWaiter.wait(for: [front], timeout: 5), .completed)
            app.buttons["close-detail"].tap()
            XCTAssertTrue(app.buttons["完成"].waitForExistence(timeout: 5))
        }
        app.buttons["完成"].tap()
        XCTAssertFalse(app.buttons["keepsake-" + id].exists)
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
        XCTAssertFalse(app.buttons["toggle-attendance"].exists)
        let intro = app.staticTexts["详情核验完成，观赛入口已更新。"]
        reveal(intro, in: app)
        let link = app.descendants(matching: .any).matching(identifier: "booking-link").firstMatch
        reveal(link, in: app)
        link.tap()
        let safari = XCUIApplication(bundleIdentifier: "com.apple.mobilesafari")
        XCTAssertTrue(safari.wait(for: .runningForeground, timeout: 15))
        let destination = safari.webViews.staticTexts["Synthetic watch party fixture"].firstMatch
        XCTAssertTrue(destination.waitForExistence(timeout: 45), "Safari must display the published booking destination")
        app.activate()
        app.buttons["close-detail"].tap()
        app.buttons["tab-schedule"].tap()
        XCTAssertTrue(app.buttons["schedule-" + id].exists)
        app.buttons["tab-wall"].tap()
        app.segmentedControls["wall-section"].buttons["收藏活动"].tap()
        XCTAssertTrue(app.buttons["wall-" + id].exists)
        XCTAssertFalse(app.buttons["keepsake-" + id].exists)
    }

    @MainActor
    func testLocalMuseReplayIssuesWokingEdition() {
        checkEdition("Woking", path: "replay", title: "McLaren Racing Club Member Day",
                     expectedDays: ["2026-11-15"])
    }

    @MainActor
    func testKualaLumpurWeekendIssuesItsOwnEdition() {
        checkEdition("KLCC", path: "klcc", title: "From Track To You: The Champions Edition",
                     expectedDays: ["2026-12-11", "2026-12-12", "2026-12-13"])
    }

    @MainActor
    private func checkEdition(_ name: String, path: String, title: String, expectedDays: [String]) {
        let app = launch("https://localhost:18443/" + path)
        let feature = app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH %@", "feature-")).firstMatch
        XCTAssertTrue(feature.waitForExistence(timeout: 15))
        feature.tap()
        let attendance = app.buttons["toggle-attendance"]
        reveal(attendance, in: app)
        attendance.tap()
        app.buttons["save-memory"].tap()
        let done = app.buttons["memory-done"]
        XCTAssertTrue(done.waitForExistence(timeout: 6))
        XCTAssertTrue(expectedDays.contains(app.staticTexts["memory-local-date"].label))
        let printProof = XCTAttachment(screenshot: app.screenshot())
        printProof.name = name + "-issued"
        printProof.lifetime = .keepAlways
        add(printProof)
        done.tap()
        app.buttons["close-detail"].tap()
        app.buttons["tab-wall"].tap()
        let card = app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH %@", "keepsake-")).firstMatch
        XCTAssertTrue(card.waitForExistence(timeout: 6))
        XCTAssertTrue(card.label.contains(title))
        card.tap()
        let face = app.descendants(matching: .any).matching(identifier: "keepsake-face").firstMatch
        XCTAssertTrue(face.waitForExistence(timeout: 6))
        let evidence = XCTAttachment(screenshot: face.screenshot())
        evidence.name = name + "-inspected"
        evidence.lifetime = .keepAlways
        add(evidence)
    }

    @MainActor
    func testFinishedEventRequiresAttendanceAndKeepsPosterWhenItIsRevoked() {
        let app = launch("https://localhost:18443/completed")
        let feature = app.buttons["feature-" + id]
        XCTAssertTrue(feature.waitForExistence(timeout: 15))
        feature.tap()
        let poster = app.buttons["toggle-poster"]
        reveal(poster, in: app)
        poster.tap()
        app.buttons["close-detail"].tap()
        app.buttons["tab-wall"].tap()
        let sections = app.segmentedControls["wall-section"]
        sections.buttons["收藏活动"].tap()
        let saved = app.buttons["wall-" + id]
        let keepsake = app.buttons["keepsake-" + id]
        XCTAssertTrue(saved.waitForExistence(timeout: 4))
        XCTAssertFalse(keepsake.exists)
        saved.tap()
        let attendance = app.buttons["toggle-attendance"]
        reveal(attendance, in: app)
        attendance.tap()
        let note = app.descendants(matching: .any).matching(identifier: "memory-note").firstMatch
        reveal(note, in: app)
        note.tap()
        note.typeText("Pit lane diary")
        app.buttons["save-memory"].tap()
        app.buttons["memory-done"].tap()
        app.buttons["close-detail"].tap()
        sections.buttons["参与纪念卡"].tap()
        XCTAssertTrue(keepsake.waitForExistence(timeout: 4))
        XCTAssertTrue(keepsake.label.contains("模拟器测试会场"))
        XCTAssertTrue(keepsake.label.contains("2025-10-03"))
        app.buttons["monthly-recap"].tap()
        XCTAssertTrue(app.staticTexts["archive-totals"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.staticTexts["archive-totals"].label.contains("1"))
        XCTAssertTrue(app.staticTexts["Pit lane diary"].exists)
        app.buttons["完成"].tap()
        app.buttons["season-yearbook"].tap()
        app.buttons["卡墙"].tap()
        let yearlyCard = app.buttons["archive-card-" + id]
        yearlyCard.tap()
        XCTAssertTrue(app.buttons["share-keepsake"].waitForExistence(timeout: 5))
        app.buttons["close-detail"].tap()
        app.buttons["完成"].tap()
        keepsake.tap()
        let face = app.descendants(matching: .any).matching(identifier: "keepsake-face").firstMatch
        XCTAssertTrue(face.waitForExistence(timeout: 4))
        let attachment = XCTAttachment(screenshot: face.screenshot())
        XCTAssertTrue(app.buttons["share-keepsake"].exists)
        attachment.name = "Earned-keepsake"
        attachment.lifetime = .keepAlways
        add(attachment)
        app.buttons["keepsake-event-details"].tap()
        reveal(poster, in: app)
        poster.tap()
        app.buttons["close-detail"].tap()
        XCTAssertTrue(keepsake.waitForExistence(timeout: 4))
        XCTAssertFalse(saved.exists)
        keepsake.tap()
        app.buttons["keepsake-event-details"].tap()
        reveal(poster, in: app)
        poster.tap()
        reveal(attendance, in: app)
        attendance.tap()
        app.buttons["删除到场记录"].tap()
        app.buttons["确认删除"].tap()
        app.buttons["close-detail"].tap()
        sections.buttons["收藏活动"].tap()
        XCTAssertTrue(saved.waitForExistence(timeout: 4))
        XCTAssertFalse(keepsake.exists)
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
