import XCTest
@testable import PaddockReader

final class KeepsakePrintTests: XCTestCase {
    func testEachPhotographHasItsOwnRegisteredPrintIncludingBothPopups() async throws {
        let events = try await MockFlowTracerClient(anchor: .distantPast).events()
        let prints = events.map { KeepsakePrint(event: $0) }
        XCTAssertEqual(prints.map(\.subject), [.airflow, .textile, .espresso, .tifosi])
        XCTAssertTrue(prints.allSatisfy(\.registeredCover))
    }

    func testOnlinePrintUsesTheEventAndStaysStableAcrossRevisions() {
        func event(id: UUID, title: String) -> DropEvent {
            DropEvent(id: id, title: title, team: nil, category: .popup, location: "上海",
                      bookingStartTime: nil, bookingChannel: "", posterURL: "", accentHex: "C67D56",
                      summary: "", coverTitle: title, edition: "", timeZoneID: "", announcedAt: nil, revision: 1)
        }
        let cafe = event(id: UUID(), title: "外滩咖啡夜")
        let print = KeepsakePrint(event: cafe)
        XCTAssertEqual(print.subject, .espresso)
        XCTAssertFalse(print.registeredCover)
        var revised = cafe
        revised.revision = 2
        XCTAssertEqual(print, KeepsakePrint(event: revised))
        XCTAssertNotEqual(print.variation, KeepsakePrint(event: event(id: UUID(), title: cafe.title)).variation)
        let exhibition = event(id: UUID(), title: "Silver Arrow Show Car")
        XCTAssertEqual(KeepsakePrint(event: exhibition).subject, .airflow)
        let signing = event(id: UUID(), title: "车迷签名会")
        XCTAssertEqual(KeepsakePrint(event: signing).subject, .letterpress)
        XCTAssertEqual(KeepsakePrint.imprint(for: signing), "车迷签")
    }
}
