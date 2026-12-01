import Foundation
import SwiftData
import XCTest
@testable import PaddockReader

// Frozen copy of the persisted Sprint 001 model. The store on disk must upgrade in place.
private enum SprintOne {
    @Model final class Garage {
        @Attribute(.unique) var key: String
        var editionData: Data
        var team: String
        var appearance: String
        var planned: [UUID]
        var collectedPosters: [UUID]?
        var calendarEntries: [UUID]

        init(edition: Data, saved: UUID) {
            key = "reader"
            editionData = edition
            team = "ferrari"
            appearance = "dark"
            planned = [saved]
            collectedPosters = [saved]
            calendarEntries = [saved]
        }
    }
}

final class UpgradeTests: XCTestCase {
    @MainActor func testReopensSprintOneWallAndPlansFromDisk() async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let url = directory.appendingPathComponent("reader.store")
        let client = MockFlowTracerClient(anchor: Date(timeIntervalSince1970: 1_700_000_000))
        let edition = try await client.events()
        let id = try XCTUnwrap(edition.first?.id)
        let config = ModelConfiguration(url: url, cloudKitDatabase: .none)
        do {
            let previous = try ModelContainer(for: SprintOne.Garage.self, configurations: config)
            let old = SprintOne.Garage(edition: try JSONEncoder().encode(edition), saved: id)
            previous.mainContext.insert(old)
            try previous.mainContext.save()
        }
        let current = try ModelContainer(for: Garage.self, configurations: ModelConfiguration(url: url, cloudKitDatabase: .none))
        let store = PaddockStore()
        await store.loadSample(in: current.mainContext, from: MockFlowTracerClient(anchor: .now))
        let reader = try XCTUnwrap(store.garage)
        XCTAssertEqual(reader.collectedPosters, [id])
        XCTAssertEqual(reader.planned, [id])
        XCTAssertEqual(reader.calendarEntries, [id])
        XCTAssertEqual(reader.team, "ferrari")
        XCTAssertEqual(reader.appearance, "dark")
        XCTAssertNil(reader.attendance)
        XCTAssertNil(reader.reminderIDs)
        XCTAssertEqual(store.events, edition)
    }
}
