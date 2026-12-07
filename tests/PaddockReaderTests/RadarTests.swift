import Foundation
import SwiftData
import XCTest
@testable import PaddockReader

private final class StubTransport: URLProtocol {
    typealias Reply = (Int, [String: String], Data)
    static var reply: ((URLRequest) throws -> Reply)?
    static var projection: Reply?

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() {
        do {
            guard let reply = Self.reply else { throw URLError(.notConnectedToInternet) }
            let (status, headers, data) = try request.url?.path.hasSuffix("/v1/ios/drop-events") == true
                ? (Self.projection ?? (200, [:], Data("[]".utf8))) : reply(request)
            let http = HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: "HTTP/1.1", headerFields: headers)!
            client?.urlProtocol(self, didReceive: http, cacheStoragePolicy: .notAllowed)
            client?.urlProtocol(self, didLoad: data)
            client?.urlProtocolDidFinishLoading(self)
        } catch {
            client?.urlProtocol(self, didFailWithError: error)
        }
    }
    override func stopLoading() {}
}

final class RadarTests: XCTestCase {
    private let id = UUID(uuidString: "A0000000-0000-4000-8000-000000000001")!
    private let source = ["source_id": "fixture", "source_url": "https://example.invalid/source", "observed_at": "2026-12-01T06:01:23.6944965Z"]

    private func client(_ url: String = "https://reader.invalid/api/") throws -> HTTPFlowTracerClient {
        let config = URLSessionConfiguration.ephemeral
        config.protocolClasses = [StubTransport.self]
        return HTTPFlowTracerClient(endpoint: try RadarEndpoint(url), session: URLSession(configuration: config), sleep: { _ in })
    }

    private func record(revision: Int = 1, lifecycle: String = "scheduled") -> [String: Any] {
        ["id": id.uuidString, "revision": revision, "kind": "watch_party", "title": "Contract fixture",
         "lifecycle": lifecycle, "sources": [source], "start_date": "2026-12-06"]
    }

    private func page(_ rows: [[String: Any]], next: String? = nil) throws -> Data {
        try JSONSerialization.data(withJSONObject: ["items": rows, "next_cursor": next as Any? ?? NSNull()])
    }

    override func tearDown() {
        StubTransport.reply = nil
        StubTransport.projection = nil
        super.tearDown()
    }

    func testNativePrintRevisionAndNullableCanonicalFacts() async throws {
        var native: [String: Any] = ["id": id.uuidString, "revision": 1, "category": "watchParty",
            "title": "Contract fixture", "location": "地点待公布", "bookingChannel": "预约渠道待公布",
            "posterURL": "", "accentHex": "153C62", "summary": "Projection fallback", "coverTitle": "Native cover",
            "edition": "TEST", "timeZoneID": "GMT"]
        func setProjection() throws {
            StubTransport.projection = (200, ["ETag": "native"], try JSONSerialization.data(withJSONObject: [native]))
        }
        try setProjection()
        var row = record()
        row["booking_url"] = "https://example.invalid/official"
        row["activity_category"] = "driver_appearance"
        let index = try page([row])
        StubTransport.reply = { _ in (200, [:], index) }
        let api = try client()
        let first = try await api.snapshot(previous: nil)
        let event = try XCTUnwrap(first.events.first)
        XCTAssertEqual(event.coverTitle, "Native cover")
        XCTAssertEqual(event.activityCategory, "driver_appearance")
        XCTAssertEqual(event.bookingURL?.host, "example.invalid")
        XCTAssertTrue(event.timeZoneID.isEmpty)
        XCTAssertTrue(event.summary.isEmpty)
        StubTransport.projection = (304, [:], Data())
        let refreshed = try await api.snapshot(previous: first)
        XCTAssertEqual(refreshed.events, first.events)
        native["revision"] = 99
        try setProjection()
        let unmatched = try await api.snapshot(previous: refreshed)
        XCTAssertNotEqual(unmatched.events.first?.coverTitle, "Native cover")
    }

    func testKeepsakeWaitsForVenueEndAndHonorsCorrections() async throws {
        var row = record()
        row["time_zone"] = "Asia/Shanghai"
        row["end_date"] = "2026-12-07"
        let reply = try page([row])
        StubTransport.reply = { _ in (200, [:], reply) }
        let events = try await client().events()
        var event = try XCTUnwrap(events.first)
        let end = try XCTUnwrap(ISO8601DateFormatter().date(from: "2026-12-07T16:00:00Z"))
        XCTAssertEqual(event.keepsakeUnlockDate, end)
        XCTAssertFalse(event.hasFinished(at: end.addingTimeInterval(-1)))
        XCTAssertTrue(event.hasFinished(at: end))
        XCTAssertTrue(event.canRecordAttendance(at: end))
        XCTAssertFalse(event.canRecordAttendance(at: end.addingTimeInterval(-3 * 86400)))
        event.endsAt = end.addingTimeInterval(-3600)
        XCTAssertEqual(event.keepsakeUnlockDate, event.endsAt)
        for status in [EventLifecycle.cancelled, .postponed] {
            event.publishedLifecycle = status
            XCTAssertFalse(event.hasFinished(at: end))
            XCTAssertFalse(event.canRecordAttendance(at: end))
        }
        event.publishedLifecycle = .scheduled
        event.endDate = nil
        event.endsAt = nil
        XCTAssertFalse(event.hasFinished(at: end))
        event.publishedLifecycle = .completed
        XCTAssertTrue(event.hasFinished(at: end))
    }

    @MainActor
    func testIssuedCardRetainsSnapshotAndSerialAfterRevision() async throws {
        let original = try page([record(revision: 1, lifecycle: "completed")])
        StubTransport.reply = { _ in (200, [:], original) }
        let api = try client()
        let edition = try await api.events()
        let event = try XCTUnwrap(edition.first)
        let garage = Garage(editionData: Data(), key: "fixture")
        garage.collectedPosters = [id]
        XCTAssertNil(garage.attendance)
        garage.markAttended(id, at: .now, event: event)
        let first = try XCTUnwrap(garage.attendance?.first)
        garage.markAttended(id, at: .now, event: event)
        XCTAssertEqual(garage.attendance?.count, 1)
        XCTAssertNotNil(first.issueID)
        var updated = record(revision: 2)
        updated["location"] = "Revised fixture venue"
        let revised = try page([updated])
        StubTransport.reply = { _ in (200, [:], revised) }
        let refreshed = try await api.events()
        XCTAssertNotEqual(first.cardEvent?.location, refreshed.first?.location)
        XCTAssertEqual(first, garage.attendance?.first)
        garage.collectedPosters = []
        XCTAssertTrue(garage.retainedIDs.contains(id))
    }

    func testMappingPreservesPrecisionProvenanceAndSuppliedBookingURL() async throws {
        var row = record()
        row["booking_channel"] = "https://example.invalid/ticket?date=2026"
        let first = try page([row])
        StubTransport.reply = { _ in (200, [:], first) }
        let records = try await client().events()
        let event = try XCTUnwrap(records.first)
        XCTAssertFalse(event.isSample)
        XCTAssertEqual(event.category, .watchParty)
        XCTAssertEqual(event.startDate, "2026-12-06")
        XCTAssertNil(event.startsAt)
        XCTAssertNil(event.bookingStartTime)
        XCTAssertNil(event.team)
        XCTAssertNotNil(event.lastVerifiedAt)
        XCTAssertEqual(event.bookingURL?.absoluteString, row["booking_channel"] as? String)
        for text in ["请前往官网", "前往 https://example.invalid/tickets", "http://example.invalid", "javascript:alert(1)", "https://name@site.invalid/"] {
            XCTAssertNil(DropEvent.webURL(text))
        }
        XCTAssertThrowsError(try RadarEndpoint("https://example.invalid?token=hidden"))
    }

    func testChangedLaterPageAfter304AndOpaqueCursor() async throws {
        let api = try client()
        let first = try page([record()], next: "a+&/%")
        let second = try page([record(revision: 2)])
        let changed = try page([record(revision: 3, lifecycle: "postponed")])
        StubTransport.reply = { request in
            XCTAssertEqual(request.url?.path, "/api/v1/events")
            let cursor = URLComponents(url: request.url!, resolvingAgainstBaseURL: false)?.queryItems?.first { $0.name == "cursor" }
            if let cursor { XCTAssertEqual(cursor.value, "a+&/%") }
            return (200, ["ETag": cursor == nil ? "first" : "second"], cursor == nil ? first : second)
        }
        let cached = try await api.snapshot(previous: nil)
        XCTAssertEqual(cached.events.count, 1)
        XCTAssertEqual(cached.events.first?.revision, 2)
        StubTransport.reply = { request in
            switch request.value(forHTTPHeaderField: "If-None-Match") {
            case "first": return (304, [:], Data())
            case "second": return (200, ["ETag": "third"], changed)
            default: XCTFail("Missing page-specific validator"); throw URLError(.badServerResponse)
            }
        }
        let updated = try await api.snapshot(previous: cached)
        XCTAssertEqual(updated.events.first?.lifecycle, .postponed)
    }

    func testRetriesTransientFailureButRejectsPermanentHTTPFailure() async throws {
        let api = try client()
        let ok = try page([])
        var attempts = 0
        StubTransport.reply = { _ in
            attempts += 1
            return attempts == 1 ? (503, [:], Data()) : (200, [:], ok)
        }
        let events = try await api.events()
        XCTAssertTrue(events.isEmpty)
        XCTAssertEqual(attempts, 2)
        attempts = 0
        StubTransport.reply = { _ in attempts += 1; return (403, [:], Data()) }
        do { _ = try await api.events(); XCTFail("Expected HTTP error") } catch RadarError.http(403) {}
        XCTAssertEqual(attempts, 1)
    }

    func testRejectsCursorLoopAndInvalidCivilDate() async throws {
        let api = try client()
        let loop = try page([], next: "repeat")
        StubTransport.reply = { _ in (200, [:], loop) }
        do { _ = try await api.events(); XCTFail("Expected cycle failure") } catch RadarError.pagination {}
        var row = record()
        row["start_date"] = "2026-02-30"
        let bad = try page([row])
        StubTransport.reply = { _ in (200, [:], bad) }
        do { _ = try await api.events(); XCTFail("Expected invalid civil date") } catch RadarError.invalidEvent {}
    }

    @MainActor
    func testAtomicOfflineFallbackRevisionsAndIndependentLibrary() async throws {
        let container = try ModelContainer(for: Garage.self, configurations: ModelConfiguration(isStoredInMemoryOnly: true))
        let context = container.mainContext
        let api = try client()
        let installed = PaddockStore()
        await installed.loadSample(in: context, from: MockFlowTracerClient(anchor: .now))
        let demo = try XCTUnwrap(installed.garage)
        demo.collectedPosters = [try XCTUnwrap(installed.events.first?.id)]
        try context.save()
        let ok = try page([record(revision: 3)])
        StubTransport.reply = { _ in (200, [:], ok) }
        let online = PaddockStore()
        await online.refresh(in: context, from: api)
        let reader = try XCTUnwrap(online.garage)
        XCTAssertNotEqual(reader.key, demo.key)
        reader.planned = [id]
        reader.collectedPosters = [id]
        XCTAssertNil(reader.attendance)
        reader.markAttended(id, at: Date(timeIntervalSince1970: 10))
        reader.markAttended(id, at: Date(timeIntervalSince1970: 11))
        XCTAssertEqual(reader.attendanceRecords(in: .init(start: .distantPast, end: Date(timeIntervalSince1970: 11))).count, 1)
        reader.removeAttendance(id)
        XCTAssertEqual(reader.collectedPosters, [id])
        try context.save()
        let partial = try page([record(revision: 4)], next: "later")
        StubTransport.reply = { request in
            if request.url!.query!.contains("cursor") { throw URLError(.notConnectedToInternet) }
            return (200, [:], partial)
        }
        let reopened = PaddockStore()
        await reopened.refresh(in: context, from: api)
        XCTAssertNotNil(reopened.errorMessage)
        XCTAssertEqual(reopened.events.first?.revision, 3)
        let detail = try JSONSerialization.data(withJSONObject: record(revision: 5, lifecycle: "cancelled"))
        StubTransport.reply = { _ in (200, [:], detail) }
        await reopened.refreshDetail(id, in: context, from: api)
        XCTAssertEqual(reopened.events.first?.lifecycle, .cancelled)
        StubTransport.reply = { _ in (200, [:], ok) }
        await reopened.refresh(in: context, from: api)
        XCTAssertEqual(reopened.events.first?.revision, 5)
        let empty = try page([])
        StubTransport.reply = { _ in (200, [:], empty) }
        await reopened.refresh(in: context, from: api)
        XCTAssertTrue(reopened.events.isEmpty)
        XCTAssertEqual(reopened.savedEvents.first?.revision, 5)
        XCTAssertEqual(demo.collectedPosters?.count, 1)
        let other = PaddockStore()
        StubTransport.reply = nil
        await other.refresh(in: context, from: try client("https://another.invalid"))
        XCTAssertTrue(other.events.isEmpty && other.savedEvents.isEmpty)
        XCTAssertNil(other.refreshedAt)
    }
}
