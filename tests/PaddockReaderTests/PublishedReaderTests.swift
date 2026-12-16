import Foundation
import XCTest
@testable import PaddockReader

final class PublishedReaderTests: XCTestCase {
    func testPublishedIOSReader() async throws {
        guard let rawBase = ProcessInfo.processInfo.environment["PADDOCK_READONLY_SMOKE_URL"],
              !rawBase.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            throw XCTSkip("Set the read-only API address to exercise the deployed service.")
        }
        let base = rawBase.trimmingCharacters(in: .whitespacesAndNewlines)
        let client = HTTPFlowTracerClient(endpoint: try RadarEndpoint(base))
        let first = try await client.snapshot(previous: nil)
        XCTAssertFalse(first.pages.isEmpty)
        let refreshed = try await client.snapshot(previous: first)
        XCTAssertFalse(refreshed.events.isEmpty, "Published smoke readback must return at least 1 live event.")
        for event in refreshed.events {
            XCTAssertFalse(event.isSample)
            XCTAssertGreaterThan(event.revision ?? 0, 0)
            XCTAssertFalse(event.title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            for source in event.sources {
                XCTAssertFalse(source.displayLabel.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                XCTAssertFalse(source.displayLabel.hasPrefix("muse-"))
            }
        }
        let ordered = DropEvent.discoverOrdered(refreshed.events)
        XCTAssertEqual(ordered.count, refreshed.events.count)
        let featured = DropEvent.discoverFeatured(from: ordered)
        XCTAssertFalse(featured.isEmpty)
        XCTAssertLessThanOrEqual(featured.count, 2)
        let synced = try await client.incremental(previous: refreshed)
        XCTAssertFalse(synced.events.isEmpty)
        // A release check may additionally name the UUID in the authenticated producer's applied receipt.
        if let expected = ProcessInfo.processInfo.environment["PADDOCK_EXPECTED_MUSE_UUID"], !expected.isEmpty {
            let id = try XCTUnwrap(UUID(uuidString: expected))
            let row = try XCTUnwrap(refreshed.events.first { $0.id == id && $0.category != .raceWeekend })
            let detail = try await client.event(id: id)
            for item in [row, detail] {
                XCTAssertTrue(item.sources.contains { $0.sourceID == "muse-instagram-cloud" })
                XCTAssertFalse(item.isSample)
                XCTAssertEqual(item.id, id)
                if ProcessInfo.processInfo.environment["PADDOCK_REQUIRE_ARTWORK"] == "1" {
                    XCTAssertNotNil(SlabEdition.commissioned(for: item))
                }
            }
            XCTAssertEqual(detail.revision, row.revision)
            XCTAssertEqual(detail.lifecycle, row.lifecycle)
            XCTAssertEqual(detail.venue, row.venue)
            XCTAssertEqual(detail.startDate, row.startDate)
            XCTAssertEqual(detail.bookingStatus, row.bookingStatus)
            XCTAssertEqual(detail.bookingURL, row.bookingURL)
            print("Muse readback \(id) revision \(detail.revision ?? 0) at \(Date.now.ISO8601Format())")
        } else if let row = ordered.first {
            let detail = try await client.event(id: row.id)
            XCTAssertEqual(detail.id, row.id)
            let labels = detail.sources.map(\.displayLabel).joined(separator: ", ")
            print("Published UUID \(detail.id), revision \(detail.revision ?? 0), title=\(detail.title), sources=[\(labels)]")
        }
        print("Canonical pages: \(refreshed.pages.count), published events: \(refreshed.events.count), changeSequence: \(synced.changeSequence ?? 0)")
    }
}
