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
        XCTAssertNotNil(first.projection)
        let refreshed = try await client.snapshot(previous: first)
        XCTAssertTrue(refreshed.events.allSatisfy { !$0.isSample && !$0.sources.isEmpty })
        print("Live projected records: \(first.projection?.events.count ?? 0), canonical pages: \(refreshed.pages.count), published events: \(refreshed.events.count)")
    }
}
