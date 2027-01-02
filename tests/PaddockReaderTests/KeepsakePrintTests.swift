import Foundation
import XCTest
@testable import PaddockReader

final class KeepsakePrintTests: XCTestCase {
    func testEventArtworkIsScopedToTheAnnouncementAndCannotBecomeATrackingLink() throws {
        let official = try XCTUnwrap(URL(string: "https://f1exhibition.com/munich/"))
        let photo = "https://f1exhibition.com/app/uploads/2026/01/hero%20munich.jpg"
        XCTAssertEqual(DropEvent.artworkDestination(photo, announcement: official)?.absoluteString, photo)
        let cdn = "https://cdn.sanity.io/images/fnx611yr/productionv2/"
        let hero = cdn + String(repeating: "a", count: 40) + "-2520x1080.jpg?rect=228,0,2064,1080&w=1200&h=628&auto=format"
        let team = URL(string: "https://www.williamsf1.com/w50live")
        XCTAssertNotNil(DropEvent.artworkDestination(hero, announcement: team))
        XCTAssertNil(DropEvent.artworkDestination(hero.replacingOccurrences(of: "fnx611yr", with: "another"), announcement: team))
        XCTAssertNil(DropEvent.artworkDestination(hero + "&code=secret", announcement: team))
        XCTAssertNil(DropEvent.artworkDestination(photo, announcement: nil))
        for bad in [hero, photo + "#code", photo + "?tracking", photo + "/%2e%2e/other.webp",
                    "https://f1exhibition.com@invalid.example/app/uploads/misleading.jpg",
                    "https://f1exhibition.com:444/app/uploads/foreign.png",
                    "https://f1exhibition.com/app/uploads/misleading.svg", "http://127.0.0.1/test.png"] {
            XCTAssertNil(DropEvent.artworkDestination(bad, announcement: official))
        }
    }

    func testArtworkChangeNeverReissuesOrRestylesTheMemory() throws {
        let id = UUID()
        let origin = try XCTUnwrap(URL(string: "https://www.silverstone.co.uk/events/club-event"))
        func listing(_ photo: String) -> DropEvent {
            DropEvent(id: id, title: "F1 Fan Festival", team: nil, category: .other, location: "London",
                      bookingStartTime: nil, bookingChannel: "", posterURL: photo, accentHex: "77777D", summary: "",
                      coverTitle: "", edition: "", timeZoneID: "Europe/London", announcedAt: nil, revision: 1,
                      attributions: [EventSource(sourceID: "organizer", sourceURL: origin, observedAt: .distantPast)],
                      announcementURL: origin)
        }
        let plain = listing("")
        var updated = listing("https://www.silverstone.co.uk/sites/default/files/events/hero.webp")
        XCTAssertNil(plain.remotePosterURL)
        XCTAssertNotNil(updated.remotePosterURL)
        XCTAssertEqual(SlabPlan(event: plain), SlabPlan(event: updated))
        XCTAssertTrue(updated.canPreviewSlab)
        XCTAssertFalse(updated.canCollectNow(at: .now))
        updated.publishedLifecycle = .cancelled
        XCTAssertNil(updated.remotePosterURL)
        XCTAssertFalse(updated.canPreviewSlab)
    }

    func testLightTracksTheScreenAxesAndPreservesImpulseInEveryOrientation() {
        let v = SIMD3(0.14, -0.18, 0.36)
        XCTAssertEqual(SlabAxes.homeLeft.screen(v), SIMD3(-0.18, -0.14, 0.36))
        XCTAssertEqual(SlabAxes.homeRight.screen(v), SIMD3(0.18, 0.14, 0.36))
        XCTAssertEqual(SlabAxes.homeRight.screen(SlabAxes.homeLeft.screen(v)), v)
        XCTAssertEqual(SlabAxes.inverted.screen(SlabAxes.inverted.screen(v)), v)
        for axes in SlabAxes.allCases {
            let axis = axes.screen(v)
            XCTAssertEqual(axis.z, v.z)
            XCTAssertEqual(hypot(axis.x, axis.y), hypot(v.x, v.y), accuracy: 1e-12)
        }
    }

    private func snapshot(_ pages: [[DropEvent]], saved: [DropEvent] = []) throws -> Data {
        let index = pages.map { RadarPage(events: $0) }
        return try JSONEncoder().encode(RadarSnapshot(pages: index, saved: saved))
    }

    @MainActor
    func testOneTapVisitHasAnExclusiveVenueCutoffAndFreezesOneCopy() async throws {
        let source = try XCTUnwrap(URL(string: "https://example.org/show"))
        var event = DropEvent(id: UUID(), title: "FanFest", team: nil, category: .popup,
            location: "Milan, Italy", bookingStartTime: nil, bookingChannel: "", posterURL: "",
            accentHex: "77777D", summary: "", coverTitle: "", edition: "", timeZoneID: "Europe/Rome",
            announcedAt: nil, revision: 1, startDate: "2027-02-18", endDate: "2027-02-20",
            attributions: [EventSource(sourceID: "organizer", sourceURL: source, observedAt: .distantPast)])
        let start = try XCTUnwrap(ISO8601DateFormatter().date(from: "2027-02-17T23:00:00Z"))
        let end = try XCTUnwrap(ISO8601DateFormatter().date(from: "2027-02-20T23:00:00Z"))
        XCTAssertFalse(event.canCollectNow(at: start.addingTimeInterval(-1)))
        XCTAssertTrue(event.canCollectNow(at: start))
        XCTAssertFalse(event.canCollectNow(at: end))
        let reader = Garage(editionData: try snapshot([[event]]), key: "radar|https://test.invalid")
        let bytes = Data("frozen".utf8)
        XCTAssertNil(reader.attendance)
        XCTAssertThrowsError(try reader.collectNow(event, at: start) { _ in throw CocoaError(.fileWriteUnknown) })
        XCTAssertNil(reader.attendance)
        var refreshed = event
        refreshed.posterURL = "https://example.org/cover.jpg"
        refreshed.bookingValidUntil = end
        XCTAssertNotEqual(refreshed, event)
        XCTAssertTrue(refreshed.hasSameVisitFacts(as: event))
        var changedOffer = refreshed
        changedOffer.officialBooking = "https://example.org/other-offer"
        XCTAssertFalse(changedOffer.hasSameVisitFacts(as: event))
        reader.editionData = try snapshot([[refreshed]])
        let first = try XCTUnwrap(reader.collectNow(event, at: start) { _ in bytes })
        XCTAssertEqual(first.cardEvent, event)
        XCTAssertEqual(first.localDate, "2027-02-18")
        XCTAssertNotNil(first.issueID)
        let second = try XCTUnwrap(reader.collectNow(event, at: end.addingTimeInterval(-1)) { _ in
            XCTFail("Taps and retries must not reprint"); return Data()
        })
        XCTAssertEqual(first, second)
        XCTAssertEqual(reader.attendance?.count, 1)
        XCTAssertEqual(MemoryChapter.months(reader.attendance ?? [], sample: false).first?.id, "2027-02")
        var stale = event
        stale.revision = 2
        stale.publishedLifecycle = .cancelled
        reader.editionData = try snapshot([[event]], saved: [stale])
        XCTAssertNil(try reader.collectNow(event, at: start) { _ in Data() })
        reader.editionData = try snapshot([[]], saved: [event])
        XCTAssertNil(try reader.collectNow(event, at: start) { _ in Data() })
        XCTAssertEqual(reader.attendance?.first?.printData, bytes)
        for state in [EventLifecycle.cancelled, .postponed, .completed] {
            event.publishedLifecycle = state
            XCTAssertFalse(event.canCollectNow(at: start))
        }
        event.publishedLifecycle = .scheduled
        event.knownUntilDate = event.endDate
        event.startDate = nil
        event.endDate = nil
        XCTAssertFalse(event.canCollectNow(at: start))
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

    func testPersonalDayIsLocalAndPastPrintsKeepTheirOriginalEncoding() throws {
        let event = try exhibition(.munich)
        let zone = try XCTUnwrap(TimeZone(identifier: "Europe/Berlin"))
        let visit = try XCTUnwrap(ISO8601DateFormatter().date(from: "2026-12-31T23:15:00Z"))
        var record = AttendanceRecord(eventID: event.id, attendedAt: visit, cardEvent: event, renderVersion: 4)
        record.setDate(visit, zone: zone)
        XCTAssertNil(record.personalPrintDay)
        record.renderVersion = AttendanceRecord.visitDayVersion
        XCTAssertNotEqual(record.personalPrintDay, event.startDate)
        XCTAssertEqual(record.personalPrintDay, "2027-01-01")
        let stored = try JSONDecoder().decode(AttendanceRecord.self, from: JSONEncoder().encode(record))
        XCTAssertEqual(stored.personalPrintDay, "2027-01-01")
        XCTAssertEqual(MemoryChapter.months([stored], sample: false).first?.id, "2027-01")
    }

    func testBackfillRespectsVenueDaysExactHoursAndLaterCancellation() throws {
        var event = try exhibition(.munich)
        let zone = try XCTUnwrap(TimeZone(identifier: "Europe/Berlin"))
        let begin = try XCTUnwrap(ISO8601DateFormatter().date(from: "2026-07-30T22:00:00Z"))
        let end = try XCTUnwrap(ISO8601DateFormatter().date(from: "2027-04-04T22:00:00Z"))
        XCTAssertFalse(event.permitsVisit(begin.addingTimeInterval(-1), at: end, in: zone))
        XCTAssertTrue(event.permitsVisit(begin, at: end, in: zone))
        XCTAssertTrue(event.permitsVisit(end.addingTimeInterval(-1), at: end, in: zone))
        XCTAssertFalse(event.permitsVisit(end, at: end, in: zone))
        XCTAssertFalse(event.permitsVisit(begin.addingTimeInterval(1), at: begin, in: zone))
        event.startsAt = begin.addingTimeInterval(3600)
        event.endsAt = begin.addingTimeInterval(7200)
        XCTAssertFalse(event.permitsVisit(begin, at: end, in: zone))
        XCTAssertFalse(event.permitsVisit(begin.addingTimeInterval(7200), at: end, in: zone))
        let within = begin.addingTimeInterval(5400)
        XCTAssertTrue(event.permitsVisit(within, at: end, in: zone))
        event.publishedLifecycle = .cancelled
        XCTAssertFalse(event.permitsVisit(within, at: end, in: zone))
        event.publishedLifecycle = .completed
        XCTAssertTrue(event.permitsVisit(within, at: end, in: zone))
    }

    @MainActor func testPushReconcilesNewArtworkAndWithdrawalWithoutAlteringMemories() async throws {
        let config = URLSessionConfiguration.ephemeral
        config.protocolClasses = [CardReplay.self]
        let session = URLSession(configuration: config)
        defer { session.invalidateAndCancel() }
        let endpoint = try RadarEndpoint("https://proofs.invalid")
        let client = HTTPFlowTracerClient(endpoint: endpoint, session: session, fromHint: true)
        let empty = RadarSnapshot(pages: [], saved: [], mappingVersion: 2, changeSequence: 0)
        let garage = Garage(editionData: try JSONEncoder().encode(empty), key: endpoint.cacheKey)
        func cards() throws -> [PublishedSlab] {
            try PublishedSlab.read(editionData: garage.editionData, source: garage.key)
        }
        let first = try await client.incremental(previous: empty)
        XCTAssertTrue(try cards().isEmpty)
        garage.editionData = try JSONEncoder().encode(first)
        let initial = try XCTUnwrap(cards().first)
        XCTAssertEqual(initial.event.title, "Silver Current")
        XCTAssertEqual(initial.event.revision, 2)
        XCTAssertEqual(initial.plan, .generated(SlabCut(event: initial.event)))
        XCTAssertEqual(SlabCut(event: initial.event).mount.vehicle, "slab-ink-car-v3")
        XCTAssertNil(garage.attendanceData)

        // Only explicit attendance creates a record. A later correction can
        // change a preview but must leave the archived event and month intact.
        garage.markAttended(initial.event.id, at: Date(timeIntervalSince1970: 1_767_225_600), event: initial.event)
        let original = try XCTUnwrap(garage.attendanceData)
        let revised = try await client.incremental(previous: first)
        garage.editionData = try JSONEncoder().encode(revised)
        let updated = try XCTUnwrap(cards().first)
        XCTAssertEqual(initial.id, updated.id)
        XCTAssertEqual(updated.event.title, "Apex Circuit")
        XCTAssertEqual(SlabCut(event: updated.event).mount.vehicle, "slab-lava-car-v3")
        XCTAssertNotEqual(updated.plan, initial.plan)
        let withdrawn = try await client.incremental(previous: revised)
        garage.editionData = try JSONEncoder().encode(withdrawn)
        XCTAssertTrue(try cards().isEmpty)
        XCTAssertEqual(garage.attendanceData, original)
        let recalled = try XCTUnwrap(MemoryChapter.months(garage.attendance ?? [], sample: false).first)
        XCTAssertEqual(recalled.id, "2026-01")
        let frozen = try XCTUnwrap(recalled.records.first?.cardEvent)
        XCTAssertEqual(frozen.title, "Silver Current")
        XCTAssertEqual(SlabPlan(event: frozen), initial.plan)
    }

    func testTwoSimilarCodesAreDifferentOfflineArtAndNotRemotePosters() throws {
        let source = try XCTUnwrap(URL(string: "https://source.invalid"))
        func race(_ middle: String, poster: String = "") throws -> DropEvent {
            let id = try XCTUnwrap(UUID(uuidString: "abcdef00-0000-4000-8\(middle)-000000abcdef"))
            return DropEvent(id: id, title: "赛车工程体验日", team: nil, category: .other,
                location: "Suzuka", bookingStartTime: nil, bookingChannel: "", posterURL: poster,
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
        let vehiclePlan = SlabPlan(event: right)
        XCTAssertNotNil(SlabCut(event: right).mount.vehicle)
        right.drivers = ["A", "B"]
        XCTAssertEqual(SlabPlan(event: right), vehiclePlan)
        var remote = try race("002", poster: "https://example.invalid/unreviewed.png")
        remote.activityCategory = "driver_appearance"
        XCTAssertEqual(SlabPlan(event: remote), vehiclePlan)
        right.activityCategory = "race_weekend"
        let hidden = try snapshot([[right]])
        XCTAssertTrue(try PublishedSlab.read(editionData: hidden, source: "radar|https://source.invalid").isEmpty)
    }

    func testOptInFinishesKeepTheFiveApprovedPlatesAndOldPhotoKeys() throws {
        XCTAssertNil(SlabFinish.finish(for: SlabEdition.munich))
        for mount in [SlabCut.Mount.double, .gold, .graphite, .ink] {
            XCTAssertNil(SlabFinish.finish(for: mount))
        }
        XCTAssertEqual(SlabFinish.finish(for: SlabCut.Mount.lava), .apex)
        XCTAssertEqual(SlabFinish.finish(for: SlabEdition.silverstone), .silverstone)
        let keys = ["studio-champions", "studio-city", "studio-night"]
        let masters = ["studio-champions", "slab-city-v3", "studio-night"]
        let studies = ["slab-crown-v4", "slab-shanghai-v4", "slab-start-v4"]
        for index in keys.indices {
            XCTAssertEqual(SlabEdition.photograph(for: keys[index]), masters[index])
            let treatment = try XCTUnwrap(SlabFinish.concept(for: keys[index]))
            let asset = try XCTUnwrap(treatment.conceptPhoto)
            XCTAssertEqual(asset, studies[index])
            XCTAssertEqual(SlabEdition.photograph(for: asset), asset)
        }
        XCTAssertNil(SlabFinish.concept(for: nil))
        XCTAssertNil(SlabFinish.concept(for: "https://example.invalid/studio-night"))
        XCTAssertEqual(Set(SlabEdition.allCases.compactMap { SlabFinish.finish(for: $0) }).count, 7)
        XCTAssertEqual(SlabFinish.allCases.map(\.rawValue), [1, 2, 3, 5, 10, 11, 12, 13, 14, 15, 16])
        for finish in SlabFinish.allCases {
            let data = try JSONEncoder().encode(finish)
            XCTAssertEqual(try JSONDecoder().decode(SlabFinish.self, from: data), finish)
        }
    }

    func testArchivedPlatesResolveOnlyReviewedStillLifeAndVehiclePhotos() {
        for edition in SlabEdition.allCases {
            XCTAssertNotNil(SlabEdition.photograph(for: edition.rawValue))
        }
        XCTAssertEqual(SlabEdition.photograph(for: SlabEdition.silver.rawValue), "slab-silver-v3")
        XCTAssertEqual(SlabEdition.photograph(for: SlabEdition.klcc.rawValue), "slab-klcc-v3")
        XCTAssertEqual(SlabEdition.photograph(for: "studio-city"), "slab-city-v3")
        XCTAssertNil(SlabEdition.photograph(for: "unreviewed"))
        XCTAssertNil(SlabEdition.photograph(for: "https://example.invalid/unreviewed.png"))
        XCTAssertEqual(SlabCut.Mount.ink.vehicle, "slab-ink-car-v3")
        XCTAssertEqual(SlabCut.Mount.lava.vehicle, "slab-lava-car-v3")
        XCTAssertEqual(Set(SlabCut.Pair.allCases.map(\.rawValue)),
                       Set(["slab-pair0-v3", "slab-pair1-v3", "slab-pair2-v3"]))
    }

    func testArcadeArrivalsChooseDistinctStableScreensFromTheirOwnIDs() throws {
        func arrival(id: String, poster: String = "") throws -> DropEvent {
            let uuid = try XCTUnwrap(UUID(uuidString: id))
            return DropEvent(id: uuid, title: "Apex Circuit", team: nil, category: .other,
                location: "", bookingStartTime: nil, bookingChannel: "", posterURL: poster,
                accentHex: "77777D", summary: "", coverTitle: "", edition: "", timeZoneID: "",
                announcedAt: nil, revision: 1, activityCategory: "f1_arcade_event")
        }
        let study = SlabCut(event: try arrival(id: "00000000-00CA-4000-8000-000000000010"))
        XCTAssertEqual(study.trackScreen, .dots)
        let expected: [SlabCut.TrackScreen] = [.chequered, .chequered, .dots, .pinstripe, .pinstripe,
                                               .chequered, .chequered, .chequered, .pinstripe, .dots, .dots, .dots]
        var keys = Set<String>()
        var placements = Set<[Double]>()
        for (i, screen) in expected.enumerated() {
            let id = String(format: "ABCDEF00-0000-4000-8%03X-000000ABCDEF", UInt32(i + 1))
            let original = SlabCut(event: try arrival(id: id))
            XCTAssertEqual(original.mount, .lava)
            XCTAssertEqual(original.trackScreen, screen)
            keys.insert(original.key)
            placements.insert([original.tilt, original.pitch, original.register])
            let archived = try JSONEncoder().encode(original)
            var event = try arrival(id: id, poster: "https://example.invalid/remote.jpg")
            event.revision = 13
            event.drivers = ["Sample"]
            XCTAssertEqual(SlabPlan(event: event), .generated(original))
            let restored = try JSONDecoder().decode(SlabCut.self, from: archived)
            XCTAssertEqual(restored, original)
            XCTAssertEqual(restored.trackScreen, screen)
        }
        XCTAssertEqual(keys.count, expected.count)
        XCTAssertEqual(placements.count, expected.count)
    }

    func testVehicleColourUsesEventEnamelAndOlderPrintsKeepTheOriginalPaint() throws {
        let id = UUID()
        func paint(_ team: TeamLivery?, accent: String = "00FF00", sample: Bool = false) -> SlabCut {
            let row = DropEvent(id: id, title: "Apex", team: team, category: .other,
                location: "", bookingStartTime: nil, bookingChannel: "", posterURL: "",
                accentHex: accent, summary: "", coverTitle: "", edition: "", timeZoneID: "",
                announcedAt: nil, revision: sample ? nil : 1, activityCategory: "f1_arcade_event")
            return SlabCut(event: row)
        }
        let red = paint(.ferrari)
        XCTAssertEqual(try XCTUnwrap(red.paintRotation), -28, accuracy: 0.01)
        XCTAssertEqual(try XCTUnwrap(paint(nil).paintRotation), 92, accuracy: 0.01)
        XCTAssertNil(paint(nil, accent: "#AEAEAE").paintRotation)
        XCTAssertNil(paint(nil, sample: true).paintRotation)
        let data = try JSONEncoder().encode(red)
        XCTAssertEqual(try JSONDecoder().decode(SlabCut.self, from: data), red)
        var old = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
        old.removeValue(forKey: "paintRotation")
        let frozen = try JSONDecoder().decode(SlabCut.self, from: JSONSerialization.data(withJSONObject: old))
        XCTAssertNil(frozen.paintRotation)
        XCTAssertEqual(frozen.mount, red.mount)
        XCTAssertEqual(frozen.key, red.key)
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
        var subjects = Set<SlabCut.Pair>()
        var gratings = Set<SIMD3<Float>>()
        for n in 0..<256 {
            let id = try XCTUnwrap(UUID(uuidString: String(format: "764E2901-D46A-4B48-95D2-7E8B2DB1%04X", n)))
            var row = DropEvent(id: id, title: "Garage", team: nil, category: .other, location: "",
                bookingStartTime: nil, bookingChannel: "", posterURL: "", accentHex: "77777D", summary: "",
                coverTitle: "", edition: "", timeZoneID: "", announcedAt: nil, revision: 1)
            let cut = SlabCut(event: row)
            XCTAssertEqual(cut.mount, .double)
            subjects.insert(try XCTUnwrap(cut.pair))
            gratings.insert(cut.grating)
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
        XCTAssertEqual(subjects, Set(SlabCut.Pair.allCases))
        XCTAssertEqual(gratings.count, 256)
    }

    func testOlderInlaysAndDesignProofsRetainTheOriginalGrating() throws {
        var event = DropEvent(id: UUID(), title: "Paddock", team: nil, category: .other, location: "",
            bookingStartTime: nil, bookingChannel: "", posterURL: "", accentHex: "77777D", summary: "",
            coverTitle: "", edition: "", timeZoneID: "", announcedAt: nil)
        let proof = SlabCut(event: event)
        XCTAssertNil(proof.pair)
        XCTAssertEqual(proof.grating, SIMD3<Float>(0, 1, 0))
        event.revision = 1
        let issued = SlabCut(event: event)
        XCTAssertNotNil(issued.pair)
        let data = try JSONEncoder().encode(issued)
        var old = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
        old.removeValue(forKey: "pair")
        let restored = try JSONDecoder().decode(SlabCut.self, from: JSONSerialization.data(withJSONObject: old))
        XCTAssertEqual(restored, proof)
        event.activityCategory = "f1_arcade_event"
        XCTAssertNil(SlabCut(event: event).pair)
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

/// A stateless, in-process transport for the production delta reader. An
/// unknown ID must first be looked up in the index. Its first title and
/// unreviewed remote poster must never supply a local plate.
private final class CardReplay: URLProtocol {
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func stopLoading() {}

    override func startLoading() {
        do {
            guard let url = request.url, url.host == "proofs.invalid",
                  request.value(forHTTPHeaderField: "X-Paddock-Refresh") == "stream",
                  let reply = HTTPURLResponse(url: url, statusCode: 200, httpVersion: nil, headerFields: nil)
            else { throw URLError(.badURL) }
            let index = url.path == "/v1/events"
            let cursor = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems?
                .first(where: { $0.name == "since_seq" })?.value
            let version: Int
            if index { version = 2 }
            else if url.path == "/v1/events/changes", let cursor, let n = Int(cursor), (0...2).contains(n) {
                version = [1, 3, 4][n]
            } else { throw URLError(.unsupportedURL) }
            let row: [String: Any] = [
                "id": "DD2144AC-E4D7-45AF-9758-52BD139DC341", "revision": version, "kind": "other",
                "title": version == 1 ? "Pending" : version == 2 ? "Silver Current" : "Apex Circuit",
                "activity_category": version == 2 ? "themed_exhibition_collab" : "f1_arcade_event",
                "poster_url": "https://art.invalid/unreviewed.jpg", "time_zone": "UTC",
                "lifecycle": version == 4 ? "cancelled" : "scheduled",
                "sources": [["source_id": "fixture", "source_url": "https://proofs.invalid/item",
                             "observed_at": "2026-01-01T00:00:00Z"]]
            ]
            let seq = version == 1 ? 1 : version - 1
            let change: [String: Any] = ["seq": seq, "event": row]
            let body: [String: Any] = index ? ["items": [row], "next_cursor": NSNull()] :
                ["items": [change], "next_seq": seq, "has_more": false]
            let data = try JSONSerialization.data(withJSONObject: body)
            client?.urlProtocol(self, didReceive: reply, cacheStoragePolicy: .notAllowed)
            client?.urlProtocol(self, didLoad: data)
            client?.urlProtocolDidFinishLoading(self)
        } catch { client?.urlProtocol(self, didFailWithError: error) }
    }
}
