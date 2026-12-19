import XCTest
@testable import PaddockReader

final class KeepsakePrintTests: XCTestCase {
    private func snapshot(_ pages: [[DropEvent]], saved: [DropEvent] = []) throws -> Data {
        let index = pages.map { RadarPage(events: $0) }
        return try JSONEncoder().encode(RadarSnapshot(pages: index, saved: saved))
    }

    func testPublishedProofsFollowMembershipRevisionAndSource() throws {
        let munich = try exhibition(.munich)
        let silverstone = try exhibition(.silverstone)
        var updated = munich
        updated.revision = 4
        updated.bookingStatus = "closed"
        var older = munich
        older.revision = 3
        older.publishedLifecycle = .cancelled
        let data = try snapshot([[munich], [silverstone, munich]], saved: [updated, older])
        let a = "radar|https://a.invalid"
        let b = "radar|https://b.invalid"
        let previews = try PublishedSlab.read(editionData: data, source: a)
        XCTAssertEqual(previews.map(\.plan), [.commissioned(.munich), .commissioned(.silverstone)])
        XCTAssertEqual(previews.first?.event.revision, 4)
        XCTAssertEqual(previews.first?.event.bookingStatus, "closed")
        XCTAssertEqual(try PublishedSlab.read(editionData: data, source: a), previews)
        XCTAssertNotEqual(try PublishedSlab.read(editionData: data, source: b).map(\.id), previews.map(\.id))
        XCTAssertTrue(try PublishedSlab.read(editionData: data, source: "reader").isEmpty)
        let removed = try snapshot([[]], saved: [munich, silverstone])
        XCTAssertTrue(try PublishedSlab.read(editionData: removed, source: a).isEmpty)
        for state in [EventLifecycle.postponed, .cancelled] {
            updated.publishedLifecycle = state
            let inactive = try snapshot([[munich]], saved: [updated])
            XCTAssertTrue(try PublishedSlab.read(editionData: inactive, source: a).isEmpty)
        }
        for invalid in [Data(), Data("{}".utf8)] {
            XCTAssertThrowsError(try PublishedSlab.read(editionData: invalid, source: a))
        }
    }

    func testTwoSimilarCodesAreDifferentOfflineArtAndNotRemotePosters() throws {
        let source = try XCTUnwrap(URL(string: "https://source.invalid"))
        func race(_ middle: String) throws -> DropEvent {
            let id = try XCTUnwrap(UUID(uuidString: "abcdef00-0000-4000-8\(middle)-000000abcdef"))
            return DropEvent(id: id, title: "匿名车手体验日", team: nil, category: .other,
                location: "Suzuka", bookingStartTime: nil, bookingChannel: "", posterURL: "",
                accentHex: "#4433B4", summary: "", coverTitle: "", edition: "", timeZoneID: "Asia/Tokyo",
                announcedAt: nil, revision: 1, attributions: [
                    EventSource(sourceID: "test", sourceURL: source, observedAt: .distantPast)
                ], activityCategory: "themed_exhibition_collab")
        }
        let left = try race("001")
        var right = try race("002")
        let data = try snapshot([[left, right]])
        let rows = try PublishedSlab.read(editionData: data, source: "radar|https://source.invalid")
        XCTAssertEqual(Set(rows.map(\.id)).count, 2)
        let first = try XCTUnwrap(rows.first)
        let second = try XCTUnwrap(rows.last)
        XCTAssertNotEqual(first.plan, second.plan)
        XCTAssertEqual(first.plan, .generated(SlabCut(event: left)))
        XCTAssertEqual(SlabCut(event: left).mount, .ink)
        XCTAssertEqual(SlabCut(event: left).enamel, "4433B4")
        right.revision = 9
        right.startDate = "2027-04-18"
        XCTAssertEqual(SlabPlan(event: right), second.plan)
        right.activityCategory = "f1_arcade_event"
        XCTAssertEqual(SlabCut(event: right).mount, .lava)
        right.activityCategory = "driver_appearance"
        right.drivers = ["A", "B"]
        XCTAssertEqual(SlabCut(event: right).mount, .double)
        right.activityCategory = "race_weekend"
        let hidden = try snapshot([[right]])
        XCTAssertTrue(try PublishedSlab.read(editionData: hidden, source: "radar|https://source.invalid").isEmpty)
    }

    private func exhibition(_ edition: SlabEdition) throws -> DropEvent {
        let munich = edition == .munich
        let link = try XCTUnwrap(URL(string: munich ? "https://f1exhibition.com/munich/" :
            "https://www.silverstone.co.uk/news/christmas-silverstone-2026-7-festive-activities-enjoy-circuit"))
        return DropEvent(id: UUID(), title: munich ? "The Formula 1 Exhibition - Munich" : "Silverstone Museum Pop-Up",
            team: nil, category: munich ? .other : .popup, location: "", bookingStartTime: nil, bookingChannel: "",
            posterURL: "", accentHex: "77777D", summary: "", coverTitle: "", edition: "", timeZoneID: "",
            announcedAt: nil, revision: 1, startDate: munich ? "2026-07-31" : "2026-12-11",
            endDate: munich ? "2027-04-04" : "2026-12-31",
            attributions: [EventSource(sourceID: "test", sourceURL: link, observedAt: .distantPast)],
            activityCategory: "f1_exhibition", organizer: munich ? "The Formula 1 Exhibition" : "Silverstone",
            venue: munich ? "Pineapple Park (former Paketposthalle)" : "Christmas at Silverstone, Silverstone Circuit",
            announcementURL: link)
    }

    func testTwoExhibitionsRequireTheirOwnAnnouncementAndEdition() throws {
        for edition in [SlabEdition.munich, .silverstone] {
            let item = try exhibition(edition)
            XCTAssertEqual(SlabEdition.commissioned(for: item), edition)
            var changed = item
            changed.announcementURL = try exhibition(edition == .munich ? .silverstone : .munich).announcementURL
            XCTAssertNil(SlabEdition.commissioned(for: changed))
            changed = item
            changed.endDate = "2028-01-01"
            XCTAssertNil(SlabEdition.commissioned(for: changed))
            changed = item
            changed.attributions = []
            XCTAssertNil(SlabEdition.commissioned(for: changed))
            changed = item
            changed.revision = nil
            XCTAssertNil(SlabEdition.commissioned(for: changed))
        }
        let plates = SlabEdition.allCases
        XCTAssertEqual(Set(plates.map(\.varnish)).count, plates.count)
        XCTAssertEqual(try JSONDecoder().decode(SlabEdition.self, from: Data("\"slab-silver-v2\"".utf8)), .silver)
    }

    func testCutsIncludeTheUUIDSuffixAndSurviveOfflineDecoding() throws {
        var keys = Set<String>()
        var seeds = Set<Double>()
        for n in 0..<256 {
            let id = try XCTUnwrap(UUID(uuidString: String(format: "764E2901-D46A-4B48-95D2-7E8B2DB1%04X", n)))
            var row = DropEvent(id: id, title: "Garage", team: nil, category: .other, location: "",
                bookingStartTime: nil, bookingChannel: "", posterURL: "", accentHex: "77777D", summary: "",
                coverTitle: "", edition: "", timeZoneID: "", announcedAt: nil, revision: 1)
            let cut = SlabCut(event: row)
            XCTAssertEqual(cut.mount, .double)
            keys.insert(cut.key)
            seeds.insert(cut.tilt)
            let archived = try JSONEncoder().encode(cut)
            row.revision = 2
            row.bookingStatus = "closed"
            XCTAssertEqual(try JSONDecoder().decode(SlabCut.self, from: archived), SlabCut(event: row))
            row.activityCategory = "f1_exhibition"
            XCTAssertEqual(SlabCut(event: row).mount, .gold)
            row.activityCategory = "sponsor_activation"
            XCTAssertEqual(SlabCut(event: row).mount, .graphite)
        }
        XCTAssertEqual(keys.count, 256)
        XCTAssertGreaterThan(seeds.count, 240)
    }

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
