import Foundation

enum IntelligenceAlertKind: String, Codable {
    case newEvent = "event_created"
    case bookingOpened = "booking_opened"
    case bookingReopened = "booking_reopened"
    case scheduleRevised = "schedule_revised"
    case eventCancelled = "event_cancelled"
    case eventPostponed = "event_postponed"

    var titleKey: String {
        switch self {
        case .newEvent: "新 F1 活动"
        case .bookingOpened: "活动预约已开放"
        case .bookingReopened: "重新开放预约"
        case .scheduleRevised: "活动时间或场地有变"
        case .eventCancelled: "活动已取消"
        case .eventPostponed: "活动已延期"
        }
    }

    fileprivate var priority: Int {
        switch self {
        case .eventCancelled, .eventPostponed: 0
        case .scheduleRevised: 1
        case .bookingOpened, .bookingReopened: 2
        case .newEvent: 3
        }
    }
}

struct IntelligenceAlert: Identifiable, Equatable {
    let readerKey: String
    let eventID: UUID
    let revision: Int
    let kind: IntelligenceAlertKind
    let body: String

    // An activity revision produces at most one immediate alert. Time-based
    // reminders use a separate identifier and are never replaced by this alert.
    var id: String { "paddock.alert.\(readerKey).\(eventID.uuidString.lowercased()).\(revision)" }

    var userInfo: [AnyHashable: Any] {
        ["event_id": eventID.uuidString.lowercased(), "revision": revision,
         "kind": kind.rawValue, "reader_key": readerKey]
    }
}

/// This small, per-reader checkpoint is independent of the foreground SwiftData
/// snapshot. It contains no photos, attendance records, raw posts or booking URLs.
struct IntelligenceAlertLedger: Codable {
    private struct Schedule: Codable, Equatable {
        let startDate, endDate: String?
        let startsAt, endsAt: Date?
        let zone, location: String
        let venue, region: String?

        init(_ event: DropEvent) {
            startDate = event.startDate
            endDate = event.lastCivilDate
            startsAt = event.startsAt
            endsAt = event.endsAt
            zone = event.timeZoneID
            location = event.location
            venue = event.venue
            region = event.region
        }
    }

    private struct Record: Codable {
        let revision: Int
        let lifecycle: EventLifecycle
        let schedule: Schedule
        let bookable: Bool

        init?(_ event: DropEvent) {
            guard let revision = event.revision, revision > 0, !event.sources.isEmpty,
                  let lifecycle = event.publishedLifecycle else { return nil }
            self.revision = revision
            self.lifecycle = lifecycle
            schedule = Schedule(event)
            // A descriptive channel, waitlist or unverified link must not imply
            // that official reservations have opened.
            bookable = lifecycle == .scheduled
                && ["open", "reopened"].contains(event.bookingStatus ?? "")
                && event.officialBooking.flatMap(DropEvent.bookingDestination) != nil
        }
    }

    let readerKey: String
    let enabledAt: Date
    var retryAfter: Date?
    private(set) var checkedAt: Date?
    private var records: [UUID: Record] = [:]

    init(readerKey: String, enabledAt: Date) {
        self.readerKey = readerKey
        self.enabledAt = enabledAt
    }

    /// The user may have seen a more recent edition or detail in the foreground.
    /// Never replay an old install's history as alerts after opting in again.
    mutating func includeForeground(_ snapshot: RadarSnapshot) {
        guard snapshot.mappingVersion == 2, !snapshot.pages.isEmpty,
              let time = snapshot.refreshedAt else { return }
        let previousCheck = checkedAt
        record(snapshot.events + snapshot.saved, at: time)
        // A detail read may be newer than the index's timestamp. Keep that
        // revision floor even when the index is too old to enable alerting.
        if time < enabledAt.addingTimeInterval(-300) { checkedAt = previousCheck }
    }

    /// Call only after a successful read. Keep revisions for temporarily absent
    /// cards so a short-lived empty index cannot cause repeat notifications.
    mutating func record(_ events: [DropEvent], at time: Date, deferring: Set<UUID> = []) {
        for event in events where !deferring.contains(event.id) {
            guard let state = Record(event),
                  state.revision > (records[event.id]?.revision ?? 0) else { continue }
            records[event.id] = state
        }
        checkedAt = max(time, checkedAt ?? .distantPast)
    }

    func revision(for id: UUID) -> Int { records[id]?.revision ?? 0 }

    /// Only a fresh, complete index can withdraw an existing timed reminder.
    /// A missing card is not a cancellation announcement. Keep its revision
    /// in the ledger so a replayed listing won't produce a second alert.
    func withdrawnReminders(in snapshot: RadarSnapshot, for reader: String, requestedAt: Date,
                            watching: Set<UUID>,
                            pending: (UUID) -> (timing: String, revision: Int)?) -> Set<UUID> {
        guard reader == readerKey, !watching.isEmpty, snapshot.mappingVersion == 2,
              let read = snapshot.lastFullRead, read >= requestedAt, !snapshot.pages.isEmpty
        else { return [] }
        var cursor: String?
        var visited = Set<String>()
        var absent = watching
        for page in snapshot.pages {
            guard page.cursor == cursor, visited.insert(cursor ?? "").inserted else { return [] }
            absent.subtract(page.events.map(\.id))
            cursor = page.nextCursor
        }
        guard cursor == nil else { return [] }
        return absent.filter { id in
            guard let request = pending(id), ["booking", "occurrence"].contains(request.timing),
                  request.revision > 0, request.revision <= revision(for: id) else { return false }
            return true
        }
    }

    func plan(_ events: [DropEvent], watched: Set<UUID>, reminded: Set<UUID> = [],
              now: Date = .now) -> [IntelligenceAlert] {
        guard checkedAt != nil else { return [] }
        var alerts: [IntelligenceAlert] = []
        for event in RadarSnapshot.latest(events).values {
            guard event.category != .raceWeekend, event.activityCategory != "race_weekend",
                  let current = Record(event), current.revision > revision(for: event.id),
                  let kind = change(event, current: current, watched: watched.contains(event.id),
                                    reminded: reminded.contains(event.id), now: now)
            else { continue }
            let labels = [event.title, event.location.isEmpty ? event.venue ?? "" : event.location]
            let body = labels.filter { !$0.isEmpty }.joined(separator: " · ")
            alerts.append(IntelligenceAlert(readerKey: readerKey, eventID: event.id,
                                            revision: current.revision, kind: kind, body: body))
        }
        return alerts.sorted {
            if $0.kind.priority != $1.kind.priority { return $0.kind.priority < $1.kind.priority }
            return $0.id < $1.id
        }
    }

    private func change(_ event: DropEvent, current: Record, watched: Bool, reminded: Bool,
                        now: Date) -> IntelligenceAlertKind? {
        let prior = records[event.id]
        if current.lifecycle == .cancelled || current.lifecycle == .postponed {
            guard watched, let prior, prior.lifecycle != current.lifecycle else { return nil }
            return current.lifecycle == .cancelled ? .eventCancelled : .eventPostponed
        }
        guard current.lifecycle == .scheduled, !event.hasFinished(at: now) else { return nil }
        guard let prior else {
            if event.endsAt == nil && event.lastCivilDate == nil {
                if let start = event.startDate, let zone = TimeZone(identifier: event.timeZoneID),
                   let day = DropEvent.localDays(first: start, last: nil, zone: zone),
                   day.end <= now { return nil }
                if let instant = event.startsAt, instant < now.addingTimeInterval(-86400) { return nil }
            }
            // A backfilled listing, restored page or newly selected service is
            // not evidence that a historical activity has just been announced.
            guard let published = event.announcedAt ?? event.lastObservedAt,
                  published >= max(enabledAt, now.addingTimeInterval(-86400)),
                  published <= now.addingTimeInterval(300) else { return nil }
            return .newEvent
        }
        if watched && (prior.schedule != current.schedule || prior.lifecycle == .postponed) {
            return .scheduleRevised
        }
        if !reminded && current.bookable && !prior.bookable {
            return event.bookingStatus == "reopened" ? .bookingReopened : .bookingOpened
        }
        return nil
    }
}
