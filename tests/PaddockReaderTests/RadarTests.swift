import Foundation
import SwiftData
import XCTest
@testable import PaddockReader

private final class StubTransport: URLProtocol {
    typealias Reply = (Int, [String: String], Data)
    static var reply: ((URLRequest) throws -> Reply)?

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() {
        do {
            guard let reply = Self.reply else { throw URLError(.notConnectedToInternet) }
            let (status, headers, data) = try reply(request)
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

    private func delta(_ row: [String: Any], seq: Int, more: Bool = false) throws -> Data {
        let item: [String: Any] = ["seq": seq, "event": row]
        let result: [String: Any] = ["items": [item], "next_seq": seq, "has_more": more]
        return try JSONSerialization.data(withJSONObject: result)
    }

    func testIncrementalPagesRetainHighestRevisionAndOldETag() async throws {
        let initial = try page([record()])
        StubTransport.reply = { _ in (200, ["ETag": "first"], initial) }
        let api = try client()
        let previous = try await api.snapshot(previous: nil)
        let old = try XCTUnwrap(previous.events.first)
        var revised = record(revision: 4, lifecycle: "cancelled")
        revised["venue"] = "Updated place"
        revised["booking_status"] = "closed"
        let first = try delta(revised, seq: 3, more: true)
        let second = try delta(record(revision: 2), seq: 5)
        StubTransport.reply = { request in
            XCTAssertEqual(request.url?.path, "/api/v1/events/changes")
            let start = request.url?.query?.contains("since_seq=0") == true
            if !start { XCTAssertTrue(request.url?.query?.contains("since_seq=3") == true) }
            return (200, [:], start ? first : second)
        }
        let merged = try await api.incremental(previous: previous)
        let latest = try XCTUnwrap(merged.events.first)
        XCTAssertEqual(merged.changeSequence, 5)
        XCTAssertEqual(merged.pages.first?.events.first?.revision, 1)
        XCTAssertEqual(merged.pages.first?.tag, "first")
        XCTAssertEqual(latest.revision, 4)
        XCTAssertEqual(latest.lifecycle, .cancelled)
        XCTAssertEqual(latest.bookingStatus, "closed")
        var moved = old
        moved.venue = "Other hall"
        XCTAssertTrue(PlanBaseline(old).differs(from: moved))
        XCTAssertFalse(PlanBaseline(old).differs(from: old))
    }

    func testInvalidChangeCursorCannotAdvance() async throws {
        let response = try page([record()])
        StubTransport.reply = { _ in (200, [:], response) }
        let api = try client()
        let previous = try await api.snapshot(previous: nil)
        let broken = Data(#"{"items":[],"next_seq":72,"has_more":true}"#.utf8)
        StubTransport.reply = { _ in (200, [:], broken) }
        do {
            _ = try await api.incremental(previous: previous)
            XCTFail("A partial update must not advance the checkpoint")
        } catch RadarError.pagination {}
        XCTAssertNil(previous.changeSequence)
    }

    func testNewIdentityReconcilesCanonicalMembership() async throws {
        let empty = try page([])
        let rows = try page([record()])
        let change = try delta(record(), seq: 14)
        StubTransport.reply = { _ in (200, [:], empty) }
        let api = try client()
        let previous = try await api.snapshot(previous: nil)
        StubTransport.reply = { request in
            (200, [:], request.url?.path.hasSuffix("/changes") == true ? change : rows)
        }
        let next = try await api.incremental(previous: previous)
        XCTAssertEqual(next.events.first?.id, id)
        XCTAssertEqual(next.changeSequence, 14)
    }

    override func tearDown() {
        StubTransport.reply = nil
        super.tearDown()
    }

    func testCapturedMusePageReachesReaderAndCommissionedEdition() async throws {
        let file = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().appendingPathComponent("fixtures/muse-readback.json")
        let response = try Data(contentsOf: file)
        StubTransport.reply = { request in
            XCTAssertEqual(request.url?.path, "/api/v1/events")
            return (200, [:], response)
        }
        let events = try await client().events()
        XCTAssertEqual(events.count, 1)
        var row = try XCTUnwrap(events.first)
        XCTAssertEqual(row.sources.first?.sourceID, "muse-local-replay")
        XCTAssertEqual(row.bookingStatus, "sold_out")
        XCTAssertNil(row.bookingURL)
        XCTAssertNil(row.startsAt)
        XCTAssertEqual(row.lifecycle, .completed)
        XCTAssertEqual(SlabEdition.commissioned(for: row), .woking)
        row.startDate = "2027-11-15"
        XCTAssertNil(SlabEdition.commissioned(for: row))
        row.startDate = "2026-11-15"
        row.attributions = []
        XCTAssertNil(SlabEdition.commissioned(for: row))
    }

    func testBackfilledAttendanceUsesTheVenueMonthInsteadOfTheSaveMonth() async throws {
        let file = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().appendingPathComponent("fixtures/muse-readback.json")
        let response = try Data(contentsOf: file)
        StubTransport.reply = { _ in (200, [:], response) }
        let events = try await client().events()
        var event = try XCTUnwrap(events.first)
        let clock = ISO8601DateFormatter()
        let now = try XCTUnwrap(clock.date(from: "2026-12-12T09:00:00Z"))
        let date = event.suggestedAttendance(at: now)
        var memory = AttendanceRecord(eventID: event.id, attendedAt: date, cardEvent: event)
        memory.setDate(date, zone: event.timeZone)
        XCTAssertEqual(memory.localDate, "2026-11-15")
        XCTAssertEqual(MemoryChapter.months([memory], sample: false).first?.id, "2026-11")
        XCTAssertNil(event.startsAt)
        let live = try XCTUnwrap(clock.date(from: "2026-11-15T09:30:00Z"))
        XCTAssertEqual(event.suggestedAttendance(at: live), live)
        event.startsAt = live
        XCTAssertEqual(event.suggestedAttendance(at: now), live)
        event.startsAt = nil
        event.startDate = nil
        XCTAssertEqual(event.suggestedAttendance(at: now), now)
    }

    func testKualaLumpurPublicReplayKeepsSessionAndEventSeparate() async throws {
        let file = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().appendingPathComponent("fixtures/klcc.json")
        let data = try Data(contentsOf: file)
        StubTransport.reply = { _ in (200, [:], data) }
        let events = try await client().events()
        var event = try XCTUnwrap(events.first)
        XCTAssertEqual(event.id.uuidString.lowercased(), "13322306-4be4-470f-8317-c79e59a38888")
        XCTAssertEqual(event.timeZoneID, "Asia/Kuala_Lumpur")
        XCTAssertNil(event.startsAt)
        XCTAssertNil(event.bookingURL)
        XCTAssertEqual(SlabEdition.commissioned(for: event), .klcc)
        event.announcementURL = nil
        XCTAssertNil(SlabEdition.commissioned(for: event))
    }

    func testRegisteredSamplesNeverSupplyRemoteArtwork() async throws {
        let events = try await MockFlowTracerClient(anchor: .now).events()
        let plates = events.compactMap { SlabEdition.commissioned(for: $0) }
        XCTAssertEqual(plates, [.silver, .kit, .coffee, .monza])
        XCTAssertEqual(Set(plates.map(\.varnish)).count, 4)
        for var event in events {
            event.revision = 1
            XCTAssertNil(SlabEdition.commissioned(for: event))
        }
    }

    func testCanonicalFactsAndNullableFields() async throws {
        var row = record()
        row["booking_url"] = "https://example.invalid/official"
        row["activity_category"] = "driver_appearance"
        row["booking_status"] = "sold_out"
        row["coordinates"] = ["latitude": 3.14, "longitude": 101.7]
        let index = try page([row])
        StubTransport.reply = { request in
            XCTAssertEqual(request.url?.path, "/api/v1/events")
            return (200, [:], index)
        }
        let snapshot = try await client().snapshot(previous: nil)
        let event = try XCTUnwrap(snapshot.events.first)
        XCTAssertEqual(event.typeTitle, "车手见面会")
        XCTAssertEqual(event.bookingText, "已售罄")
        XCTAssertEqual(event.lifecycle, .scheduled)
        XCTAssertEqual(event.coordinates?.latitude, 3.14)
        XCTAssertNil(event.bookingURL)
        XCTAssertNil(event.verifiedAt)
        XCTAssertTrue(event.timeZoneID.isEmpty)
    }

    @MainActor func testLocalMonthCrossesYearBoundaryAndSeparatesDemo() async throws {
        var row = record()
        row["time_zone"] = "Asia/Kuala_Lumpur"
        let index = try page([row])
        StubTransport.reply = { _ in (200, [:], index) }
        let live = try await client().events()
        let sample = try await MockFlowTracerClient(anchor: .now).events()
        let instant = try XCTUnwrap(ISO8601DateFormatter().date(from: "2026-12-31T16:05:00Z"))
        let garage = Garage(editionData: Data())
        let event = try XCTUnwrap(live.first)
        garage.planned = [UUID()]
        garage.collectedPosters = [UUID()]
        garage.markAttended(event.id, at: instant, event: event)
        garage.markAttended(sample[0].id, at: instant, event: sample[0])
        var memory = try XCTUnwrap(garage.attendance?.first)
        XCTAssertEqual(memory.zoneID, "Asia/Kuala_Lumpur")
        XCTAssertEqual(memory.localDate, "2027-01-01")
        let serial = memory.issueID
        memory.note = "Midnight in the paddock"
        try garage.updateMemory(memory)
        let months = MemoryChapter.months(garage.attendance ?? [], sample: false)
        XCTAssertEqual(months.map(\.id), ["2027-01"])
        XCTAssertEqual(months.first?.records.map(\.issueID), [serial])
        XCTAssertEqual(months.first?.records.first?.note, memory.note)
        XCTAssertEqual(MemoryChapter.months(garage.attendance ?? [], sample: true).first?.records.count, 1)
        XCTAssertTrue(MemoryChapter.months([], sample: false).isEmpty)
    }

    @MainActor func testMemoryPhotoAndPersonalEditsSurviveReopeningWithoutPublicCache() async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let url = directory.appendingPathComponent("memory.store")
        let event = try await MockFlowTracerClient(anchor: .now).events()[0]
        let serial = UUID()
        let bytes = Data([0x01, 0x02, 0x03])
        do {
            let container = try ModelContainer(for: Garage.self, MemoryPhoto.self, configurations: ModelConfiguration(url: url, cloudKitDatabase: .none))
            let context = container.mainContext
            let garage = Garage(editionData: Data())
            context.insert(garage)
            let image = MemoryPhoto(jpeg: bytes)
            context.insert(image)
            var record = AttendanceRecord(eventID: event.id, attendedAt: .now, cardEvent: event, issueID: serial,
                                          city: "Shanghai", note: "Rain on the roof", photoID: image.id, artworkVersion: 1, renderVersion: 1)
            record.setDate(record.attendedAt, zone: event.timeZone)
            try garage.updateMemory(record)
            try context.save()
        }
        let reopened = try ModelContainer(for: Garage.self, MemoryPhoto.self, configurations: ModelConfiguration(url: url, cloudKitDatabase: .none))
        let context = reopened.mainContext
        let garage = try XCTUnwrap(context.fetch(FetchDescriptor<Garage>()).first)
        let record = try XCTUnwrap(garage.attendance?.first)
        XCTAssertEqual(record.cardEvent, event)
        XCTAssertEqual(record.issueID, serial)
        XCTAssertEqual(record.note, "Rain on the roof")
        XCTAssertEqual(try MemoryPhoto.find(record.photoID, in: context)?.jpeg, bytes)
        XCTAssertTrue(garage.planned.isEmpty && garage.editionData.isEmpty)
        XCTAssertTrue(MemoryChapter.months([record], sample: false).isEmpty)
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

    func testMuseRequiresVerifiedActiveEntry() async throws {
        var row = record()
        var provenance = source
        provenance["source_id"] = "muse-instagram-cloud"
        row["sources"] = [provenance]
        row["start_date"] = "2099-02-03"
        row["booking_channel"] = "https://example.invalid/announcement"
        row["booking_status"] = "open"
        let bytes = try page([row])
        StubTransport.reply = { _ in (200, [:], bytes) }
        let events = try await client().events()
        var event = try XCTUnwrap(events.first)
        XCTAssertNil(event.bookingURL)
        event.officialBooking = "https://example.invalid/entry"
        for state in ["open", "reopened", "waitlist"] {
            event.bookingStatus = state
            XCTAssertEqual(event.bookingURL?.absoluteString, event.officialBooking)
        }
        for state in ["unknown", "closed", "announced", "sold_out"] {
            event.bookingStatus = state
            XCTAssertNil(event.bookingURL)
        }
        event.bookingStatus = "open"
        for state in [EventLifecycle.cancelled, .postponed, .completed] {
            event.publishedLifecycle = state
            XCTAssertNil(event.bookingURL)
        }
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
        XCTAssertNotNil(event.lastObservedAt)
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
        let single = try JSONSerialization.data(withJSONObject: row)
        StubTransport.reply = { _ in (200, [:], single) }
        do { _ = try await api.event(id: id); XCTFail("Expected invalid civil date") } catch RadarError.invalidEvent {}
        let badPage = try page([row])
        StubTransport.reply = { _ in (200, [:], badPage) }
        let recovered = try await api.events()
        XCTAssertTrue(recovered.isEmpty)
    }

    func testTolerantPageAndChangeDecodingSkipsMalformedRowsAndAllowsEmptySources() async throws {
        let validID = UUID(uuidString: "A0000000-0000-4000-8000-000000000010")!
        let emptySourceID = UUID(uuidString: "A0000000-0000-4000-8000-000000000011")!
        let badDateID = UUID(uuidString: "A0000000-0000-4000-8000-000000000012")!
        let unknownLifecycleID = UUID(uuidString: "A0000000-0000-4000-8000-000000000013")!

        var validRow = record(revision: 1)
        validRow["id"] = validID.uuidString
        var badDateRow = record(revision: 1)
        badDateRow["id"] = badDateID.uuidString
        badDateRow["start_date"] = "2026-02-30"
        var badLifecycleRow = record(revision: 1)
        badLifecycleRow["id"] = unknownLifecycleID.uuidString
        badLifecycleRow["lifecycle"] = "archived_future_state"
        var emptySourceRow = record(revision: 1)
        emptySourceRow["id"] = emptySourceID.uuidString
        emptySourceRow["sources"] = []

        let mixed = try page([validRow, badDateRow, badLifecycleRow, emptySourceRow])
        StubTransport.reply = { _ in (200, [:], mixed) }
        let api = try client()
        let snapshot = try await api.snapshot(previous: nil)
        XCTAssertEqual(snapshot.events.map(\.id), [validID, emptySourceID])
        let noSourceEvent = try XCTUnwrap(snapshot.events.last)
        XCTAssertTrue(noSourceEvent.sources.isEmpty)
        XCTAssertTrue(noSourceEvent.requiresVerifiedBooking)

        var revisedValid = validRow
        revisedValid["revision"] = 2
        revisedValid["lifecycle"] = "postponed"
        let changePayload: [String: Any] = [
            "items": [
                ["seq": 2, "event": badLifecycleRow],
                ["seq": 3, "event": revisedValid]
            ],
            "next_seq": 3,
            "has_more": false
        ]
        let changeBytes = try JSONSerialization.data(withJSONObject: changePayload)
        StubTransport.reply = { _ in (200, [:], changeBytes) }
        let updated = try await api.incremental(previous: snapshot)
        XCTAssertEqual(updated.changeSequence, 3)
        XCTAssertEqual(updated.events.first(where: { $0.id == validID })?.lifecycle, .postponed)
    }

    func testDiscoverOrderingLifecycleDemotionAndDisplayFormatting() async throws {
        let now = try XCTUnwrap(ISO8601DateFormatter().date(from: "2026-05-01T00:00:00Z"))
        func makeEvent(_ suffix: String, lifecycle: EventLifecycle, startDate: String? = nil,
                       endDate: String? = nil, timeZone: String = "Asia/Shanghai") -> DropEvent {
            DropEvent(
                id: UUID(uuidString: "B0000000-0000-4000-8000-0000000000\(suffix)")!,
                title: "Event \(suffix)", team: .mercedes, category: .popup, location: "Shanghai",
                bookingStartTime: nil, bookingChannel: "", posterURL: "", accentHex: "00D2BE", summary: "",
                coverTitle: "Event \(suffix)", edition: "", timeZoneID: timeZone, announcedAt: nil,
                revision: 1, publishedLifecycle: lifecycle, startDate: startDate, endDate: endDate,
                attributions: []
            )
        }
        let cancelled = makeEvent("01", lifecycle: .cancelled, startDate: "2026-05-02")
        let completed = makeEvent("02", lifecycle: .completed, startDate: "2026-04-20", endDate: "2026-04-21")
        let postponed = makeEvent("03", lifecycle: .postponed, startDate: "2026-07-01")
        let dateless = makeEvent("04", lifecycle: .scheduled, startDate: nil, timeZone: "")
        let later = makeEvent("05", lifecycle: .scheduled, startDate: "2026-09-01")
        let sooner = makeEvent("06", lifecycle: .scheduled, startDate: "2026-06-01")

        let ordered = DropEvent.discoverOrdered([cancelled, completed, postponed, dateless, later, sooner], at: now)
        XCTAssertEqual(ordered.map(\.id), [sooner.id, later.id, dateless.id, postponed.id, completed.id, cancelled.id])
        XCTAssertEqual(DropEvent.discoverFeatured(from: ordered, at: now).map(\.id), [sooner.id, later.id])

        // Even with only 1 active event, completed/cancelled events must never occupy slot 2 of Featured.
        let oneActive = DropEvent.discoverOrdered([cancelled, completed, sooner], at: now)
        XCTAssertEqual(DropEvent.discoverFeatured(from: oneActive, at: now).map(\.id), [sooner.id])

        // Postponed caveat & no misleading GMT when time zone is unknown.
        let zh = Locale(identifier: "zh_Hans")
        XCTAssertEqual(postponed.formattedOccurrence(locale: zh), "原定 2026-07-01")
        XCTAssertEqual(dateless.formattedOccurrence(locale: zh), "举办时间待公布")
        XCTAssertFalse(dateless.formattedTimestamp(now, locale: zh, fallbackZone: TimeZone(secondsFromGMT: 8 * 3600)!).contains("GMT"))
        XCTAssertTrue(sooner.formattedTimestamp(now, locale: zh).contains("Asia/Shanghai"))
    }

    @MainActor
    func testCacheResetOnSequenceAndRevisionRegressionAndUnpublishedMarker() async throws {
        let container = try ModelContainer(for: Garage.self, configurations: ModelConfiguration(isStoredInMemoryOnly: true))
        let context = container.mainContext
        let api = try client("https://reset-test.invalid/api/")
        let store = PaddockStore()

        // 1. Seed initial rev 4 + changeSequence = 50.
        let rev4 = try page([record(revision: 4)])
        StubTransport.reply = { _ in (200, ["ETag": "v4"], rev4) }
        await store.refresh(in: context, from: api)
        XCTAssertEqual(store.events.first?.revision, 4)

        let advance50 = try delta(record(revision: 5), seq: 50)
        StubTransport.reply = { _ in (200, [:], advance50) }
        await store.refresh(in: context, from: api, incremental: true)
        XCTAssertEqual(store.events.first?.revision, 5)

        // 2. Server DB resets: /v1/events/changes reports head_seq 2 < 50 and /v1/events serves rev 1.
        let regressedChanges = Data(#"{"items":[],"next_seq":2,"has_more":false,"head_seq":2}"#.utf8)
        let rev1 = try page([record(revision: 1)])
        StubTransport.reply = { request in
            if request.url?.path.hasSuffix("/changes") == true {
                return (200, [:], regressedChanges)
            }
            return (200, ["ETag": "v1-reset"], rev1)
        }
        await store.refresh(in: context, from: api, incremental: true)
        XCTAssertEqual(store.events.first?.revision, 1)

        // 3. Full read revision regression (rev 3 -> rev 1) also resets cache cleanly.
        let rev3 = try page([record(revision: 3)])
        StubTransport.reply = { _ in (200, ["ETag": "v3"], rev3) }
        await store.refresh(in: context, from: api)
        XCTAssertEqual(store.events.first?.revision, 3)

        var bookableRev1 = record(revision: 1)
        bookableRev1["start_date"] = "2099-06-01"
        bookableRev1["booking_url"] = "https://example.invalid/tickets"
        bookableRev1["booking_status"] = "open"
        let bookableRev1Page = try page([bookableRev1])
        StubTransport.reply = { _ in (200, ["ETag": "v1-again"], bookableRev1Page) }
        await store.refresh(in: context, from: api)
        XCTAssertEqual(store.events.first?.revision, 1)
        XCTAssertNotNil(store.events.first?.bookingURL)

        // 4. Retained event that disappears from full read is marked unpublished and suppresses booking CTA.
        store.garage?.planned = [id]
        try context.save()
        let empty = try page([])
        StubTransport.reply = { _ in (200, [:], empty) }
        await store.refresh(in: context, from: api)
        XCTAssertTrue(store.events.isEmpty)
        let archived = try XCTUnwrap(store.savedEvents.first)
        XCTAssertTrue(archived.isUnpublished)
        XCTAssertNil(archived.bookingURL)

        // 5. Cold-start timeout & cannotConnectToHost classify as offline.
        XCTAssertTrue(PaddockStore.isOfflineError(URLError(.timedOut)))
        XCTAssertTrue(PaddockStore.isOfflineError(URLError(.cannotConnectToHost)))
        XCTAssertFalse(PaddockStore.isOfflineError(RadarError.http(500)))
    }

    func testMultiPlatformSourceLabelsAndUniversalSocialBookingGate() async throws {
        let now = Date(timeIntervalSince1970: 1_796_000_000)
        let cases: [(String, String, String, Bool)] = [
            ("muse-instagram-cloud", "https://www.instagram.com/p/ABC123/", "Instagram", true),
            ("muse-xiaohongshu-cloud", "https://www.xiaohongshu.com/explore/0123456789abcdef01234567", "小红书", true),
            ("muse-douyin-cloud", "https://www.douyin.com/video/7123456789012345678", "抖音", true),
            ("muse-threads-cloud", "https://www.threads.com/@f1/post/XYZ789", "Threads", true),
            ("muse-official-cloud", "https://www.mclaren.com/racing/events/", "官方公告 · mclaren.com", false),
            ("f1-exhibition", "https://f1exhibition.com/london/", "f1exhibition.com", false)
        ]
        for (sourceID, rawURL, expectedLabel, expectedSocial) in cases {
            let url = try XCTUnwrap(URL(string: rawURL))
            let src = EventSource(sourceID: sourceID, sourceURL: url, observedAt: now)
            XCTAssertEqual(src.displayLabel, expectedLabel)
            XCTAssertEqual(src.isSocialFeed, expectedSocial)

            if expectedSocial {
                var row = record()
                row["start_date"] = "2099-03-01"
                row["booking_channel"] = "https://example.invalid/unverified"
                row["booking_status"] = "open"
                row["sources"] = [["source_id": sourceID, "source_url": rawURL, "observed_at": "2026-12-01T06:01:23Z"]]
                let bytes = try page([row])
                StubTransport.reply = { _ in (200, [:], bytes) }
                let decoded = try await client().events()
                var event = try XCTUnwrap(decoded.first)
                XCTAssertNil(event.bookingURL, "Social source \(sourceID) must not fall back to booking_channel")
                event.officialBooking = "https://official.example.invalid/tickets"
                XCTAssertEqual(event.bookingURL?.absoluteString, "https://official.example.invalid/tickets")
                event.bookingStatus = "unknown"
                XCTAssertNil(event.bookingURL)
                event.bookingStatus = "reopened"
                XCTAssertEqual(event.bookingURL?.absoluteString, "https://official.example.invalid/tickets")
                event.publishedLifecycle = .postponed
                XCTAssertNil(event.bookingURL)
            }
        }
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
        try reader.removeAttendance(id)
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

    @MainActor
    func testSevenPointLiveConsumerLifecycleRevisionsWithdrawalAndRecovery() async throws {
        let container = try ModelContainer(for: Garage.self, configurations: ModelConfiguration(isStoredInMemoryOnly: true))
        let context = container.mainContext
        let api = try client("https://seven-point.invalid/api/")
        let store = PaddockStore()

        // 6. Empty server response stays accurately empty with zero silent mock fallback.
        let empty = try page([])
        StubTransport.reply = { _ in (200, ["ETag": "e0"], empty) }
        await store.refresh(in: context, from: api)
        XCTAssertTrue(store.events.isEmpty)
        XCTAssertFalse(store.events.contains(where: \.isSample))

        // 1. Newly published activity appears automatically via /v1/events/changes + canonical reconcile.
        var rev1 = record(revision: 1, lifecycle: "scheduled")
        rev1["start_date"] = "2099-07-10"
        rev1["venue"] = "Original Hall"
        rev1["booking_status"] = "open"
        rev1["booking_url"] = "https://official.example.invalid/book-v1"
        rev1["drivers"] = ["Lewis Hamilton"]
        let rev1Page = try page([rev1])
        let rev1Item: [String: Any] = ["seq": 1, "notification_type": "event_created", "event": rev1]
        let rev1Payload: [String: Any] = ["items": [rev1Item], "next_seq": 1, "head_seq": 1, "has_more": false]
        let rev1Change = try JSONSerialization.data(withJSONObject: rev1Payload)
        StubTransport.reply = { request in
            if request.url?.path.hasSuffix("/changes") == true { return (200, [:], rev1Change) }
            return (200, ["ETag": "e1"], rev1Page)
        }
        await store.refresh(in: context, from: api, incremental: true)
        XCTAssertEqual(store.events.count, 1)
        let first = try XCTUnwrap(store.events.first)
        XCTAssertEqual(first.venue, "Original Hall")
        XCTAssertEqual(first.bookingURL?.absoluteString, "https://official.example.invalid/book-v1")
        XCTAssertEqual(first.drivers, ["Lewis Hamilton"])

        // 2 & 4 & 5. Revision 2 updates schedule/venue/booking/drivers without duplicating; unknown notification_type tolerated.
        var rev2 = rev1
        rev2["revision"] = 2
        rev2["start_date"] = "2099-07-12"
        rev2["venue"] = "Updated Pavilion"
        rev2["booking_status"] = "reopened"
        rev2["booking_url"] = "https://official.example.invalid/book-v2"
        rev2["drivers"] = ["Lewis Hamilton", "Charles Leclerc"]
        let rev2Item: [String: Any] = ["seq": 2, "notification_type": "future_custom_signal", "event": rev2]
        let rev2Payload: [String: Any] = ["items": [rev2Item], "next_seq": 2, "head_seq": 2, "has_more": false]
        let rev2Change = try JSONSerialization.data(withJSONObject: rev2Payload)
        StubTransport.reply = { _ in (200, [:], rev2Change) }
        await store.refresh(in: context, from: api, incremental: true)
        XCTAssertEqual(store.events.count, 1)
        let second = try XCTUnwrap(store.events.first)
        XCTAssertEqual(second.revision, 2)
        XCTAssertEqual(second.startDate, "2099-07-12")
        XCTAssertEqual(second.venue, "Updated Pavilion")
        XCTAssertEqual(second.bookingStatus, "reopened")
        XCTAssertEqual(second.bookingURL?.absoluteString, "https://official.example.invalid/book-v2")
        XCTAssertEqual(second.drivers, ["Lewis Hamilton", "Charles Leclerc"])

        // 3. Cancelled revision CANNOT retain an active booking URL even if booking_url/open remained set.
        var rev3 = rev2
        rev3["revision"] = 3
        rev3["lifecycle"] = "cancelled"
        let rev3Item: [String: Any] = ["seq": 3, "notification_type": "event_cancelled", "event": rev3]
        let rev3Payload: [String: Any] = ["items": [rev3Item], "next_seq": 3, "head_seq": 3, "has_more": false]
        let rev3Change = try JSONSerialization.data(withJSONObject: rev3Payload)
        StubTransport.reply = { _ in (200, [:], rev3Change) }
        await store.refresh(in: context, from: api, incremental: true)
        XCTAssertEqual(store.events.count, 1)
        let third = try XCTUnwrap(store.events.first)
        XCTAssertEqual(third.lifecycle, .cancelled)
        XCTAssertNil(third.bookingURL)

        // 7. Offline persistence & recovery via SwiftData cache.
        let offlineStore = PaddockStore()
        StubTransport.reply = { _ in throw URLError(.timedOut) }
        await offlineStore.refresh(in: context, from: api)
        XCTAssertTrue(offlineStore.offline)
        XCTAssertNotNil(offlineStore.errorMessage)
        XCTAssertEqual(offlineStore.events.first?.revision, 3)

        // 5. event_withdrawn immediately reconciles canonical membership and marks retained item unpublished.
        offlineStore.garage?.planned = [id]
        try context.save()
        let withdrawnItem: [String: Any] = ["seq": 4, "notification_type": "event_withdrawn", "event": rev3]
        let withdrawnPayload: [String: Any] = ["items": [withdrawnItem], "next_seq": 4, "head_seq": 4, "has_more": false]
        let withdrawnChange = try JSONSerialization.data(withJSONObject: withdrawnPayload)
        StubTransport.reply = { request in
            if request.url?.path.hasSuffix("/changes") == true { return (200, [:], withdrawnChange) }
            return (200, ["ETag": "e-empty"], empty)
        }
        await offlineStore.refresh(in: context, from: api, incremental: true)
        XCTAssertFalse(offlineStore.offline)
        XCTAssertNil(offlineStore.errorMessage)
        XCTAssertTrue(offlineStore.events.isEmpty)
        let archived = try XCTUnwrap(offlineStore.savedEvents.first)
        XCTAssertTrue(archived.isUnpublished)
        XCTAssertNil(archived.bookingURL)
    }

    func testIntelligenceAlertPlannerHighSignalAndDeduplication() async throws {
        let now = try XCTUnwrap(ISO8601DateFormatter().date(from: "2026-12-16T00:00:00Z"))
        let officialSource = EventSource(
            sourceID: "paddock-official-web-radar",
            sourceURL: try XCTUnwrap(URL(string: "https://www.formula1.com/en/latest")),
            observedAt: now
        )
        let socialSource = EventSource(
            sourceID: "muse-instagram-cloud",
            sourceURL: try XCTUnwrap(URL(string: "https://www.instagram.com/p/ABC123/")),
            observedAt: now
        )

        func liveEvent(
            id: UUID,
            revision: Int = 1,
            lifecycle: EventLifecycle = .scheduled,
            startDate: String? = "2027-02-08",
            venue: String? = "Silverstone",
            bookingStatus: String? = "announced",
            bookingURL: String? = nil,
            sources: [EventSource] = [officialSource]
        ) -> DropEvent {
            DropEvent(
                id: id, title: "Williams 2027 Launch", team: .williams, category: .popup,
                location: "London", bookingStartTime: nil, bookingChannel: "", posterURL: "",
                accentHex: "005AFF", summary: "", coverTitle: "Williams", edition: "",
                timeZoneID: "Europe/London", announcedAt: now, revision: revision,
                publishedLifecycle: lifecycle, startDate: startDate, endDate: startDate,
                attributions: sources, venue: venue, officialBooking: bookingURL,
                bookingStatus: bookingStatus
            )
        }

        let id1 = UUID(uuidString: "C0000000-0000-4000-8000-000000000001")!
        let id2 = UUID(uuidString: "C0000000-0000-4000-8000-000000000002")!
        let id3 = UUID(uuidString: "C0000000-0000-4000-8000-000000000003")!
        let sample = try await MockFlowTracerClient(anchor: now).events()[0]

        // 1. New official upcoming event alerts; sample, cancelled, and unverified social events do NOT alert.
        let v1 = liveEvent(id: id1)
        let cancelledNew = liveEvent(id: id2, lifecycle: .cancelled)
        let unverifiedSocialNew = liveEvent(id: id3, sources: [socialSource])
        let firstBatch = IntelligenceAlertPlanner.plan(
            previous: [],
            current: [v1, cancelledNew, unverifiedSocialNew, sample],
            plannedIDs: [],
            now: now
        )
        XCTAssertEqual(firstBatch.map(\.kind), [.newEvent])
        XCTAssertEqual(firstBatch.first?.eventID, id1)

        // 2. Repeat poll with same revision or deliveredKeys produces ZERO duplicates.
        let repeatSame = IntelligenceAlertPlanner.plan(
            previous: [v1], current: [v1], plannedIDs: [id1], now: now
        )
        XCTAssertTrue(repeatSame.isEmpty)
        let repeatDelivered = IntelligenceAlertPlanner.plan(
            previous: [], current: [v1], plannedIDs: [], deliveredKeys: Set(firstBatch.map(\.alertKey)), now: now
        )
        XCTAssertTrue(repeatDelivered.isEmpty)

        // 3. Booking opened (with valid HTTPS bookingURL) + schedule revised on planned event.
        let v2 = liveEvent(
            id: id1, revision: 2, startDate: "2027-02-10", venue: "O2 Arena",
            bookingStatus: "open", bookingURL: "https://tickets.formula1.com/launch"
        )
        let rev2Alerts = IntelligenceAlertPlanner.plan(
            previous: [v1], current: [v2], plannedIDs: [id1], now: now
        )
        XCTAssertEqual(Set(rev2Alerts.map(\.kind)), Set([.bookingOpened, .scheduleChanged]))

        // 4. Postponed on planned event emits .eventPostponed and NOT .bookingOpened.
        let v3 = liveEvent(
            id: id1, revision: 3, lifecycle: .postponed, startDate: "2027-02-10",
            bookingStatus: "open", bookingURL: "https://tickets.formula1.com/launch"
        )
        let rev3Alerts = IntelligenceAlertPlanner.plan(
            previous: [v2], current: [v3], plannedIDs: [id1], now: now
        )
        XCTAssertEqual(rev3Alerts.map(\.kind), [.eventPostponed])

        // 5. Cancelled on planned event emits ONLY .eventCancelled (never .bookingOpened).
        let v4 = liveEvent(
            id: id1, revision: 4, lifecycle: .cancelled,
            bookingStatus: "open", bookingURL: "https://tickets.formula1.com/launch"
        )
        let rev4Alerts = IntelligenceAlertPlanner.plan(
            previous: [v3], current: [v4], plannedIDs: [id1], now: now
        )
        XCTAssertEqual(rev4Alerts.map(\.kind), [.eventCancelled])

        // 6. Unplanned event cancellation does not spam alerts.
        let unplannedCancel = IntelligenceAlertPlanner.plan(
            previous: [v3], current: [v4], plannedIDs: [], now: now
        )
        XCTAssertTrue(unplannedCancel.isEmpty)
    }
}
