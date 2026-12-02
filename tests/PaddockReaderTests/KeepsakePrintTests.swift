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
        func event(id: UUID, title: String, summary: String = "", poster: String = "") -> DropEvent {
            DropEvent(id: id, title: title, team: nil, category: .popup, location: "上海",
                      bookingStartTime: nil, bookingChannel: "", posterURL: poster, accentHex: "C67D56",
                      summary: summary, coverTitle: title, edition: "", timeZoneID: "", announcedAt: nil, revision: 1)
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
        let changedPhoto = event(id: UUID(uuidString: "764E2901-D46A-4B48-95D2-7E8B2DB10001")!,
                                 title: "上海车迷周", summary: "车手夹克与比赛服展览。", poster: "https://example.invalid/wardrobe.jpg")
        XCTAssertFalse(KeepsakePrint(event: changedPhoto).registeredCover)
        XCTAssertEqual(KeepsakePrint(event: changedPhoto).subject, .textile)
    }
}
