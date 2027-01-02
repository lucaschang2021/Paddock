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
    func testInvalidationIsOnlyAPositiveCanonicalSequence() {
        XCTAssertEqual(RadarHint.sequence("data: 42"), 42)
        for invalid in ["data: 0", "data: 042", "data: -1", "data: 1.0", "data: 1 ",
                        ": keepalive", "data: 999999999999999999999", "event: cancelled"] {
            XCTAssertNil(RadarHint.sequence(invalid))
        }
        XCTAssertEqual(RadarHint.backoff(1), 2)
        XCTAssertEqual(RadarHint.backoff(60), 60)
    }

    func testLiveStreamSuppressesOnlyRedundantReadsAndRequiresACurrentCursor() {
        var hint = RadarHint()
        let t = Date(timeIntervalSince1970: 1_800_000_000)
        hint.received(": connected", readerKey: "A", now: t)
        hint.received("data: oops", readerKey: "A", now: t)
        XCTAssertFalse(hint.covers("A", through: 0, lastIndex: t, now: t))
        hint.received(": keepalive", readerKey: "A", now: t)
        XCTAssertTrue(hint.covers("A", through: nil, lastIndex: t, now: t.addingTimeInterval(12)))
        hint.received("data: 2", readerKey: "A", now: t)
        hint.received(": keepalive", readerKey: "A", now: t)
        XCTAssertFalse(hint.covers("A", through: 1, lastIndex: t, now: t))
        XCTAssertTrue(hint.covers("A", through: 2, lastIndex: t, now: t))
        XCTAssertFalse(hint.covers("B", through: 3, lastIndex: t, now: t))
        XCTAssertFalse(hint.covers("A", through: 2, lastIndex: t, now: t.addingTimeInterval(27)))
        XCTAssertFalse(hint.covers("A", through: 2, lastIndex: t.addingTimeInterval(-1800), now: t))
        XCTAssertFalse(hint.covers("A", through: 2, lastIndex: nil, now: t))
        XCTAssertFalse(hint.covers("A", through: 2, lastIndex: t, now: t.addingTimeInterval(-1)))
    }

    func testHalfHourOfHealthyPulsesNeedsOneRepairReadOnly() {
        var hint = RadarHint()
        let t = Date(timeIntervalSince1970: 1_800_000_000)
        var reads: [Int] = []
        for second in 0...1800 {
            let now = t.addingTimeInterval(Double(second))
            if second % 12 == 0 { hint.received(": keepalive", readerKey: "A", now: now) }
            if second % 10 == 0 && !hint.covers("A", through: 0, lastIndex: t, now: now) {
                reads.append(second)
            }
        }
        XCTAssertEqual(reads, [1800])
    }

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

    func testColdStartSkipsHistoryButKeepsChangesCommittedDuringPagination() async throws {
        let api = try client()
        let first = try page([record()], next: "page-two")
        let second = try page([])
        let revision = try delta(record(revision: 2, lifecycle: "cancelled"), seq: 50001)
        var requests = 0
        StubTransport.reply = { request in
            requests += 1
            let query = URLComponents(url: request.url!, resolvingAgainstBaseURL: false)?.queryItems
            if request.url?.path.hasSuffix("/changes") == true {
                XCTAssertEqual(query?.first(where: { $0.name == "since_seq" })?.value, "50000")
                return (200, [:], revision)
            }
            let later = query?.contains(where: { $0.name == "cursor" }) == true
            return (200, ["X-Paddock-Live": "events-v1", "X-Paddock-Base-Seq": later ? "50001" : "50000"],
                    later ? second : first)
        }
        defer { StubTransport.reply = nil }
        let loaded = try await api.snapshot(previous: nil)
        XCTAssertEqual(loaded.changeSequence, 50000)
        let caughtUp = try await api.incremental(previous: loaded)
        XCTAssertEqual(requests, 3)
        XCTAssertEqual(caughtUp.changeSequence, 50001)
        XCTAssertEqual(caughtUp.events.first?.lifecycle, .cancelled)
    }

    func testOnlyCompleteInitialReadFromCapableServiceCanSeedCursor() async throws {
        let api = try client()
        let empty = try page([])
        let interrupted = try page([], next: "next")
        defer { StubTransport.reply = nil }
        for raw in ["-1", "077", "1.5", "+3", "18446744073709551616", ""] {
            StubTransport.reply = { _ in
                (200, ["X-Paddock-Live": "events-v1", "X-Paddock-Base-Seq": raw], empty)
            }
            let invalid = try await api.snapshot(previous: nil)
            XCTAssertNil(invalid.changeSequence)
        }
        StubTransport.reply = { _ in (200, ["X-Paddock-Base-Seq": "100"], empty) }
        var existing = try await api.snapshot(previous: nil)
        XCTAssertNil(existing.changeSequence)
        existing.changeSequence = 7
        let fields = ["X-Paddock-Live": "events-v1", "X-Paddock-Base-Seq": "200"]
        StubTransport.reply = { _ in (200, fields, empty) }
        let reloaded = try await api.snapshot(previous: existing)
        XCTAssertEqual(reloaded.changeSequence, 7)
        StubTransport.reply = { request in
            if request.url?.query?.contains("cursor=") == true { return (403, [:], Data()) }
            return (200, fields, interrupted)
        }
        do {
            _ = try await api.snapshot(previous: nil)
            XCTFail("Partial pages must not yield an initial sequence")
        } catch RadarError.http(403) {}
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

    func testWithdrawalRetriesStaleIndexBeforeRetiringBookingAndProof() async throws {
        let index = try page([record()])
        let removed = try JSONSerialization.data(withJSONObject: [
            "items": [], "next_seq": 45, "head_seq": 46, "has_more": true,
            "removed_event_ids": [id.uuidString]
        ] as [String: Any])
        let api = try client()
        StubTransport.reply = { _ in (200, ["ETag": "prior"], index) }
        var prior = try await api.snapshot(previous: nil)
        prior.changeSequence = 42
        let event = try XCTUnwrap(prior.events.first)
        XCTAssertTrue(event.canPreviewSlab)
        XCTAssertTrue(event.isCurrent(in: Set(prior.events.map(\.id))))
        var checks = 0
        let empty = try page([])
        StubTransport.reply = { request in
            if request.url?.path.hasSuffix("/changes") == true {
                XCTAssertTrue(request.url?.query?.contains("since_seq=42") == true)
                return (200, [:], removed)
            }
            checks += 1
            if checks % 2 == 1 {
                XCTAssertEqual(request.value(forHTTPHeaderField: "If-None-Match"), "prior")
                return (304, [:], Data())
            }
            XCTAssertNil(request.value(forHTTPHeaderField: "If-None-Match"))
            return (200, [:], checks < 4 ? index : empty)
        }
        do {
            _ = try await api.incremental(previous: prior)
            XCTFail("A stale listing must not acknowledge withdrawal")
        } catch let pending as HTTPFlowTracerClient.PendingWithdrawal {
            XCTAssertEqual(pending.ids, [id])
            guard case RadarError.invalidResponse = pending.cause else {
                return XCTFail("The index error must be preserved")
            }
        }
        XCTAssertEqual(prior.changeSequence, 42)
        var result = try await api.incremental(previous: prior)
        result.saved.append(event)
        XCTAssertEqual(result.changeSequence, 45)
        XCTAssertEqual(checks, 4)
        XCTAssertTrue(result.events.isEmpty)
        XCTAssertFalse(event.isCurrent(in: Set(result.events.map(\.id))))
        XCTAssertTrue(try PublishedSlab.read(editionData: JSONEncoder().encode(result),
                                             source: api.endpoint.cacheKey).isEmpty)
    }

    func testContradictoryWithdrawalCannotHideAPublicRevision() async throws {
        let api = try client()
        let initial = try page([record()])
        StubTransport.reply = { _ in (200, [:], initial) }
        let previous = try await api.snapshot(previous: nil)
        let broken = try JSONSerialization.data(withJSONObject: [
            "items": [["seq": 3, "event": record()]], "next_seq": 4, "head_seq": 4,
            "has_more": false, "removed_event_ids": [id.uuidString]
        ] as [String: Any])
        StubTransport.reply = { _ in (200, [:], broken) }
        do {
            _ = try await api.incremental(previous: previous)
            XCTFail("Cannot remove and publish one ID in one canonical change page")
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

    func testStaleConditionalPageCannotSwallowNewIdentity() async throws {
        let empty = try page([])
        let change = try delta(record(revision: 2), seq: 14)
        let fresh = try page([record(revision: 2)])
        let api = try client()
        StubTransport.reply = { _ in (200, ["ETag": "empty"], empty) }
        let previous = try await api.snapshot(previous: nil)
        var reads = 0
        StubTransport.reply = { request in
            if request.url?.path.hasSuffix("/changes") == true { return (200, [:], change) }
            reads += 1
            if reads == 1 {
                XCTAssertEqual(request.value(forHTTPHeaderField: "If-None-Match"), "empty")
                return (304, [:], Data())
            }
            XCTAssertNil(request.value(forHTTPHeaderField: "If-None-Match"))
            return (200, [:], fresh)
        }
        let snapshot = try await api.incremental(previous: previous)
        XCTAssertEqual(reads, 2)
        XCTAssertEqual(snapshot.events.first?.revision, 2)
        XCTAssertEqual(snapshot.changeSequence, 14)
    }

    func testStaleRevisionPreservesCursorAndAllowsRecovery() async throws {
        let empty = try page([])
        let change = try delta(record(revision: 3, lifecycle: "cancelled"), seq: 18)
        let old = try page([record(revision: 2)])
        let fresh = try page([record(revision: 3, lifecycle: "cancelled")])
        let api = try client()
        StubTransport.reply = { _ in (200, [:], empty) }
        var previous = try await api.snapshot(previous: nil)
        previous.changeSequence = 16
        var reads = 0
        StubTransport.reply = { request in
            if request.url?.path.hasSuffix("/changes") == true {
                XCTAssertTrue(request.url?.query?.contains("since_seq=16") == true)
                return (200, [:], change)
            }
            reads += 1
            return (200, [:], reads <= 2 ? old : fresh)
        }
        do {
            _ = try await api.incremental(previous: previous)
            XCTFail("Must not accept an outdated index")
        } catch RadarError.invalidResponse {}
        XCTAssertEqual(reads, 2)
        XCTAssertEqual(previous.changeSequence, 16)
        let recovered = try await api.incremental(previous: previous)
        XCTAssertEqual(recovered.changeSequence, 18)
        XCTAssertEqual(recovered.events.first?.lifecycle, .cancelled)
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

    func testOfficialEntryNoteExplainsFreeAdmissionWithoutCreatingABooking() async throws {
        var row = record()
        row["start_date"] = "2099-02-18"
        row["end_date"] = "2099-02-20"
        row["time_zone"] = "Europe/Rome"
        row["official_announcement_url"] = source["source_url"]
        row["last_verified_at"] = "2026-12-01T06:03:00Z"
        row["booking_status"] = "unknown"
        row["summary"] = "  官方公布免费入场。预约方式待确认。  "
        let payload = try page([row])
        StubTransport.reply = { _ in (200, [:], payload) }
        let items = try await client().events()
        var event = try XCTUnwrap(items.first)
        XCTAssertEqual(event.verifiedParticipationNote, "官方公布免费入场。预约方式待确认。")
        XCTAssertEqual(event.bookingText, "预约状态待公布")
        XCTAssertNil(event.bookingURL)
        XCTAssertFalse(event.canRecordAttendance(at: Date(timeIntervalSince1970: 1_800_000_000)))
        event.publishedLifecycle = .cancelled
        XCTAssertNil(event.verifiedParticipationNote)
        event.publishedLifecycle = .scheduled
        event.bookingStatus = "closed"
        XCTAssertNil(event.verifiedParticipationNote)
        event.bookingStatus = "unknown"
        event.announcementURL = URL(string: "https://example.invalid/unrelated")
        XCTAssertNil(event.verifiedParticipationNote)
        event.announcementURL = event.sources.first?.sourceURL
        event.verifiedAt = nil
        XCTAssertNil(event.verifiedParticipationNote)
    }

    func testEntryNoteKeepsLongCopyAndLinksOffTheDiscoveryCard() async throws {
        for note in ["", "访问 https://example.invalid", "WWW.example.invalid",
                     "第一段\n第二段", String(repeating: "场", count: 97)] {
            var row = record()
            row["start_date"] = "2099-02-18"
            row["official_announcement_url"] = source["source_url"]
            row["last_verified_at"] = "2026-12-01T06:03:00Z"
            row["summary"] = note
            let payload = try page([row])
            StubTransport.reply = { _ in (200, [:], payload) }
            let items = try await client().events()
            let event = try XCTUnwrap(items.first)
            XCTAssertNil(event.verifiedParticipationNote)
            XCTAssertNil(event.bookingURL)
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

    func testKnownUntilDateReadsListAndDetailWithoutInventingAnOpeningDay() async throws {
        var row = record()
        row.removeValue(forKey: "start_date")
        row["known_until_date"] = "2027-01-03"
        row["time_zone"] = "Asia/Singapore"
        row["venue"] = "Jewel Changi Airport, B1 Atrium"
        let listing = try page([row])
        let detail = try JSONSerialization.data(withJSONObject: row)
        StubTransport.reply = { request in
            (200, [:], request.url?.lastPathComponent == "events" ? listing : detail)
        }
        let api = try client()
        let rows = try await api.events()
        let event = try XCTUnwrap(rows.first)
        let readback = try await api.event(id: event.id)
        XCTAssertEqual(event, readback)
        XCTAssertEqual(event.knownUntilDate, "2027-01-03")
        XCTAssertEqual(event.venue, "Jewel Changi Airport, B1 Atrium")
        XCTAssertNil(event.startDate)
        XCTAssertNil(event.endDate)
        XCTAssertNil(event.startsAt)
        XCTAssertNil(event.endsAt)
        XCTAssertNil(event.upcomingBookingTime)
        XCTAssertNil(event.bookingURL)
        let saved = try JSONEncoder().encode(event)
        XCTAssertEqual(try JSONDecoder().decode(DropEvent.self, from: saved), event)
        let cutoff = try XCTUnwrap(ISO8601DateFormatter().date(from: "2027-01-03T16:00:00Z"))
        XCTAssertEqual(event.keepsakeUnlockDate, cutoff)
        XCTAssertFalse(event.hasFinished(at: cutoff.addingTimeInterval(-1)))
        XCTAssertFalse(event.canRecordAttendance(at: cutoff.addingTimeInterval(-1)))
        XCTAssertTrue(event.hasFinished(at: cutoff))
        XCTAssertTrue(event.canRecordAttendance(at: cutoff))
        let suggestion = event.suggestedAttendance(at: cutoff.addingTimeInterval(86400))
        XCTAssertLessThan(suggestion, cutoff)
        XCTAssertGreaterThanOrEqual(suggestion, cutoff.addingTimeInterval(-86400))
        var revised = event
        revised.knownUntilDate = "2027-01-04"
        XCTAssertTrue(PlanBaseline(event).differs(from: revised))
        XCTAssertFalse(revised.canRecordAttendance(at: cutoff))
        revised.publishedLifecycle = .cancelled
        XCTAssertFalse(revised.canRecordAttendance(at: cutoff.addingTimeInterval(172800)))
    }

    func testKnownUntilDateRejectsInvalidOrAmbiguousDatesAndPreservesOlderRecords() async throws {
        let api = try client()
        var bare = record()
        bare.removeValue(forKey: "start_date")
        bare["time_zone"] = "Asia/Singapore"
        var limit = bare
        limit["known_until_date"] = "2028-02-29"
        var ranged = bare
        ranged["start_date"] = "2028-02-27"
        ranged["end_date"] = "2028-02-29"
        var malformed = ["2027-02-29", "2028-13-01", "2028-01-32", "0000-01-01",
                         "2028-2-03", "2028-+1-03", "2028-01-03T00:00:00Z"].map { bad -> [String: Any] in
            var row = bare
            row["known_until_date"] = bad
            return row
        }
        malformed.append(bare.merging(["end_date": "2028-02-29"]) { _, new in new })
        for (field, value) in [("start_date", "2028-01-01"), ("end_date", "2028-02-29"),
                               ("starts_at", "2028-02-01T00:00:00Z")] {
            var row = limit
            row[field] = value
            malformed.append(row)
        }
        for row in malformed {
            let bytes = try page([row])
            StubTransport.reply = { _ in (200, [:], bytes) }
            do { _ = try await api.events(); XCTFail("Invalid civil date accepted") }
            catch RadarError.invalidEvent {}
        }
        for row in [bare, limit, ranged] {
            let bytes = try page([row])
            StubTransport.reply = { _ in (200, [:], bytes) }
            let results = try await api.events()
            let event = try XCTUnwrap(results.first)
            XCTAssertEqual(event.startDate, row["start_date"] as? String)
            XCTAssertEqual(event.endDate, row["end_date"] as? String)
            XCTAssertEqual(event.knownUntilDate, row["known_until_date"] as? String)
        }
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
        for feed in ["instagram", "official", "xiaohongshu", "douyin", "threads"] {
            var row = record()
            var provenance = source
            provenance["source_id"] = "muse-\(feed)-cloud"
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
    }

    func testMappingPreservesPrecisionProvenanceAndSeparatesChannelFromEntry() async throws {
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
        XCTAssertEqual(event.bookingChannel, row["booking_channel"] as? String)
        XCTAssertNil(event.bookingURL)
        row["start_date"] = "2099-02-03"
        row["booking_url"] = "https://example.invalid/verified"
        for status in ["unknown", "announced", "closed", "open", "waitlist", "reopened"] {
            row["booking_status"] = status
            let bytes = try page([row])
            StubTransport.reply = { _ in (200, [:], bytes) }
            let updated = try await client().events()
            let entry = try XCTUnwrap(updated.first)
            XCTAssertEqual(entry.bookingURL?.absoluteString,
                           ["open", "waitlist", "reopened"].contains(status) ? "https://example.invalid/verified" : nil)
            if status == "announced" {
                XCTAssertEqual(entry.bookingText, "预约尚未开放")
                var withdrawn = entry
                withdrawn.publishedLifecycle = .postponed
                XCTAssertEqual(withdrawn.bookingText, "预约状态待公布")
                XCTAssertNil(withdrawn.bookingURL)
                withdrawn.publishedLifecycle = .cancelled
                XCTAssertEqual(withdrawn.bookingText, "预约已关闭")
                XCTAssertNil(withdrawn.bookingURL)
            }
        }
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

    func testForegroundCadenceAndQuietBackoff() {
        var cadence = RadarRefreshCadence()
        XCTAssertEqual(cadence.interval(conservingPower: false, hasError: false), 10)
        for expected in [20, 40, 80, 160, 300, 300] {
            cadence.record(changed: false, failed: false)
            XCTAssertEqual(cadence.seconds, expected)
        }
        cadence.record(changed: true, failed: false)
        XCTAssertEqual(cadence.seconds, 10)
        XCTAssertEqual(cadence.interval(conservingPower: true, hasError: false), 300)
        XCTAssertEqual(cadence.interval(conservingPower: false, hasError: true), 300)
        cadence.record(changed: true, failed: true)
        XCTAssertEqual(cadence.seconds, 300)
    }

    func testRetryDateSupportsServerClockAndSeconds() {
        let now = Date(timeIntervalSince1970: 120)
        let expected = Date(timeIntervalSince1970: 3600)
        XCTAssertEqual(RadarRefreshCadence.retryDate("3480", now: now), expected)
        XCTAssertEqual(RadarRefreshCadence.retryDate("Thu, 01 Jan 1970 01:00:00 GMT", now: now), expected)
        XCTAssertNil(RadarRefreshCadence.retryDate("-1", now: now))
        XCTAssertNil(RadarRefreshCadence.retryDate("invalid", now: now))
    }

    @MainActor
    func testCooldownSpansListDetailAndForegroundRefreshWithoutLosingCache() async throws {
        let config = ModelConfiguration(isStoredInMemoryOnly: true)
        let container = try ModelContainer(for: Garage.self, configurations: config)
        let store = PaddockStore()
        let api = try client()
        let initial = try page([record()])
        StubTransport.reply = { _ in (200, [:], initial) }
        await store.refresh(in: container.mainContext, from: api)
        XCTAssertEqual(store.revisionIndex[id], 1)
        var attempts = 0
        StubTransport.reply = { _ in
            attempts += 1
            return (429, ["Retry-After": "900"], Data())
        }
        await store.refresh(in: container.mainContext, from: api, incremental: true)
        await store.refreshDetail(id, in: container.mainContext, from: api)
        await store.refresh(in: container.mainContext, from: api)
        XCTAssertEqual(attempts, 1)
        XCTAssertEqual(store.revisionIndex[id], 1)
        XCTAssertTrue(store.errorMessage?.contains("429") == true)
    }

    @MainActor
    func testActivationTakesOverCancelledColdReadWithoutReplayingCompletedRead() async throws {
        let api = try client()
        let rows = try page([record()])
        defer { StubTransport.reply = nil }
        for status in [0, 200, 403, 429] {
            let config = ModelConfiguration(isStoredInMemoryOnly: true)
            let container = try ModelContainer(for: Garage.self, configurations: config)
            let context = container.mainContext
            let store = PaddockStore()
            let started = expectation(description: "First activation suspended during backoff")
            let gate = AsyncStream<Void>.makeStream()
            let delayed = HTTPFlowTracerClient(endpoint: api.endpoint, session: api.session) { _ in
                started.fulfill()
                for await _ in gate.stream { break }
            }
            StubTransport.reply = { _ in throw URLError(.timedOut) }
            let first = Task { await store.loadOnActivation(in: context, from: delayed) }
            await fulfillment(of: [started], timeout: 5)
            var calls = 0
            StubTransport.reply = { _ in
                calls += 1
                return (status == 0 ? 200 : status, [:], rows)
            }
            if status == 0 { first.cancel() }
            // Both activations are on the main actor. The old read hasn't
            // run its defer yet, even if cancellation woke up the transport.
            XCTAssertTrue(store.isRefreshing)
            gate.continuation.finish()
            await store.loadOnActivation(in: context, from: api)
            await first.value
            XCTAssertEqual(calls, 1, "Do not duplicate a successful read or bypass a denial")
            XCTAssertEqual(store.revisionIndex[id], status <= 200 ? 1 : nil)
            XCTAssertEqual(store.errorMessage != nil, status > 200)
            XCTAssertFalse(store.isRefreshing)
        }
    }

    func testInitialTimeoutRecoversOnceWithoutExtraDetailOrAuthorizationRetries() async throws {
        let api = try client()
        let ok = try page([])
        var attempts = 0
        defer { StubTransport.reply = nil }
        StubTransport.reply = { _ in
            attempts += 1
            if attempts <= 3 { throw URLError(.timedOut) }
            return (200, [:], ok)
        }
        let initial = try await api.snapshot(previous: nil)
        XCTAssertEqual(attempts, 4)
        XCTAssertTrue(initial.events.isEmpty)
        for cached in [false, true] {
            attempts = 0
            StubTransport.reply = { _ in attempts += 1; throw URLError(.timedOut) }
            do {
                _ = try await api.snapshot(previous: cached ? initial : nil)
                XCTFail("Expected bounded timeouts")
            } catch let error as URLError { XCTAssertEqual(error.code, .timedOut) }
            XCTAssertEqual(attempts, cached ? 3 : 4)
        }
        attempts = 0
        StubTransport.reply = { _ in attempts += 1; throw URLError(.serverCertificateUntrusted) }
        do { _ = try await api.events(); XCTFail("TLS failures require a fix") }
        catch let error as URLError { XCTAssertEqual(error.code, .serverCertificateUntrusted) }
        XCTAssertEqual(attempts, 1)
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

    private func bookable(_ revision: Int = 1) -> [String: Any] {
        var row = record(revision: revision)
        row["booking_status"] = "open"
        row["booking_url"] = "https://tickets.invalid/reserve"
        row["start_date"] = "2099-01-01"
        row["end_date"] = "2099-01-02"
        return row
    }

    func testSocialPostCanExplainAnEventButDoesNotOpenBooking() async throws {
        let social = "https://www.instagram.com/p/example"
        var provenance = source
        provenance["source_url"] = social
        var row = bookable()
        row["sources"] = [provenance]
        row["booking_url"] = social
        let data = try page([row])
        StubTransport.reply = { _ in (200, [:], data) }
        let records = try await client().events()
        var event = try XCTUnwrap(records.first)
        XCTAssertEqual(event.sources.first?.sourceURL.absoluteString, social)
        for status in ["open", "reopened", "waitlist"] {
            event.bookingStatus = status
            for destination: String? in [nil, social, "https://XHSLink.com/a/abc",
                                        "https://m.xiaohongshu.com/1", "https://v.douyin.com/1",
                                        "https://threads.net/@team", "https://www.threads.com/@team"] {
                event.officialBooking = destination
                XCTAssertNil(event.bookingURL)
                XCTAssertEqual(event.bookingText, "预约入口待确认")
            }
        }
        event.bookingStatus = "open"
        event.officialBooking = "https://feverup.com/m/595215/en"
        XCTAssertEqual(event.bookingURL?.absoluteString, event.officialBooking)
        XCTAssertEqual(event.bookingText, "可预约")
        XCTAssertNotNil(DropEvent.bookingDestination("https://notinstagram.com/tickets"))
        event.publishedLifecycle = .cancelled
        event.officialBooking = nil
        XCTAssertEqual(event.bookingText, "预约已关闭")
    }

    func testBookingRequiresPublicHTTPSAndRetainsExactTicketParameters() {
        let signed = "https://tickets.example.invalid:443/show/23?slot=4%2F6&lang=en#dates"
        XCTAssertEqual(DropEvent.bookingDestination(signed)?.absoluteString, signed)
        for unsafe in ["https://127.0.0.1/book", "https://localhost/", "https://booking.local",
                       "https://booking.localhost", "https://booking.internal", "https://[::1]/", "https://2130706433/",
                       "https://10.0.0.1/", "https://tickets.invalid:8080/",
                       "https://user@tickets.invalid/", "http://tickets.invalid/",
                       "https://invalid..example/", "https://-tickets.invalid/"] {
            XCTAssertNil(DropEvent.bookingDestination(unsafe), unsafe)
        }
        XCTAssertNotNil(DropEvent.webURL("https://127.0.0.1:19443"))
    }

    @MainActor
    func testBookingTapRequiresMatchingDetailAndHonorsCooldownWithoutOpeningCache() async throws {
        let db = try ModelContainer(for: Garage.self, configurations: ModelConfiguration(isStoredInMemoryOnly: true))
        let context = db.mainContext
        let api = try client()
        let store = PaddockStore()
        let row = bookable(2)
        let listing = try page([row])
        StubTransport.reply = { _ in (200, ["ETag": "public"], listing) }
        await store.refresh(in: context, from: api)
        let shown = try XCTUnwrap(store.events.first)
        let link = try XCTUnwrap(shown.bookingURL)
        let bytes = try JSONSerialization.data(withJSONObject: row)
        let detailPath = "/api/v1/events/" + id.uuidString.lowercased()
        StubTransport.reply = { request in
            XCTAssertEqual(request.url?.path, detailPath)
            XCTAssertNil(request.value(forHTTPHeaderField: "If-None-Match"))
            XCTAssertEqual(request.value(forHTTPHeaderField: "Cache-Control"), "no-cache")
            return (200, [:], bytes)
        }
        let verified = await store.checkBooking(shown, in: context, from: api)
        XCTAssertEqual(verified, .confirmed(link))
        var moved = row
        moved["booking_url"] = "https://other.invalid/reserve"
        var changedVenue = row
        changedVenue["venue"] = "A different venue"
        for inconsistent in [moved, changedVenue, bookable(1)] {
            let detail = try JSONSerialization.data(withJSONObject: inconsistent)
            StubTransport.reply = { _ in (200, [:], detail) }
            let result = await store.checkBooking(shown, in: context, from: api)
            XCTAssertEqual(result, .unavailable)
        }
        StubTransport.reply = { _ in (429, ["Retry-After": "120"], Data()) }
        let blocked = await store.checkBooking(shown, in: context, from: api)
        XCTAssertEqual(blocked, .unavailable)
        StubTransport.reply = { _ in XCTFail("Must honor Retry-After"); return (200, [:], bytes) }
        let duringCooldown = await store.checkBooking(shown, in: context, from: api)
        XCTAssertEqual(duringCooldown, .unavailable)
        XCTAssertEqual(store.events.first?.bookingURL, link)
    }

    @MainActor
    func testBookingRevisionChangeRequiresFreshTapEvenOnSameDomain() async throws {
        let db = try ModelContainer(for: Garage.self, configurations: ModelConfiguration(isStoredInMemoryOnly: true))
        let context = db.mainContext
        let api = try client()
        let store = PaddockStore()
        let listing = try page([bookable()])
        StubTransport.reply = { _ in (200, [:], listing) }
        await store.refresh(in: context, from: api)
        let original = try XCTUnwrap(store.events.first)
        var move = bookable(2)
        move["booking_url"] = "https://tickets.invalid/updated"
        move["start_date"] = "2099-01-02"
        let detail = try JSONSerialization.data(withJSONObject: move)
        StubTransport.reply = { _ in (200, [:], detail) }
        let oldTap = await store.checkBooking(original, in: context, from: api)
        XCTAssertEqual(oldTap, .changed)
        let latest = try XCTUnwrap(store.events.first)
        XCTAssertEqual(latest.revision, 2)
        let newTap = await store.checkBooking(latest, in: context, from: api)
        XCTAssertEqual(newTap, .confirmed(try XCTUnwrap(latest.bookingURL)))
        for (offset, status) in ["postponed", "cancelled"].enumerated() {
            var revoked = bookable(3 + offset)
            revoked["lifecycle"] = status
            let withdrawal = try JSONSerialization.data(withJSONObject: revoked)
            StubTransport.reply = { _ in (200, [:], withdrawal) }
            if offset == 0 {
                let pending = await store.checkBooking(latest, in: context, from: api)
                XCTAssertEqual(pending, .changed)
            } else {
                await store.refreshDetail(id, in: context, from: api)
            }
            let stopped = try XCTUnwrap(store.events.first)
            XCTAssertEqual(stopped.lifecycle.rawValue, status)
            XCTAssertNil(stopped.bookingURL)
            XCTAssertNotEqual(stopped.bookingText, "可预约")
        }
    }

    @MainActor
    func testLateBookingCheckCannotOpenAfterForegroundCancellation() async throws {
        let db = try ModelContainer(for: Garage.self, configurations: ModelConfiguration(isStoredInMemoryOnly: true))
        let context = db.mainContext
        let api = try client()
        let store = PaddockStore()
        let listing = try page([bookable()])
        StubTransport.reply = { _ in (200, [:], listing) }
        await store.refresh(in: context, from: api)
        let displayed = try XCTUnwrap(store.events.first)
        let started = expectation(description: "Booking request pending")
        let gate = AsyncStream<Void>.makeStream()
        let delayed = HTTPFlowTracerClient(endpoint: api.endpoint, session: api.session) { _ in
            started.fulfill()
            for await _ in gate.stream { break }
        }
        StubTransport.reply = { _ in (503, [:], Data()) }
        let pending = Task { await store.checkBooking(displayed, in: context, from: delayed) }
        await fulfillment(of: [started], timeout: 5)
        let cancelled = try page([record(revision: 2, lifecycle: "cancelled")])
        StubTransport.reply = { _ in (200, [:], cancelled) }
        await store.refresh(in: context, from: api)
        let late = try JSONSerialization.data(withJSONObject: bookable())
        StubTransport.reply = { _ in (200, [:], late) }
        gate.continuation.finish()
        let result = await pending.value
        XCTAssertEqual(result, .changed)
        XCTAssertEqual(store.events.first?.lifecycle, .cancelled)
    }

    @MainActor
    func testValidRemovalSurvivesStaleListingOrRateLimitWithoutAdvancingCursor() async throws {
        let initial = try page([bookable()])
        let redacted = try JSONSerialization.data(withJSONObject: [
            "items": [], "next_seq": 48, "head_seq": 48, "has_more": false,
            "removed_event_ids": [id.uuidString]
        ] as [String: Any])
        let api = try client()
        for limited in [false, true] {
            let container = try ModelContainer(for: Garage.self, configurations: ModelConfiguration(isStoredInMemoryOnly: true))
            let context = container.mainContext
            let store = PaddockStore()
            StubTransport.reply = { _ in (200, ["ETag": "listed"], initial) }
            await store.refresh(in: context, from: api)
            let reader = try XCTUnwrap(store.garage)
            let current = try XCTUnwrap(store.events.first)
            XCTAssertNotNil(current.bookingURL)
            reader.markAttended(id, at: Date(timeIntervalSince1970: 1_800_000_000), event: current)
            try context.save()
            let memory = reader.attendanceData
            var indexReads = 0
            StubTransport.reply = { request in
                if request.url?.path.hasSuffix("/changes") == true { return (200, [:], redacted) }
                indexReads += 1
                if limited { return (429, ["Retry-After": "90"], Data()) }
                return (200, [:], initial)
            }
            await store.refresh(in: context, from: api, incremental: true)
            XCTAssertNotNil(store.errorMessage)
            XCTAssertTrue(store.events.isEmpty)
            XCTAssertEqual(store.savedEvents.map(\.id), [id])
            XCTAssertNil(store.savedEvents.first?.bookingURL)
            let snapshot = try JSONDecoder().decode(RadarSnapshot.self, from: reader.editionData)
            XCTAssertNil(snapshot.changeSequence)
            XCTAssertNil(snapshot.lastFullRead)
            XCTAssertTrue(snapshot.pages.allSatisfy { $0.tag == nil })
            XCTAssertTrue(try PublishedSlab.read(editionData: reader.editionData, source: reader.key).isEmpty)
            XCTAssertEqual(indexReads, limited ? 1 : 2)
            if limited {
                await store.refresh(in: context, from: api)
                XCTAssertEqual(indexReads, 1, "The withdrawal must preserve Retry-After")
            }
            let reopened = PaddockStore()
            StubTransport.reply = { _ in (200, [:], initial) }
            await reopened.refresh(in: context, from: api)
            XCTAssertTrue(reopened.events.isEmpty)
            XCTAssertNil(reopened.savedEvents.first?.bookingURL)
            XCTAssertEqual(reader.attendanceData, memory)
        }
    }

    @MainActor
    func testDetail404DisablesBookingBeforeRecheckAndKeepsPersonalArchive() async throws {
        let container = try ModelContainer(for: Garage.self, configurations: ModelConfiguration(isStoredInMemoryOnly: true))
        let context = container.mainContext
        let api = try client()
        let initial = try page([bookable()])
        let empty = try page([])
        let store = PaddockStore()
        StubTransport.reply = { _ in (200, ["ETag": "listed"], initial) }
        await store.refresh(in: context, from: api)
        let reader = try XCTUnwrap(store.garage)
        let event = try XCTUnwrap(store.events.first)
        XCTAssertNotNil(event.bookingURL)
        reader.planned = [id]
        reader.collectedPosters = [id]
        reader.markAttended(id, at: Date(timeIntervalSince1970: 1_800_000_000), event: event)
        try context.save()
        let memory = reader.attendanceData
        var reads = 0
        StubTransport.reply = { request in
            if request.url?.path != "/api/v1/events" { return (404, [:], Data()) }
            reads += 1
            XCTAssertNil(request.value(forHTTPHeaderField: "If-None-Match"))
            return reads == 1 ? (304, [:], Data()) : (200, [:], empty)
        }
        await store.refreshDetail(id, in: context, from: api)
        XCTAssertEqual(reads, 2)
        XCTAssertTrue(store.events.isEmpty)
        XCTAssertNil(store.errorMessage)
        XCTAssertEqual(store.savedEvents.map(\.id), [id])
        XCTAssertNil(store.savedEvents.first?.bookingURL)
        XCTAssertEqual(reader.attendanceData, memory)
        XCTAssertEqual(reader.planned, [id])
        XCTAssertEqual(reader.collectedPosters, [id])
        let snapshot = try JSONDecoder().decode(RadarSnapshot.self, from: reader.editionData)
        XCTAssertTrue(snapshot.events.isEmpty)
        XCTAssertTrue(try PublishedSlab.read(editionData: reader.editionData, source: reader.key).isEmpty)

        let reopened = PaddockStore()
        StubTransport.reply = nil
        await reopened.refresh(in: context, from: api)
        XCTAssertTrue(reopened.events.isEmpty)
        XCTAssertNil(reopened.savedEvents.first?.bookingURL)
        StubTransport.reply = { _ in (200, ["ETag": "listed"], initial) }
        await reopened.refresh(in: context, from: api)
        XCTAssertTrue(reopened.events.isEmpty)
        XCTAssertEqual(reopened.savedEvents.map(\.id), [id])
        XCTAssertNil(reopened.savedEvents.first?.bookingURL)
        XCTAssertEqual(reader.attendanceData, memory)
    }

    @MainActor
    func testUnretainedWithdrawalNeedsANewerListingAndAReadableDetail() async throws {
        let container = try ModelContainer(for: Garage.self, configurations: ModelConfiguration(isStoredInMemoryOnly: true))
        let context = container.mainContext
        let api = try client()
        let initial = try page([bookable()])
        let empty = try page([])
        let store = PaddockStore()
        StubTransport.reply = { _ in (200, [:], initial) }
        await store.refresh(in: context, from: api)
        StubTransport.reply = { _ in (200, [:], empty) }
        await store.refresh(in: context, from: api)
        XCTAssertTrue(store.events.isEmpty && store.savedEvents.isEmpty)
        let reopened = PaddockStore()
        StubTransport.reply = { _ in (200, [:], initial) }
        await reopened.refresh(in: context, from: api)
        XCTAssertTrue(reopened.events.isEmpty && reopened.savedEvents.isEmpty)
        let stale = try page([bookable(2)])
        StubTransport.reply = { request in
            request.url?.path == "/api/v1/events" ? (200, [:], stale) : (404, [:], Data())
        }
        await reopened.refresh(in: context, from: api)
        XCTAssertTrue(reopened.events.isEmpty && reopened.savedEvents.isEmpty)
        let current = try page([bookable(3)])
        let detail = try JSONSerialization.data(withJSONObject: bookable(3))
        StubTransport.reply = { request in
            (200, [:], request.url?.path == "/api/v1/events" ? current : detail)
        }
        await reopened.refresh(in: context, from: api)
        XCTAssertEqual(reopened.events.first?.revision, 3)
        XCTAssertNotNil(reopened.events.first?.bookingURL)
    }

    @MainActor
    func testLegacyPersonalArchiveCannotBecomeBookableFromAStalePage() async throws {
        let container = try ModelContainer(for: Garage.self, configurations: ModelConfiguration(isStoredInMemoryOnly: true))
        let context = container.mainContext
        let api = try client()
        let initial = try page([bookable()])
        StubTransport.reply = { _ in (200, [:], initial) }
        var legacy = try await api.snapshot(previous: nil)
        let archived = try XCTUnwrap(legacy.events.first)
        XCTAssertNotNil(archived.bookingURL)
        legacy.pages[0].events.removeAll()
        legacy.saved = [archived]
        let reader = Garage(editionData: try JSONEncoder().encode(legacy), key: api.endpoint.cacheKey)
        reader.planned = [id]
        context.insert(reader)
        try context.save()
        let store = PaddockStore()
        await store.refresh(in: context, from: api)
        XCTAssertTrue(store.events.isEmpty)
        XCTAssertEqual(store.savedEvents.map(\.id), [id])
        XCTAssertNil(store.savedEvents.first?.bookingURL)
        XCTAssertEqual(reader.planned, [id])
        let saved = try JSONDecoder().decode(RadarSnapshot.self, from: reader.editionData)
        XCTAssertTrue(saved.events.isEmpty)
        XCTAssertNil(saved.saved.first?.bookingURL)
    }

    @MainActor
    func testTransientDetailFailureDoesNotClaimAWithdrawal() async throws {
        let container = try ModelContainer(for: Garage.self, configurations: ModelConfiguration(isStoredInMemoryOnly: true))
        let api = try client()
        let initial = try page([bookable()])
        let store = PaddockStore()
        StubTransport.reply = { _ in (200, [:], initial) }
        await store.refresh(in: container.mainContext, from: api)
        let data = store.garage?.editionData
        StubTransport.reply = { _ in (503, [:], Data()) }
        await store.refreshDetail(id, in: container.mainContext, from: api)
        XCTAssertTrue(store.errorMessage?.contains("503") == true)
        XCTAssertNotNil(store.events.first?.bookingURL)
        XCTAssertEqual(store.garage?.editionData, data)
    }

    @MainActor
    func testOlderList304CannotUndoDetailWithdrawal() async throws {
        let container = try ModelContainer(for: Garage.self, configurations: ModelConfiguration(isStoredInMemoryOnly: true))
        let context = container.mainContext
        let api = try client()
        let initial = try page([bookable()])
        let store = PaddockStore()
        StubTransport.reply = { _ in (200, ["ETag": "prior"], initial) }
        await store.refresh(in: context, from: api)
        let started = expectation(description: "Old list is waiting to retry")
        let gate = AsyncStream<Void>.makeStream()
        let delayed = HTTPFlowTracerClient(endpoint: api.endpoint, session: api.session) { _ in
            started.fulfill()
            for await _ in gate.stream { break }
        }
        StubTransport.reply = { _ in (503, [:], Data()) }
        let oldRead = Task { await store.refresh(in: context, from: delayed) }
        await fulfillment(of: [started], timeout: 5)
        StubTransport.reply = { _ in (404, [:], Data()) }
        await store.refreshDetail(id, in: context, from: api)
        XCTAssertTrue(store.events.isEmpty)
        StubTransport.reply = { request in
            XCTAssertEqual(request.value(forHTTPHeaderField: "If-None-Match"), "prior")
            return (304, [:], Data())
        }
        gate.continuation.finish()
        await oldRead.value
        XCTAssertTrue(store.events.isEmpty && store.savedEvents.isEmpty)
        let reopened = PaddockStore()
        StubTransport.reply = nil
        await reopened.refresh(in: context, from: api)
        XCTAssertTrue(reopened.events.isEmpty)
    }

    @MainActor
    func testDelayedDetailCannotResurrectOrRetireAnotherRevision() async throws {
        let container = try ModelContainer(for: Garage.self, configurations: ModelConfiguration(isStoredInMemoryOnly: true))
        let context = container.mainContext
        let api = try client()
        let store = PaddockStore()
        let initial = try page([bookable()])
        StubTransport.reply = { _ in (200, [:], initial) }
        await store.refresh(in: context, from: api)
        for stale404 in [true, false] {
            let started = expectation(description: "Detail read is waiting to retry")
            let gate = AsyncStream<Void>.makeStream()
            let delayed = HTTPFlowTracerClient(endpoint: api.endpoint, session: api.session) { _ in
                started.fulfill()
                for await _ in gate.stream { break }
            }
            StubTransport.reply = { _ in (503, [:], Data()) }
            let oldRead = Task { await store.refreshDetail(self.id, in: context, from: delayed) }
            await fulfillment(of: [started], timeout: 5)
            let replacement = try page(stale404 ? [bookable(2)] : [])
            StubTransport.reply = { _ in (200, [:], replacement) }
            await store.refresh(in: context, from: api)
            let late = try JSONSerialization.data(withJSONObject: bookable(4))
            StubTransport.reply = { _ in stale404 ? (404, [:], Data()) : (200, [:], late) }
            gate.continuation.finish()
            await oldRead.value
            if stale404 { XCTAssertEqual(store.events.first?.revision, 2) }
            else { XCTAssertTrue(store.events.isEmpty && store.savedEvents.isEmpty) }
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
    func testExpiredCursorRebuildIsAtomicAndUsesOnlyPageOneBase() async throws {
        let api = try client()
        let initial = try page([bookable()])
        let partial = try page([record(revision: 3, lifecycle: "cancelled")], next: "p2")
        let tail = try page([])
        let legacy = Data(#"{"items":[],"next_seq":99,"head_seq":4,"has_more":false}"#.utf8)
        let base = ["X-Paddock-Live": "events-v1", "X-Paddock-Base-Seq": "99", "ETag": "old"]
        for status in [409, 410, 200] {
            let db = try ModelContainer(for: Garage.self, configurations: ModelConfiguration(isStoredInMemoryOnly: true))
            let context = db.mainContext
            let store = PaddockStore()
            StubTransport.reply = { _ in (200, base, initial) }
            await store.refresh(in: context, from: api)
            let garage = try XCTUnwrap(store.garage)
            let before = garage.editionData
            var broken = true
            StubTransport.reply = { request in
                if request.url?.path.hasSuffix("/changes") == true {
                    XCTAssertTrue(request.url?.query?.contains("since_seq=99") == true)
                    return (status, [:], legacy)
                }
                XCTAssertNil(request.value(forHTTPHeaderField: "If-None-Match"))
                XCTAssertEqual(request.value(forHTTPHeaderField: "Cache-Control"), "no-cache")
                let later = request.url?.query?.contains("cursor=p2") == true
                if later && broken { throw URLError(.notConnectedToInternet) }
                return (200, ["X-Paddock-Live": "events-v1", "X-Paddock-Base-Seq": later ? "5" : "4"],
                        later ? tail : partial)
            }
            await store.refresh(in: context, from: api, incremental: true)
            XCTAssertTrue(store.offline)
            XCTAssertEqual(garage.editionData, before)
            broken = false
            await store.refresh(in: context, from: api, incremental: true)
            XCTAssertNil(store.errorMessage)
            XCTAssertEqual(store.events.map(\.lifecycle), [.cancelled])
            XCTAssertEqual(try JSONDecoder().decode(RadarSnapshot.self, from: garage.editionData).changeSequence, 4)
            let correction = try delta(record(revision: 4, lifecycle: "cancelled"), seq: 5)
            StubTransport.reply = { request in
                XCTAssertTrue(request.url?.query?.contains("since_seq=4") == true)
                return (200, [:], correction)
            }
            await store.refresh(in: context, from: api, incremental: true)
            XCTAssertEqual(store.events.map(\.revision), [4])
        }
    }

    @MainActor
    func testCancellationSurvivesInterruptedBatchOfflineRestartAndStaleList() async throws {
        let api = try client()
        let db = try ModelContainer(for: Garage.self, configurations: ModelConfiguration(isStoredInMemoryOnly: true))
        let context = db.mainContext
        let store = PaddockStore()
        var row = bookable()
        row["time_zone"] = "Asia/Kuala_Lumpur"
        let index = try page([row])
        StubTransport.reply = { _ in (200, ["X-Paddock-Live": "events-v1", "X-Paddock-Base-Seq": "1"], index) }
        await store.refresh(in: context, from: api)
        let garage = try XCTUnwrap(store.garage)
        let old = try XCTUnwrap(store.events.first)
        let day = try XCTUnwrap(ISO8601DateFormatter().date(from: "2098-12-31T16:05:00Z"))
        garage.markAttended(id, at: day, event: old)
        var card = try XCTUnwrap(garage.attendance?.first)
        card.note = "Personal note"
        card.printData = Data([1, 2, 3])
        card.photoID = UUID()
        try garage.updateMemory(card)
        try context.save()
        let issued = garage.attendanceData

        let cancelled = record(revision: 3, lifecycle: "cancelled")
        let first = try delta(cancelled, seq: 3, more: true)
        StubTransport.reply = { request in
            if request.url?.query?.contains("since_seq=1") == true { return (200, [:], first) }
            throw URLError(.notConnectedToInternet)
        }
        await store.refresh(in: context, from: api, incremental: true)
        XCTAssertTrue(store.offline)
        XCTAssertEqual(store.events.map(\.lifecycle), [.cancelled])
        XCTAssertEqual(try JSONDecoder().decode(RadarSnapshot.self, from: garage.editionData).changeSequence, 1)
        StubTransport.reply = nil
        let reopened = PaddockStore()
        await reopened.refresh(in: context, from: api)
        XCTAssertEqual(reopened.events.map(\.lifecycle), [.cancelled])
        for rev in [1, 3] {
            let conflict = try page([bookable(rev)])
            StubTransport.reply = { _ in (200, [:], conflict) }
            await reopened.refresh(in: context, from: api)
            XCTAssertEqual(reopened.events.map(\.lifecycle), [.cancelled])
            XCTAssertNil(reopened.events.first?.bookingURL)
        }
        let rejected = await reopened.checkBooking(old, in: context, from: api)
        XCTAssertEqual(rejected, .changed)
        var restored = bookable(4)
        restored["booking_url"] = "https://tickets.invalid/new"
        let recovery = try delta(restored, seq: 5)
        StubTransport.reply = { request in
            XCTAssertTrue(request.url?.query?.contains("since_seq=1") == true)
            return (200, [:], recovery)
        }
        await reopened.refresh(in: context, from: api, incremental: true)
        XCTAssertEqual(reopened.events.map(\.revision), [4])
        let fresh = try XCTUnwrap(reopened.events.first)
        let detail = try JSONSerialization.data(withJSONObject: restored)
        StubTransport.reply = { _ in (200, [:], detail) }
        let result = await reopened.checkBooking(fresh, in: context, from: api)
        XCTAssertEqual(result, .confirmed(try XCTUnwrap(URL(string: "https://tickets.invalid/new"))))
        XCTAssertEqual(garage.attendanceData, issued)
        let months = MemoryChapter.months(garage.attendance ?? [], sample: false)
        XCTAssertEqual(months.map(\.id), ["2099-01"])
        XCTAssertEqual(months.filter { $0.id.hasPrefix("2099-") }.flatMap(\.records), [card])
    }

    @MainActor
    func testTicketDeadlineSurvivesOfflineRelaunchAndAFullReadCanRenewIt() async throws {
        let db = try ModelContainer(for: Garage.self, configurations: ModelConfiguration(isStoredInMemoryOnly: true))
        let context = db.mainContext
        let api = try client()
        let store = PaddockStore()
        var row = bookable(2)
        row["booking_valid_until"] = "2098-12-30T18:00:00.125Z"
        let first = try page([row])
        StubTransport.reply = { _ in
            (200, ["ETag": "one", "X-Paddock-Live": "events-v1", "X-Paddock-Base-Seq": "7"], first)
        }
        await store.refresh(in: context, from: api)
        let shown = try XCTUnwrap(store.events.first)
        let deadline = try XCTUnwrap(store.nextBookingCutoff)
        XCTAssertNotNil(shown.bookingURL)
        store.expireBookings(in: context, at: deadline.addingTimeInterval(-0.001))
        XCTAssertNotNil(store.events.first?.bookingURL)
        store.expireBookings(in: context, at: deadline)
        XCTAssertNil(store.events.first?.bookingURL)
        XCTAssertNil(store.nextBookingCutoff)
        XCTAssertEqual(store.events.first?.bookingText, "预约入口待确认")
        XCTAssertEqual(store.events.first?.revision, 2)
        let saved = try XCTUnwrap(store.garage?.editionData)
        let snapshot = try JSONDecoder().decode(RadarSnapshot.self, from: saved)
        XCTAssertNil(snapshot.lastFullRead)
        XCTAssertNil(snapshot.pages.first?.tag)
        XCTAssertEqual(snapshot.changeSequence, 7)
        XCTAssertNil(snapshot.events.first?.bookingURL)
        let oldTap = await store.checkBooking(shown, in: context, from: api)
        XCTAssertEqual(oldTap, .changed)
        StubTransport.reply = { _ in throw URLError(.notConnectedToInternet) }
        let reopened = PaddockStore()
        await reopened.refresh(in: context, from: api)
        XCTAssertNil(reopened.events.first?.bookingURL)
        row["booking_valid_until"] = "2098-12-31T22:00:00Z"
        let revised = try page([row])
        StubTransport.reply = { request in
            XCTAssertEqual(request.url?.path, "/api/v1/events")
            XCTAssertNil(request.value(forHTTPHeaderField: "If-None-Match"))
            return (200, [:], revised)
        }
        await reopened.refresh(in: context, from: api, incremental: true)
        XCTAssertEqual(reopened.events.first?.bookingURL, shown.bookingURL)
        XCTAssertGreaterThan(try XCTUnwrap(reopened.nextBookingCutoff), deadline)
    }

    @MainActor
    func testSameRevisionTicketWithdrawalPersistsWithoutChangingVenueOrPlan() async throws {
        let db = try ModelContainer(for: Garage.self, configurations: ModelConfiguration(isStoredInMemoryOnly: true))
        let context = db.mainContext
        let api = try client()
        let store = PaddockStore()
        var row = bookable(2)
        row["booking_valid_until"] = "2098-12-30T18:00:00.125Z"
        let first = try page([row])
        StubTransport.reply = { _ in (200, [:], first) }
        await store.refresh(in: context, from: api)
        let shown = try XCTUnwrap(store.events.first)
        let garage = try XCTUnwrap(store.garage)
        garage.planned = [shown.id]
        try context.save()
        row.removeValue(forKey: "booking_valid_until")
        row["booking_url"] = NSNull()
        row["booking_status"] = "unknown"
        // The publisher replaced its photo in the same response. Withdrawal
        // must still take effect before another list refresh.
        row["poster_url"] = "https://example.org/updated.jpg"
        var mismatched = row
        mismatched["venue"] = "Unrelated room"
        let conflict = try JSONSerialization.data(withJSONObject: mismatched)
        StubTransport.reply = { _ in (200, [:], conflict) }
        let invalid = await store.checkBooking(shown, in: context, from: api)
        XCTAssertEqual(invalid, .unavailable)
        XCTAssertEqual(store.events.first, shown)
        let detail = try JSONSerialization.data(withJSONObject: row)
        StubTransport.reply = { _ in (200, [:], detail) }
        let withdrawn = await store.checkBooking(shown, in: context, from: api)
        XCTAssertEqual(withdrawn, .changed)
        XCTAssertEqual(store.events.first?.revision, 2)
        XCTAssertEqual(store.events.first?.bookingText, "预约状态待公布")
        XCTAssertEqual(store.events.first?.posterURL, shown.posterURL)
        XCTAssertNil(store.events.first?.bookingURL)
        XCTAssertEqual(garage.planned, [shown.id])
        StubTransport.reply = { _ in throw URLError(.notConnectedToInternet) }
        let restored = PaddockStore()
        await restored.refresh(in: context, from: api)
        XCTAssertNil(restored.events.first?.bookingURL)
        XCTAssertEqual(restored.events.first?.lifecycle, .scheduled)
        XCTAssertEqual(restored.garage?.planned, [shown.id])
    }

    @MainActor
    func testExpiredOfferNeverOpensOrAlertsAndARefreshAloneDoesNotBlockAttendance() async throws {
        let db = try ModelContainer(for: Garage.self, configurations: ModelConfiguration(isStoredInMemoryOnly: true))
        let api = try client()
        let store = PaddockStore()
        var row = bookable(2)
        row["booking_valid_until"] = "2001-01-01T00:00:00Z"
        let expiredPage = try page([row])
        StubTransport.reply = { _ in (200, [:], expiredPage) }
        await store.refresh(in: db.mainContext, from: api)
        let expired = try XCTUnwrap(store.events.first)
        XCTAssertNil(expired.bookingURL)
        XCTAssertNil(expired.verifiedBookingDestination)
        XCTAssertEqual(expired.bookingText, "预约入口待确认")
        let formatter = ISO8601DateFormatter()
        let now = Date()
        row["time_zone"] = "Europe/London"
        row.removeValue(forKey: "start_date")
        row.removeValue(forKey: "end_date")
        row["starts_at"] = formatter.string(from: now.addingTimeInterval(-3600))
        row["ends_at"] = formatter.string(from: now.addingTimeInterval(3600))
        row["booking_valid_until"] = formatter.string(from: now.addingTimeInterval(300))
        let current = try page([row])
        StubTransport.reply = { _ in (200, [:], current) }
        await store.refresh(in: db.mainContext, from: api)
        let shown = try XCTUnwrap(store.events.first)
        XCTAssertTrue(shown.canCollectNow(at: now))
        row["booking_valid_until"] = formatter.string(from: now.addingTimeInterval(600))
        let renewal = try JSONSerialization.data(withJSONObject: row)
        StubTransport.reply = { _ in (200, [:], renewal) }
        let eligible = await store.confirmVisit(shown, in: db.mainContext, from: api)
        XCTAssertTrue(eligible)
        row["poster_url"] = "https://example.org/new-photo.jpg"
        let replacement = try JSONSerialization.data(withJSONObject: row)
        StubTransport.reply = { _ in (200, [:], replacement) }
        let refreshedArt = await store.confirmVisit(shown, in: db.mainContext, from: api)
        XCTAssertTrue(refreshedArt)
        row["venue"] = "Changed venue"
        let moved = try JSONSerialization.data(withJSONObject: row)
        StubTransport.reply = { _ in (200, [:], moved) }
        let mismatch = await store.confirmVisit(shown, in: db.mainContext, from: api)
        XCTAssertFalse(mismatch)
        XCTAssertTrue(store.garage?.attendance?.isEmpty ?? true)
    }

    @MainActor
    func testSameRevisionCancellationAtTapSurvivesAnOlderListing() async throws {
        let db = try ModelContainer(for: Garage.self, configurations: ModelConfiguration(isStoredInMemoryOnly: true))
        let api = try client()
        let store = PaddockStore()
        let index = try page([bookable(3)])
        StubTransport.reply = { _ in (200, [:], index) }
        await store.refresh(in: db.mainContext, from: api)
        let shown = try XCTUnwrap(store.events.first)
        let detail = try JSONSerialization.data(withJSONObject: record(revision: 3, lifecycle: "cancelled"))
        StubTransport.reply = { _ in (200, [:], detail) }
        let result = await store.checkBooking(shown, in: db.mainContext, from: api)
        XCTAssertEqual(result, .changed)
        XCTAssertEqual(store.events.first?.lifecycle, .cancelled)
        StubTransport.reply = { _ in (200, [:], index) }
        let reader = PaddockStore()
        await reader.refresh(in: db.mainContext, from: api)
        XCTAssertEqual(reader.events.first?.lifecycle, .cancelled)
        XCTAssertNil(reader.events.first?.bookingURL)
    }

    func testOnlyHeartbeatCannotCoverPreviousPositiveCursor() {
        var hint = RadarHint()
        let now = Date.now
        hint.received(": keepalive", readerKey: "A", now: now)
        XCTAssertFalse(hint.covers("A", through: 100, lastIndex: now, now: now))
    }
}
