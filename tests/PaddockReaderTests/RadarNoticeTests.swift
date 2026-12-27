import XCTest
@testable import PaddockReader

final class RadarNoticeTests: XCTestCase {
    let id = UUID()
    let key = "radar|https://staging.example.invalid"
    var fields: [AnyHashable: Any] {
        ["event_id": id.uuidString.lowercased(), "kind": "event_created", "revision": 2, "paddock": 1]
    }
    func testRemoteTargetsOnlyTheRegisteredReaderAndPublishedRevision() throws {
        var packet = fields
        packet["booking_url"] = "https://untrusted.invalid"
        let notice = try XCTUnwrap(RadarNotice(packet, readerKey: key, remote: true, opened: true))
        var event = DropEvent(id: id, title: "Munich", team: nil, category: .popup,
                              location: "Pineapple Park", bookingStartTime: nil, bookingChannel: "",
                              posterURL: "", accentHex: "194C55", summary: "", coverTitle: "",
                              edition: "", timeZoneID: "Europe/Berlin", announcedAt: nil, revision: 1)
        XCTAssertNil(notice.visibleEvent(in: [event], currentReader: key))
        event.revision = 2
        XCTAssertEqual(notice.visibleEvent(in: [event], currentReader: key)?.id, id)
        XCTAssertNil(notice.visibleEvent(in: [event], currentReader: key + "/other"))
        event.revision = nil
        XCTAssertNil(notice.visibleEvent(in: [event], currentReader: key))
    }
    func testRejectsStringsOverflowBooleanAndUnknownVersions() {
        for invalid: Any in [true, -2, 0, 1.25, "2", Int.max] as [Any] {
            var bad = fields
            bad["revision"] = invalid
            XCTAssertNil(RadarNotice(bad, readerKey: key, remote: true, opened: false))
        }
        for (name, value) in [("paddock", 2 as Any), ("paddock", true), ("kind", "offer"),
                              ("reader_key", key), ("event_id", "banner")] {
            var bad = fields
            bad[name] = value
            XCTAssertNil(RadarNotice(bad, readerKey: key, remote: true, opened: false))
        }
    }
    func testNewerNotificationBlocksStaleBookingAfterFailedRead() throws {
        var inbox = RadarNoticeInbox()
        inbox.bind(key)
        var event = DropEvent(id: id, title: "Munich", team: nil, category: .popup,
                              location: "Pineapple Park", bookingStartTime: nil, bookingChannel: "",
                              posterURL: "", accentHex: "194C55", summary: "", coverTitle: "",
                              edition: "", timeZoneID: "Europe/Berlin", announcedAt: nil, revision: 1)
        XCTAssertTrue(inbox.allowsBooking(event, readerKey: key))
        var packet = fields
        packet["kind"] = "event_cancelled"
        let notice = try XCTUnwrap(RadarNotice(packet, readerKey: key, remote: true, opened: false))
        XCTAssertTrue(inbox.receive(notice))
        XCTAssertFalse(inbox.allowsBooking(event, readerKey: key))
        let request = try XCTUnwrap(inbox.next)
        inbox.finish(request, confirmedEvents: nil)
        XCTAssertFalse(inbox.allowsBooking(event, readerKey: key))
        event.revision = 2
        XCTAssertTrue(inbox.allowsBooking(event, readerKey: key))
        XCTAssertFalse(inbox.allowsBooking(event, readerKey: key + "/other"))
    }
    func testLocalAlertNeverCrossesReaders() {
        let local = IntelligenceAlert(readerKey: key, eventID: id, revision: 2, kind: .newEvent, body: "")
        XCTAssertNotNil(RadarNotice(local.userInfo, readerKey: key, remote: false, opened: true))
        XCTAssertNil(RadarNotice(local.userInfo, readerKey: key+"2", remote: false, opened: true))
        XCTAssertNil(RadarNotice(local.userInfo, readerKey: key, remote: true, opened: true))
    }
    func testAPNsTokenIsNeverRoutedToCustomSourceOrProduction() throws {
        let u = "https://staging.example.invalid"
        let endpoint = try RadarEndpoint(u)
        XCTAssertNotNil(PushTrialOrigin(u, reader: endpoint))
        XCTAssertNil(PushTrialOrigin(nil, reader: endpoint))
        XCTAssertNil(PushTrialOrigin(u, reader: nil))
        XCTAssertNil(PushTrialOrigin(u, reader: try RadarEndpoint(u + ".other.invalid")))
        for address in [u + "/untrusted", "https://paddock-api.vercel.app", "https://localhost",
                        "https://paddock-api.vercel.app.", "https://127.0.0.2",
                        "https://[::1]", "https://edge.local", "https://test.localhost",
                        "https://reader.invalid:8443"] {
            XCTAssertNil(PushTrialOrigin(address, reader: try RadarEndpoint(address)))
        }
    }
}
