import Foundation
import XCTest
@testable import PaddockReader

final class PublishedReaderTests: XCTestCase {
    func testPublishedIOSReader() async throws {
        guard let base = ProcessInfo.processInfo.environment["PADDOCK_READONLY_SMOKE_URL"] else {
            throw XCTSkip("Set the read-only API address to exercise the deployed service.")
        }
        let client = HTTPFlowTracerClient(endpoint: try RadarEndpoint(base))
        let first = try await client.snapshot(previous: nil)
        XCTAssertFalse(first.pages.isEmpty)
        let refreshed = try await client.snapshot(previous: first)
        XCTAssertTrue(refreshed.events.allSatisfy { !$0.isSample && !$0.sources.isEmpty })
        // A connectivity probe may legitimately have no inventory. A release check
        // must name the UUID in the authenticated producer's applied receipt.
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
        } else if let row = refreshed.events.first {
            let detail = try await client.event(id: row.id)
            XCTAssertEqual(detail.id, row.id)
            print("Published UUID \(detail.id), revision \(detail.revision ?? 0)")
        }
        print("Canonical pages: \(refreshed.pages.count), published events: \(refreshed.events.count)")
    }
}
