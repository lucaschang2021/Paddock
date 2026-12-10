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
        if let row = refreshed.events.first {
            let detail = try await client.event(id: row.id)
            XCTAssertEqual(detail.id, row.id)
            print("Published UUID \(detail.id), revision \(detail.revision ?? 0)")
        }
        print("Canonical pages: \(refreshed.pages.count), published events: \(refreshed.events.count)")
    }
}
