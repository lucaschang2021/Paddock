import Foundation
import XCTest
@testable import PaddockReader

final class IntelligenceAlertsTests: XCTestCase {
    private let now = Date(timeIntervalSince1970: 1_800_000_000)
    private let source = "radar|https://reader.invalid"
    private let id = UUID()

    private func activity(_ revision: Int? = 1, id other: UUID? = nil,
                          lifecycle: EventLifecycle = .scheduled, announced: Date? = nil,
                          category: EventCategory = .popup) -> DropEvent {
        let attribution = EventSource(sourceID: "muse-instagram-cloud",
                                      sourceURL: URL(string: "https://source.invalid/f1")!,
                                      observedAt: now.addingTimeInterval(-5))
        return DropEvent(id: other ?? id, title: "Test pop-up", team: nil, category: category,
                         location: "Suzuka", bookingStartTime: nil, bookingChannel: "https://channel.invalid",
                         posterURL: "", accentHex: "FFFFFF", summary: "Public event",
                         coverTitle: "Test", edition: "", timeZoneID: "Asia/Tokyo", announcedAt: announced,
                         revision: revision, publishedLifecycle: lifecycle,
                         startDate: "2099-03-28", endDate: "2099-03-30",
                         attributions: [attribution], venue: "Hall 1", bookingStatus: "announced")
    }

    private func baseline(_ activities: [DropEvent] = []) -> IntelligenceAlertLedger {
        var ledger = IntelligenceAlertLedger(readerKey: source, enabledAt: now.addingTimeInterval(-120))
        ledger.record(activities, at: now.addingTimeInterval(-60))
        return ledger
    }

    private func opened(_ revision: Int = 2) -> DropEvent {
        var event = activity(revision)
        event.bookingStatus = "open"
        event.officialBooking = "https://official.invalid/book"
        return event
    }

    func testVisibleArrivalFromLaterPageCanLeadWithoutRewritingTheIndex() {
        let old = [activity(), activity(id: UUID()), activity(id: UUID())]
        let fresh = activity(id: UUID())
        let visible = old + [fresh]
        let id = DiscoverHighlights.added(previous: old, visible: visible, selected: old[0].id,
                                          current: nil, browsing: false, at: now)
        XCTAssertEqual(id, fresh.id)
        XCTAssertEqual(DiscoverHighlights.picks(visible, first: id).map(\.id), [fresh.id, old[0].id])
        XCTAssertEqual(DiscoverHighlights.picks(old, first: id), Array(old.prefix(2)))
        XCTAssertEqual(DiscoverHighlights.picks([fresh], first: id), [fresh])
        XCTAssertEqual(visible.last?.id, fresh.id)
        XCTAssertNil(DiscoverHighlights.added(previous: old, visible: visible, selected: old[1].id,
                                              current: nil, browsing: false, at: now))
        XCTAssertNil(DiscoverHighlights.added(previous: old, visible: visible, selected: old[0].id,
                                              current: nil, browsing: true, at: now))
    }

    func testDiscoverDoesNotSpotlightReloadsRetiredRevisionsOrFilteredItems() {
        let old = [activity()]
        let freshID = UUID()
        var unsupported = activity(id: freshID)
        unsupported.attributions = []
        var ended = activity(id: freshID)
        ended.endDate = "2001-01-01"
        let invalid = [activity(2), activity(nil, id: freshID), activity(2, id: freshID),
                       activity(id: freshID, lifecycle: .cancelled),
                       activity(id: freshID, category: .raceWeekend), unsupported, ended]
        for visible in [old, [], old + invalid] {
            XCTAssertNil(DiscoverHighlights.added(previous: old, visible: visible, selected: nil,
                                                  current: nil, browsing: false, at: now))
        }
        XCTAssertNil(DiscoverHighlights.added(previous: [], visible: old, selected: nil,
                                              current: nil, browsing: false, at: now))
    }

    func testFirstSuccessfulReadIsQuietAndAnEmptyBaselineIsValid() {
        var ledger = IntelligenceAlertLedger(readerKey: source, enabledAt: now.addingTimeInterval(-10))
        XCTAssertTrue(ledger.plan([activity()], watched: [], now: now).isEmpty)
        ledger.record([], at: now)
        let result = ledger.plan([activity()], watched: [], now: now)
        XCTAssertEqual(result.map(\.kind.rawValue), ["event_created"])
        ledger.record([activity()], at: now)
        ledger.record([], at: now)
        XCTAssertTrue(ledger.plan([activity()], watched: [], now: now).isEmpty)
    }

    func testCooldownAndRevisionPersistWithoutPrivateOrBookingMaterial() throws {
        var ledger = baseline([opened()])
        ledger.retryAfter = now.addingTimeInterval(1800)
        let data = try JSONEncoder().encode(ledger)
        let raw = String(decoding: data, as: UTF8.self)
        XCTAssertFalse(raw.contains("official.invalid"))
        XCTAssertFalse(raw.contains("source.invalid"))
        XCTAssertFalse(raw.contains("channel.invalid"))
        let restored = try JSONDecoder().decode(IntelligenceAlertLedger.self, from: data)
        XCTAssertEqual(restored.readerKey, source)
        XCTAssertEqual(restored.retryAfter, ledger.retryAfter)
        XCTAssertEqual(restored.revision(for: id), 2)
        XCTAssertTrue(restored.plan([activity(1)], watched: [id], now: now).isEmpty)
    }

    func testNoHistorySpamFromOldAnnouncementsSamplesOrRaceWeekends() {
        var unsourced = activity(id: UUID())
        unsourced.attributions = []
        var old = activity(id: UUID(), announced: now.addingTimeInterval(-86_401))
        old.verifiedAt = now
        var race = activity(id: UUID())
        race.activityCategory = "race_weekend"
        var ended = activity(id: UUID())
        ended.endsAt = now.addingTimeInterval(-1)
        var historic = activity(id: UUID())
        historic.startDate = "2020-01-01"
        historic.endDate = nil
        let candidates = [old, unsourced, race, ended, historic, activity(nil), activity(0, id: UUID()),
                          activity(id: UUID(), category: .raceWeekend),
                          activity(id: UUID(), lifecycle: .postponed),
                          activity(id: UUID(), lifecycle: .cancelled),
                          activity(id: UUID(), lifecycle: .completed),
                          activity(id: UUID(), announced: now.addingTimeInterval(3600))]
        XCTAssertTrue(baseline().plan(candidates, watched: [], now: now).isEmpty)
    }

    func testOnlyLatestRevisionAndOneKindPerEvent() {
        let cancelled = activity(4, lifecycle: .cancelled)
        let ledger = baseline([activity()])
        let result = ledger.plan([opened(), cancelled, activity(3, lifecycle: .postponed), cancelled],
                                 watched: [id], now: now)
        XCTAssertEqual(result.map(\.kind.rawValue), ["event_cancelled"])
        XCTAssertEqual(result.first?.revision, 4)
        XCTAssertTrue(ledger.plan([cancelled], watched: [], now: now).isEmpty)
        let seen = baseline([cancelled])
        XCTAssertTrue(seen.plan([activity(5, lifecycle: .cancelled)], watched: [id], now: now).isEmpty)
    }

    func testPostponementAndNewDatesHavePriorityOverTicketChanges() {
        let delayed = activity(2, lifecycle: .postponed)
        var rescheduled = opened(3)
        rescheduled.startDate = "2099-03-29"
        XCTAssertEqual(baseline([activity()]).plan([delayed], watched: [id], now: now)
            .map(\.kind.rawValue), ["event_postponed"])
        XCTAssertEqual(baseline([delayed]).plan([rescheduled], watched: [id], now: now)
            .map(\.kind.rawValue), ["schedule_revised"])
        let other = activity(id: UUID())
        let batch = baseline([activity()]).plan([other, rescheduled], watched: [id], now: now)
        XCTAssertEqual(batch.map(\.kind), [.scheduleRevised, .newEvent])
    }

    func testItineraryVenueAndEndChangesRequireWatch() {
        let ledger = baseline([activity()])
        var moved = activity(2)
        moved.venue = "Hall 3"
        var endsLater = activity(2)
        endsLater.endDate = "2099-03-31"
        for changed in [moved, endsLater] {
            XCTAssertTrue(ledger.plan([changed], watched: [], now: now).isEmpty)
            XCTAssertEqual(ledger.plan([changed], watched: [id], now: now).map(\.kind), [.scheduleRevised])
        }
        XCTAssertTrue(ledger.plan([activity(2)], watched: [id], now: now).isEmpty)
    }

    func testKnownUntilRevisionAlertsOnlyWatchersAndStopsAtVenueMidnight() {
        var initial = activity()
        initial.startDate = nil
        initial.endDate = nil
        initial.knownUntilDate = "2099-03-30"
        let ledger = baseline([initial])
        var revised = initial
        revised.knownUntilDate = "2099-03-31"
        revised.revision = 2
        XCTAssertTrue(ledger.plan([revised], watched: [], now: now).isEmpty)
        XCTAssertEqual(ledger.plan([revised], watched: [id], now: now).map(\.kind), [.scheduleRevised])
        XCTAssertTrue(ledger.plan([revised], watched: [id], now: .distantFuture).isEmpty)
    }

    func testOfficialBookingOnlyAndNoDuplicateWithTimedReminder() {
        let ledger = baseline([activity()])
        let event = opened()
        XCTAssertEqual(ledger.plan([event], watched: [], now: now).map(\.kind.rawValue), ["booking_opened"])
        XCTAssertTrue(ledger.plan([event], watched: [id], reminded: [id], now: now).isEmpty)
        var reopened = event
        reopened.bookingStatus = "reopened"
        XCTAssertEqual(ledger.plan([reopened], watched: [], now: now).map(\.kind.rawValue), ["booking_reopened"])
        reopened.revision = 3
        XCTAssertTrue(baseline([event]).plan([reopened], watched: [], now: now).isEmpty)
        for status in ["closed", "sold_out", "announced", "waitlist", "unknown"] {
            var unavailable = event
            unavailable.bookingStatus = status
            XCTAssertTrue(ledger.plan([unavailable], watched: [id], now: now).isEmpty)
        }
        for unsafe: String? in [nil, "http://untrusted.invalid", "https://user@host.invalid",
                                "https://127.0.0.1/book", "https://localhost/book",
                                "https://tickets.invalid:8443/", "https://[::1]/book",
                                "https://www.instagram.com/p/example", "https://v.douyin.com/1"] {
            var absent = event
            absent.officialBooking = unsafe
            XCTAssertTrue(ledger.plan([absent], watched: [id], now: now).isEmpty)
            var verified = event
            verified.revision = 3
            let unverified = baseline([absent])
            XCTAssertEqual(unverified.plan([verified], watched: [], now: now).map(\.kind), [.bookingOpened])
            XCTAssertTrue(baseline([verified]).plan([verified], watched: [], now: now).isEmpty)
        }
    }

    func testForegroundDetailRevisionWinsOverOlderBackgroundRead() {
        var ledger = baseline([activity()])
        let page = RadarPage(cursor: nil, nextCursor: nil, tag: "first", events: [activity(2)])
        let snapshot = RadarSnapshot(pages: [page], saved: [activity(6)], refreshedAt: now,
                                     mappingVersion: 2)
        ledger.includeForeground(snapshot)
        ledger.record([activity(4)], at: now.addingTimeInterval(-1))
        XCTAssertEqual(ledger.revision(for: id), 6)
        XCTAssertEqual(ledger.checkedAt, now)
        XCTAssertTrue(ledger.plan([activity(5, lifecycle: .cancelled)], watched: [id], now: now).isEmpty)
    }

    func testReenablingDoesNotNotifyFromAStaleForegroundCheckpoint() {
        var ledger = IntelligenceAlertLedger(readerKey: source, enabledAt: now)
        let page = RadarPage(cursor: nil, nextCursor: nil, tag: nil, events: [activity()])
        ledger.includeForeground(RadarSnapshot(pages: [page], saved: [activity(8)],
                                refreshedAt: now.addingTimeInterval(-3600), mappingVersion: 2))
        XCTAssertNil(ledger.checkedAt)
        XCTAssertTrue(ledger.plan([opened()], watched: [], now: now).isEmpty)
        ledger.record([activity(4)], at: now)
        XCTAssertEqual(ledger.revision(for: id), 8)
        XCTAssertTrue(ledger.plan([activity(6, lifecycle: .cancelled)], watched: [id], now: now).isEmpty)
    }

    func testFailedRequestsCanBeRetriedWithoutReplayingAcceptedChanges() {
        var ledger = baseline([activity()])
        let current = [opened(), activity(id: UUID())]
        ledger.record(current, at: now, deferring: [id])
        XCTAssertEqual(ledger.plan(current, watched: [], now: now).map(\.eventID), [id])
        ledger.record(current, at: now)
        XCTAssertTrue(ledger.plan(current, watched: [], now: now).isEmpty)
    }

    func testNotificationCarriesReaderBoundNavigationDataOnly() throws {
        let alert = try XCTUnwrap(baseline([activity()]).plan([opened()], watched: [], now: now).first)
        XCTAssertEqual(alert.userInfo.count, 4)
        XCTAssertEqual(alert.userInfo["reader_key"] as? String, source)
        XCTAssertEqual(alert.userInfo["event_id"] as? String, id.uuidString.lowercased())
        XCTAssertEqual(alert.userInfo["revision"] as? Int, 2)
        XCTAssertEqual(alert.userInfo["kind"] as? String, "booking_opened")
        XCTAssertFalse(alert.id.contains(".reminder."))
        var other = IntelligenceAlertLedger(readerKey: "radar|https://another.invalid", enabledAt: now)
        other.record([activity()], at: now)
        let second = try XCTUnwrap(other.plan([opened()], watched: [], now: now).first)
        XCTAssertNotEqual(alert.id, second.id)
    }

    private func notice(_ revision: Int = 1, event: UUID? = nil, tap: Bool = false) throws -> RadarNotice {
        let fields: [AnyHashable: Any] = ["event_id": (event ?? id).uuidString.lowercased(),
                                         "revision": revision, "kind": "event_created", "paddock": 1]
        return try XCTUnwrap(RadarNotice(fields, readerKey: source, remote: true, opened: tap))
    }

    func testOnlyPermanentRegistrationRejectionRequiresPairing() {
        for status in [403, 410] {
            XCTAssertEqual(RadarEnrollmentResponse(status: status, registering: true), .pairingRequired)
            XCTAssertEqual(RadarEnrollmentResponse(status: status, registering: false), .unconfirmed)
        }
        for status in [200, 401, 408, 409, 429, 500, 502, 503] {
            XCTAssertEqual(RadarEnrollmentResponse(status: status, registering: true), .unconfirmed)
        }
        for registering in [true, false] {
            XCTAssertEqual(RadarEnrollmentResponse(status: 204, registering: registering), .confirmed)
        }
    }

    func testColdTapWaitsForItsOwnVerifiedRevision() throws {
        var inbox = RadarNoticeInbox()
        let tap = try notice(2, tap: true)
        inbox.receive(tap)
        let original = try XCTUnwrap(inbox.next)
        inbox.bind(source)
        XCTAssertEqual(inbox.next, original)
        XCTAssertNil(inbox.pendingOpen)
        inbox.finish(original, confirmedEvents: [activity(1)])
        XCTAssertNil(inbox.pendingOpen)
        inbox.confirm([activity(2)], readerKey: source + "/unrelated")
        XCTAssertNil(inbox.pendingOpen)
        inbox.confirm([activity(3, lifecycle: .cancelled)], readerKey: source)
        XCTAssertEqual(inbox.pendingOpen, tap)
        inbox.consumed(tap)
        XCTAssertNil(inbox.pendingOpen)
        inbox.confirm([activity(4)], readerKey: source)
        XCTAssertNil(inbox.pendingOpen)
    }

    func testOldBannerAfterCancellationCannotOpenLaggingReplica() throws {
        var inbox = RadarNoticeInbox()
        let old = try notice(1, tap: true)
        let updated = try notice(3, tap: true)
        XCTAssertTrue(inbox.receive(try notice(3)))
        XCTAssertTrue(inbox.receive(old))
        let tap = try XCTUnwrap(inbox.next)
        XCTAssertEqual(tap.notice, updated)
        XCTAssertFalse(inbox.receive(old))
        inbox.finish(tap, confirmedEvents: [activity(1)])
        XCTAssertNil(inbox.next)
        XCTAssertNil(inbox.pendingOpen)
        inbox.confirm([activity(2)], readerKey: source)
        XCTAssertNil(inbox.pendingOpen)
        inbox.confirm([activity(3, lifecycle: .cancelled)], readerKey: source)
        XCTAssertEqual(inbox.pendingOpen, updated)
        XCTAssertNil(inbox.pendingOpen?.visibleEvent(in: [activity(1)], currentReader: source))
    }

    func testSameEventUpdateSupersedesInFlightFailedAndUnconsumedTap() throws {
        for state in ["reading", "failed", "ready"] {
            var inbox = RadarNoticeInbox()
            inbox.receive(try notice(1, tap: true))
            let old = try XCTUnwrap(inbox.next)
            if state == "failed" { inbox.finish(old, confirmedEvents: nil) }
            if state == "ready" {
                inbox.finish(old, confirmedEvents: [activity(1)])
                XCTAssertNotNil(inbox.pendingOpen)
            }
            XCTAssertTrue(inbox.receive(try notice(3)))
            let retry = try XCTUnwrap(inbox.next)
            XCTAssertNotEqual(old.id, retry.id)
            XCTAssertTrue(retry.notice.opened)
            XCTAssertEqual(retry.notice.revision, 3)
            inbox.finish(old, confirmedEvents: [activity(1)])
            XCTAssertNil(inbox.pendingOpen)
            inbox.finish(retry, confirmedEvents: [activity(3, lifecycle: .cancelled)])
            XCTAssertEqual(inbox.pendingOpen, retry.notice)
            XCTAssertNil(inbox.next)
        }
    }

    func testRepeatedForegroundNoticeDoesNotRestartOrPresentTwice() throws {
        var inbox = RadarNoticeInbox()
        let foreground = try notice(2)
        XCTAssertTrue(inbox.receive(foreground))
        let first = try XCTUnwrap(inbox.next)
        XCTAssertFalse(inbox.receive(foreground))
        XCTAssertFalse(inbox.receive(try notice(1)))
        XCTAssertEqual(inbox.next, first)
        inbox.finish(first, confirmedEvents: nil)
        XCTAssertFalse(inbox.receive(foreground))
        let retry = try XCTUnwrap(inbox.next)
        XCTAssertNotEqual(retry.id, first.id)
        inbox.finish(retry, confirmedEvents: [activity(2)])
        XCTAssertNil(inbox.pendingOpen)
        XCTAssertTrue(inbox.receive(try notice(3)))
    }

    func testTapSurvivesLaterForegroundChangeEvenIfFirstReadFailed() throws {
        var inbox = RadarNoticeInbox()
        let tap = try notice(2, tap: true)
        let other = UUID()
        inbox.receive(tap)
        let request = try XCTUnwrap(inbox.next)
        XCTAssertTrue(inbox.receive(try notice(event: other)))
        XCTAssertEqual(inbox.next, request)
        inbox.finish(request, confirmedEvents: nil)
        XCTAssertNil(inbox.pendingOpen)
        let next = try XCTUnwrap(inbox.next)
        XCTAssertEqual(next.notice.eventID, other)
        inbox.finish(next, confirmedEvents: [activity(2), activity(id: other)])
        XCTAssertEqual(inbox.pendingOpen, tap)
        XCTAssertNil(inbox.next)
    }

    func testRetrySameTapGetsFreshWorkAndIgnoresTheFirstRead() throws {
        var inbox = RadarNoticeInbox()
        let tap = try notice(tap: true)
        inbox.receive(tap)
        let failed = try XCTUnwrap(inbox.next)
        inbox.finish(failed, confirmedEvents: nil)
        XCTAssertTrue(inbox.receive(tap))
        let retry = try XCTUnwrap(inbox.next)
        XCTAssertNotEqual(retry.id, failed.id)
        inbox.finish(failed, confirmedEvents: [activity()])
        XCTAssertNil(inbox.pendingOpen)
        XCTAssertEqual(inbox.next, retry)
        inbox.finish(retry, confirmedEvents: [activity()])
        XCTAssertEqual(inbox.pendingOpen, tap)
    }

    func testResumeRetriesTapButNewReaderOrNewTapCancelsOldIntent() throws {
        var inbox = RadarNoticeInbox()
        let first = try notice(tap: true)
        inbox.receive(first)
        let failed = try XCTUnwrap(inbox.next)
        inbox.finish(failed, confirmedEvents: nil)
        inbox.bind(source)
        let resumed = try XCTUnwrap(inbox.next)
        XCTAssertEqual(resumed.notice, first)
        XCTAssertNotEqual(resumed.id, failed.id)
        let second = try notice(event: UUID(), tap: true)
        inbox.receive(second)
        inbox.finish(resumed, confirmedEvents: [activity()])
        XCTAssertNil(inbox.pendingOpen)
        XCTAssertEqual(inbox.next?.notice, second)
        inbox.bind(source + "/other")
        XCTAssertNil(inbox.next)
        XCTAssertFalse(inbox.receive(first))
        inbox.bind(source)
        XCTAssertNil(inbox.next)
        XCTAssertNil(inbox.pendingOpen)
    }

    func testDelistingWithdrawsOnlyMissingTimersAndDoesNotReplayAnAlert() {
        let stillListed = UUID()
        let other = activity(2, id: stillListed)
        var ledger = baseline([opened(), other])
        let first = RadarPage(cursor: nil, nextCursor: "tail", tag: nil, events: [])
        let last = RadarPage(cursor: "tail", nextCursor: nil, tag: nil, events: [other])
        let snapshot = RadarSnapshot(pages: [first, last], saved: [], mappingVersion: 2, lastFullRead: now)
        for kind in ["booking", "occurrence"] {
            let removed = ledger.withdrawnReminders(in: snapshot, for: source, requestedAt: now,
                                                    watching: [id, stillListed]) { _ in (kind, 2) }
            XCTAssertEqual(removed, [id])
        }
        XCTAssertTrue(ledger.plan(snapshot.events, watched: [id], now: now).isEmpty)
        ledger.record(snapshot.events, at: now)
        XCTAssertTrue(ledger.plan([opened(), other], watched: [id], now: now).isEmpty)
        XCTAssertTrue(ledger.withdrawnReminders(in: snapshot, for: source, requestedAt: now,
                                               watching: [id]) { _ in nil }.isEmpty)
    }

    func testOnlyFreshCompleteSuccessfulIndexCanWithdrawTimers() {
        let ledger = baseline([activity()])
        let empty = RadarPage(cursor: nil, nextCursor: nil, tag: nil, events: [])
        let first = RadarPage(cursor: nil, nextCursor: "tail", tag: nil, events: [])
        let gap = RadarPage(cursor: "wrong", nextCursor: nil, tag: nil, events: [])
        func removed(_ pages: [RadarPage], read: Date?) -> Set<UUID> {
            let snapshot = RadarSnapshot(pages: pages, saved: [], mappingVersion: 2, lastFullRead: read)
            return ledger.withdrawnReminders(in: snapshot, for: source, requestedAt: now,
                                             watching: [id]) { _ in ("booking", 1) }
        }
        XCTAssertTrue(removed([], read: now).isEmpty)
        XCTAssertTrue(removed([empty], read: nil).isEmpty)
        XCTAssertTrue(removed([empty], read: now.addingTimeInterval(-60)).isEmpty)
        XCTAssertTrue(removed([first], read: now).isEmpty)
        XCTAssertTrue(removed([first, gap], read: now).isEmpty)
        XCTAssertTrue(removed([empty, empty], read: now).isEmpty)
        XCTAssertEqual(removed([empty], read: now), [id])
    }

    func testOtherReaderUntrackedAndNewerTimersAreNeverWithdrawn() {
        let ledger = baseline([activity(2)])
        let page = RadarPage(cursor: nil, nextCursor: nil, tag: nil, events: [])
        let snapshot = RadarSnapshot(pages: [page], saved: [], mappingVersion: 2, lastFullRead: now)
        let foreign = ledger.withdrawnReminders(in: snapshot, for: source + "/other", requestedAt: now,
                                                watching: [id]) { _ in ("booking", 2) }
        XCTAssertTrue(foreign.isEmpty)
        let unknown = UUID()
        for (timing, revision) in [("booking", 0), ("occurrence", 3), ("event_created", 1)] {
            let withdrawn = ledger.withdrawnReminders(in: snapshot, for: source, requestedAt: now,
                                                      watching: [id, unknown]) { eventID in
                eventID == unknown ? ("booking", 1) : (timing, revision)
            }
            XCTAssertTrue(withdrawn.isEmpty)
        }
    }

    func testRestartRestoresRevisionFloorWithoutReplayingTapOrCrossingReaders() throws {
        let suite = "PaddockReaderTests." + UUID().uuidString
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        let cancellation = try notice(3)
        XCTAssertEqual(cancellation.origin, .apns)
        var first = RadarNoticeInbox(defaults: defaults)
        XCTAssertTrue(first.receive(cancellation))
        first.finish(try XCTUnwrap(first.next), confirmedEvents: nil)

        var second = RadarNoticeInbox(defaults: defaults)
        XCTAssertNil(second.next)
        XCTAssertFalse(second.allowsBooking(opened(2), readerKey: source))
        XCTAssertFalse(second.receive(cancellation))
        XCTAssertFalse(second.receive(try notice(2)))
        XCTAssertTrue(second.receive(try notice(1, tap: true)))
        let tap = try XCTUnwrap(second.next)
        XCTAssertEqual(tap.notice.revision, 3)
        second.finish(tap, confirmedEvents: [opened(2)])
        XCTAssertNil(second.pendingOpen)
        let revoked = activity(3, lifecycle: .cancelled)
        second.confirm([revoked], readerKey: source)
        let route = try XCTUnwrap(second.pendingOpen)
        XCTAssertEqual(route.visibleEvent(in: [opened(3), revoked], currentReader: source), revoked)
        XCTAssertNil(route.visibleEvent(in: [revoked, opened(3)], currentReader: source)?.bookingURL)
        second.bind(source + "/other")
        XCTAssertTrue(second.allowsBooking(opened(2), readerKey: source + "/other"))
        second.bind(source)
        XCTAssertFalse(second.allowsBooking(opened(2), readerKey: source))
        XCTAssertTrue(second.allowsBooking(opened(4), readerKey: source))
        XCTAssertNil(second.pendingOpen)
    }

    func testAnnouncementFragmentCannotEnableBookingOrAlert() {
        var event = opened(2)
        event.announcementURL = URL(string: "https://official.invalid/book")
        for ticket in ["https://official.invalid/book", "https://official.invalid/book#tickets",
                       "https://OFFICIAL.invalid:443/book#tickets"] {
            event.officialBooking = ticket
            XCTAssertNil(event.bookingURL)
            XCTAssertTrue(baseline([activity()]).plan([event], watched: [], now: now).isEmpty)
        }
    }
}
