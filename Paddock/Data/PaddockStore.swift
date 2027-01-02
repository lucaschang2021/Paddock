import Foundation
import Observation
import SwiftData

struct AttendanceRecord: Codable, Hashable {
    let eventID: UUID
    var attendedAt: Date
    var cardEvent: DropEvent?
    var issueID: UUID?
    var localDate: String?
    var zoneID: String?
    var city: String?
    var note: String?
    var photoID: UUID?
    var artworkVersion: Int?
    var renderVersion: Int?
    var printData: Data?
    var recoveredSnapshot: Bool?

    // v5 separates the personal visit day from the public opening day.
    // Already-issued master files retain their original date and artwork.
    static let visitDayVersion = 5
    var personalPrintDay: String? {
        guard (renderVersion ?? 0) >= Self.visitDayVersion, cardEvent?.isSample == false else { return nil }
        return localDate
    }

    mutating func setDate(_ date: Date, zone: TimeZone) {
        attendedAt = date
        zoneID = zone.identifier
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = zone
        let parts = calendar.dateComponents([.year, .month, .day], from: date)
        localDate = String(format: "%04d-%02d-%02d", parts.year!, parts.month!, parts.day!)
    }
}

struct MemoryChapter: Identifiable {
    let id: String
    let records: [AttendanceRecord]

    static func months(_ records: [AttendanceRecord], sample: Bool) -> [Self] {
        let issued = records.filter { $0.localDate != nil && $0.cardEvent?.isSample == sample }
        let groups = Dictionary(grouping: issued) { String($0.localDate!.prefix(7)) }
        return groups.keys.sorted(by: >).map { key in
            Self(id: key, records: groups[key]!.sorted { $0.attendedAt > $1.attendedAt })
        }
    }
}

@Model
final class MemoryPhoto {
    @Attribute(.unique) var id: UUID
    @Attribute(.externalStorage) var jpeg: Data

    init(jpeg: Data) {
        self.id = UUID()
        self.jpeg = jpeg
    }

    static func find(_ id: UUID?, in context: ModelContext) throws -> MemoryPhoto? {
        guard let id else { return nil }
        var request = FetchDescriptor<MemoryPhoto>(predicate: #Predicate { $0.id == id })
        request.fetchLimit = 1
        return try context.fetch(request).first
    }
}

struct PlanBaseline: Codable, Equatable {
    let lifecycle: EventLifecycle
    let booking: String?
    let startDate, endDate: String?
    let startsAt, endsAt: Date?
    let zone: String
    let bookingAt: Date?
    // Older baselines did not capture these values.
    let place: String?
    let entry: String?

    init(_ event: DropEvent) {
        lifecycle = event.lifecycle
        booking = event.bookingStatus
        startDate = event.startDate
        endDate = event.lastCivilDate
        startsAt = event.startsAt
        endsAt = event.endsAt
        zone = event.timeZoneID
        bookingAt = event.bookingStartTime
        place = [event.location, event.venue ?? ""].joined(separator: "\u{1F}")
        entry = event.bookingURL?.absoluteString ?? ""
    }

    func differs(from event: DropEvent) -> Bool {
        let now = PlanBaseline(event)
        return lifecycle != now.lifecycle || booking != now.booking || bookingAt != now.bookingAt
            || startDate != now.startDate || endDate != now.endDate || zone != now.zone
            || startsAt != now.startsAt || endsAt != now.endsAt
            || (place != nil && place != now.place) || (entry != nil && entry != now.entry)
    }
}

@Model
final class Garage {
    @Attribute(.unique) var key: String
    var editionData: Data
    var team: String
    var displayName: String?
    var appearance: String
    var planned: [UUID]
    var collectedPosters: [UUID]?
    var calendarEntries: [UUID]
    var reminderIDs: [UUID]?
    var attendanceData: Data?
    var planBaselineData: Data?

    init(editionData: Data, key: String = "reader") {
        self.key = key
        self.editionData = editionData
        self.team = TeamLivery.mercedes.rawValue
        self.appearance = "system"
        self.planned = []
        self.calendarEntries = []
    }
}

extension Garage {
    var attendance: [AttendanceRecord]? {
        guard let attendanceData else { return nil }
        return try? JSONDecoder().decode([AttendanceRecord].self, from: attendanceData)
    }

    var planBaselines: [UUID: PlanBaseline] {
        get { planBaselineData.flatMap { try? JSONDecoder().decode([UUID: PlanBaseline].self, from: $0) } ?? [:] }
        set { planBaselineData = try? JSONEncoder().encode(newValue) }
    }

    func updateMemory(_ record: AttendanceRecord) throws {
        var records = try attendanceData.map { try JSONDecoder().decode([AttendanceRecord].self, from: $0) } ?? []
        records.removeAll { $0.eventID == record.eventID }
        records.append(record)
        attendanceData = try JSONEncoder().encode(records)
    }

    /// Commit only to this reader's live index. Keep the original serial, art,
    /// notes and photo if another scene already collected while we were away.
    func collectNow(_ event: DropEvent, at time: Date,
                    encodePrint: (AttendanceRecord) throws -> Data) throws -> AttendanceRecord? {
        guard key.hasPrefix("radar|https://"), event.canCollectNow(at: time),
              let zone = TimeZone(identifier: event.timeZoneID),
              let current = try JSONDecoder().decode(RadarSnapshot.self, from: editionData)
                .events.first(where: { $0.id == event.id }),
              current.hasSameVisitFacts(as: event), current.canCollectNow(at: time) else { return nil }
        if let existing = attendance?.first(where: { $0.eventID == event.id }) { return existing }
        var record = AttendanceRecord(eventID: event.id, attendedAt: time, cardEvent: event,
                                      issueID: UUID(), artworkVersion: 4, renderVersion: AttendanceRecord.visitDayVersion)
        record.setDate(time, zone: zone)
        record.city = CityDirectory.matchedCity(in: event.location)
        record.printData = try encodePrint(record)
        try updateMemory(record)
        return record
    }

    func restoreLegacyMemories(events: [DropEvent]) throws {
        guard let original = attendance else { return }
        let lookup = RadarSnapshot.latest(events)
        for var record in original where record.localDate == nil {
            if record.cardEvent == nil {
                guard let event = lookup[record.eventID] else { continue }
                record.cardEvent = event
                record.recoveredSnapshot = true
            }
            record.issueID = record.issueID ?? UUID()
            record.setDate(record.attendedAt, zone: record.cardEvent.flatMap { TimeZone(identifier: $0.timeZoneID) } ?? .gmt)
            record.artworkVersion = 1
            record.renderVersion = 1
            try updateMemory(record)
        }
    }

    func markAttended(_ id: UUID, at date: Date, event: DropEvent? = nil) {
        var records = attendance ?? []
        guard !records.contains(where: { $0.eventID == id }) else { return }
        var record = AttendanceRecord(eventID: id, attendedAt: date, cardEvent: event, issueID: UUID())
        record.setDate(date, zone: event.flatMap { TimeZone(identifier: $0.timeZoneID) } ?? .current)
        record.artworkVersion = 1
        record.renderVersion = 1
        records.append(record)
        attendanceData = try? JSONEncoder().encode(records)
    }

    func removeAttendance(_ id: UUID) throws {
        guard let data = attendanceData else { return }
        let records = try JSONDecoder().decode([AttendanceRecord].self, from: data)
        attendanceData = try JSONEncoder().encode(records.filter { $0.eventID != id })
    }

    func attendanceRecords(in interval: DateInterval) -> [AttendanceRecord] {
        (attendance ?? []).filter { interval.start <= $0.attendedAt && $0.attendedAt < interval.end }
            .sorted { $0.attendedAt < $1.attendedAt }
    }

    var retainedIDs: Set<UUID> {
        Set(planned + (collectedPosters ?? []) + (reminderIDs ?? []) + (attendance ?? []).map(\.eventID) + calendarEntries)
    }
}

/// Extend the existing snapshot in place so the studio and background reader
/// can still decode RadarSnapshot directly. Only IDs and revisions survive
/// for delisted events without a personal plan, reminder or memory.
private struct StoredRadarEdition: Codable {
    private enum Keys: String, CodingKey { case retiredThrough }
    var snapshot: RadarSnapshot
    var retiredThrough: [UUID: Int]

    init(_ snapshot: RadarSnapshot, retiredThrough: [UUID: Int]) {
        self.snapshot = snapshot
        self.retiredThrough = retiredThrough
    }

    init(from decoder: Decoder) throws {
        let fields = try decoder.container(keyedBy: Keys.self)
        let cached = try RadarSnapshot(from: decoder)
        var retired = try fields.decodeIfPresent([UUID: Int].self, forKey: .retiredThrough) ?? [:]
        // Older editions only distinguished an archive by its absence from the index.
        let listed = Set(cached.pages.flatMap { $0.events.map(\.id) })
        for event in cached.saved where !listed.contains(event.id) {
            retired[event.id] = max(retired[event.id] ?? 0, event.revision ?? 0)
        }
        self.init(cached, retiredThrough: retired)
        suppressRetired()
    }

    func encode(to encoder: Encoder) throws {
        try snapshot.encode(to: encoder)
        if !retiredThrough.isEmpty {
            var fields = encoder.container(keyedBy: Keys.self)
            try fields.encode(retiredThrough, forKey: .retiredThrough)
        }
    }

    mutating func suppressRetired() {
        let retired = retiredThrough
        guard !retired.isEmpty else { return }
        for index in snapshot.pages.indices {
            let count = snapshot.pages[index].events.count
            snapshot.pages[index].events.removeAll { retired[$0.id] != nil }
            if count != snapshot.pages[index].events.count { snapshot.pages[index].tag = nil }
        }
        for index in snapshot.saved.indices where retired[snapshot.saved[index].id] != nil {
            snapshot.saved[index].officialBooking = nil
        }
    }
}

enum BookingCheck: Equatable {
    case confirmed(URL)
    case changed
    case unavailable
}

@MainActor
@Observable
final class PaddockStore {
    private(set) var garage: Garage?
    private(set) var events: [DropEvent] = []
    private(set) var savedEvents: [DropEvent] = []
    private(set) var errorMessage: String?
    private(set) var isRefreshing = false
    private(set) var offline = false
    private(set) var refreshedAt: Date?
    @ObservationIgnored private var lastSnapshot: RadarSnapshot?
    @ObservationIgnored private var retiredThrough: [UUID: Int] = [:]
    @ObservationIgnored private var detailReads: [UUID: UUID] = [:]
    @ObservationIgnored private var installedData: Data?
    @ObservationIgnored private var retryAfter: [String: Date] = [:]
    @ObservationIgnored private var livePulse = RadarHint()
    private(set) var offersLiveChanges = false

    var nextBookingCutoff: Date? {
        events.compactMap { $0.officialBooking == nil ? nil : $0.bookingValidUntil }.min()
    }

    // Hide a timed-out offer even if the stream is healthy but silent.
    // Leave ETagged pages untouched. The next normal refresh reconciles
    // the overlay against a fresh list without advancing the change cursor.
    func expireBookings(in context: ModelContext, at now: Date = .now) {
        guard let reader = garage, installedData == reader.editionData, var snapshot = lastSnapshot else { return }
        var expired: [DropEvent] = []
        for var event in snapshot.events {
            guard let cutoff = event.bookingValidUntil, cutoff <= now, event.officialBooking != nil else { continue }
            event.officialBooking = nil
            expired.append(event)
        }
        guard !expired.isEmpty else { return }
        let ids = Set(expired.map(\.id))
        snapshot.saved.removeAll { ids.contains($0.id) }
        snapshot.saved.append(contentsOf: expired)
        do { try commitBookingWithdrawal(snapshot, reader: reader, context: context) }
        catch { errorMessage = error.localizedDescription }
    }

    private func commitBookingWithdrawal(_ original: RadarSnapshot, reader: Garage, context: ModelContext) throws {
        var snapshot = original
        snapshot.lastFullRead = nil
        for index in snapshot.pages.indices { snapshot.pages[index].tag = nil }
        do { try commit(snapshot, reader: reader, context: context) }
        catch {
            // Never leave a stale button enabled if persistence failed.
            show(snapshot)
            throw error
        }
    }

    func coveredByStream(_ endpoint: RadarEndpoint) -> Bool {
        guard errorMessage == nil, garage?.key == endpoint.cacheKey else { return false }
        return livePulse.covers(endpoint.cacheKey, through: lastSnapshot?.changeSequence,
                                lastIndex: lastSnapshot?.lastFullRead, now: .now)
    }

    var revisionIndex: [UUID: Int] {
        RadarSnapshot.latest(events + savedEvents).mapValues { $0.revision ?? 0 }
    }

    private func canRead(_ endpoint: RadarEndpoint) -> Bool {
        (retryAfter[endpoint.cacheKey] ?? .distantPast) <= Date.now
    }

    /// One foreground subscription per edition. REST remains the fallback during
    /// disconnects, unsupported endpoints, low power and server cooldown.
    @MainActor
    func followPublishedChanges(in context: ModelContext, endpoint: RadarEndpoint) async {
        let client = HTTPFlowTracerClient(endpoint: endpoint, fromHint: true)
        // Dedicated pool. No cookies, shared request cache or credentials.
        let configuration = URLSessionConfiguration.ephemeral
        configuration.httpCookieStorage = nil
        configuration.urlCredentialStorage = nil
        configuration.urlCache = nil
        configuration.httpMaximumConnectionsPerHost = 1
        let streamSession = URLSession(configuration: configuration)
        defer { streamSession.invalidateAndCancel() }
        let url = endpoint.base.appendingPathComponent("v1/live/events")
        var delay = 1
        while !Task.isCancelled {
            if ProcessInfo.processInfo.isLowPowerModeEnabled || !canRead(endpoint) {
                do { try await Task.sleep(for: .seconds(15)) } catch { return }
                continue
            }
            let started = Date.now
            var retry: TimeInterval = 0
            do {
                var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData,
                                         timeoutInterval: 35)
                request.setValue("text/event-stream", forHTTPHeaderField: "Accept")
                let (bytes, response) = try await streamSession.bytes(for: request)
                defer { bytes.task.cancel() }
                guard let http = response as? HTTPURLResponse, http.url == url else { return }
                if http.statusCode == 429 || http.statusCode == 503 {
                    if let header = http.value(forHTTPHeaderField: "Retry-After"),
                       let date = RadarRefreshCadence.retryDate(header, now: .now) {
                        retry = date.timeIntervalSinceNow
                    }
                    throw RadarError.http(http.statusCode)
                }
                if (400..<500).contains(http.statusCode) { return }
                guard http.statusCode == 200 else { throw RadarError.http(http.statusCode) }
                guard http.mimeType == "text/event-stream" else { return }
                for try await line in bytes.lines {
                    try Task.checkCancellation()
                    if ProcessInfo.processInfo.isLowPowerModeEnabled { break }
                    livePulse.received(line, readerKey: endpoint.cacheKey, now: .now)
                    guard let sequence = RadarHint.sequence(line) else { continue }
                    #if MUSE_INTEGRATION && targetEnvironment(simulator)
                    // The initial head can already be present in the snapshot.
                    // This measures delivery, independently of any delta read.
                    if sequence <= 128 { ArrivalClock.mark("STREAM_HEAD_" + String(sequence)) }
                    #endif
                    while isRefreshing { try await Task.sleep(for: .milliseconds(80)) }
                    try Task.checkCancellation()
                    guard garage?.key == endpoint.cacheKey, canRead(endpoint) else { break }
                    // A lower head after reconnect can mean the server reset.
                    // REST decides whether to rebase or ignore an old hint.
                    guard sequence != (lastSnapshot?.changeSequence ?? 0) else { continue }
                    #if MUSE_INTEGRATION && targetEnvironment(simulator)
                    ArrivalClock.mark("HINT")
                    if sequence <= 16 { ArrivalClock.mark("HINT_" + String(sequence)) }
                    #endif
                    await refresh(in: context, from: client, incremental: true)
                    // A stale read cannot acknowledge a hint. Reconnecting
                    // fetches the current head even if no later event appears.
                    if errorMessage != nil || (lastSnapshot?.changeSequence ?? 0) < sequence { break }
                }
            } catch {
                if Task.isCancelled { return }
                // Stream errors must not discard cached cards or mark REST offline.
            }
            livePulse = RadarHint()
            if Date.now.timeIntervalSince(started) >= 30 { delay = 1 }
            delay = RadarHint.backoff(delay)
            let pause = max(retry, Double(delay) + Double.random(in: 0...1))
            guard pause <= 86400 else { return }
            do { try await Task.sleep(for: .seconds(pause)) } catch { return }
        }
    }

    private func rememberCooldown(_ error: Error, endpoint: RadarEndpoint) {
        guard let radar = error as? RadarError, case let .retryLater(_, until) = radar else { return }
        retryAfter[endpoint.cacheKey] = max(until, retryAfter[endpoint.cacheKey] ?? .distantPast)
    }

    private func reader(in context: ModelContext, key: String) throws -> Garage {
        if let garage, garage.key == key { return garage }
        var request = FetchDescriptor<Garage>(predicate: #Predicate { $0.key == key })
        request.fetchLimit = 1
        if let existing = try context.fetch(request).first { return existing }
        let reader = Garage(editionData: Data(), key: key)
        context.insert(reader)
        try context.save()
        return reader
    }

    func loadSample(in context: ModelContext, from client: any FlowTracerClient) async {
        guard !isRefreshing else { return }
        isRefreshing = true
        defer { isRefreshing = false }
        do {
            let reader = try reader(in: context, key: "reader")
            if !reader.editionData.isEmpty {
                events = try JSONDecoder().decode([DropEvent].self, from: reader.editionData)
            } else {
                let edition = try await client.events()
                reader.editionData = try JSONEncoder().encode(edition)
                try context.save()
                events = edition
            }
            try reader.restoreLegacyMemories(events: events)
            try context.save()
            garage = reader
            errorMessage = nil
        } catch { errorMessage = error.localizedDescription }
    }

    /// The next active scene may arrive before the previous one's cancelled
    /// request has left refresh(). Join an overlapping read, then take its
    /// place only if it produced neither a usable edition nor an error.
    func loadOnActivation(in context: ModelContext, from client: HTTPFlowTracerClient) async {
        let overlap = isRefreshing
        while isRefreshing && refreshedAt == nil {
            do { try await Task.sleep(for: .milliseconds(60)) }
            catch { return }
        }
        guard !Task.isCancelled, refreshedAt == nil, !overlap || errorMessage == nil else { return }
        await refresh(in: context, from: client)
    }

    func refresh(in context: ModelContext, from client: HTTPFlowTracerClient,
                 incremental: Bool = false) async {
        guard !isRefreshing, canRead(client.endpoint) else { return }
        isRefreshing = true
        defer { isRefreshing = false }
        do {
            let reader = try reader(in: context, key: client.endpoint.cacheKey)
            if garage !== reader || installedData != reader.editionData {
                lastSnapshot = nil
                retiredThrough = [:]
                detailReads = [:]
                events = []
                savedEvents = []
                refreshedAt = nil
                garage = reader
                installedData = reader.editionData
                if !reader.editionData.isEmpty,
                   let cached = try? JSONDecoder().decode(StoredRadarEdition.self, from: reader.editionData) {
                    retiredThrough = cached.retiredThrough
                    show(cached.snapshot)
                    try reader.restoreLegacyMemories(events: events + savedEvents)
                    try context.save()
                }
            }
            let original = reader.editionData
            var next: RadarSnapshot
            if incremental, let previous = lastSnapshot, reader.key == garage?.key,
               let full = previous.lastFullRead, (0..<1800).contains(Date.now.timeIntervalSince(full)) {
                do { next = try await client.incremental(previous: previous) }
                catch let pending as HTTPFlowTracerClient.PendingWithdrawal {
                    if garage === reader, reader.editionData == original {
                        try retire(pending.ids, reader: reader, context: context,
                                   cancellations: pending.cancellations)
                    }
                    throw pending.cause
                }
                catch RadarError.http(404) { next = try await client.snapshot(previous: previous) }
                catch RadarError.pagination { next = try await client.snapshot(previous: previous) }
            } else {
                do { next = try await client.snapshot(previous: lastSnapshot) }
                catch RadarError.invalidResponse where lastSnapshot?.lastFullRead == nil && !retiredThrough.isEmpty {
                    // A proxy may answer an unconditional request with a stale 304.
                    // Retry once without any local page, retaining the durable cursor.
                    let cursor = lastSnapshot?.changeSequence
                    next = try await client.snapshot(previous: nil)
                    next.changeSequence = cursor
                }
            }
            #if MUSE_INTEGRATION && targetEnvironment(simulator)
            ArrivalClock.mark("INDEX_RESUMED")
            #endif
            try Task.checkCancellation()
            // A newer detail read or another scene may have retired an event
            // while this list request was in flight, even on a 304 response.
            guard garage === reader, reader.editionData == original else { return }
            var retired = retiredThrough
            let listed = RadarSnapshot.latest(next.pages.flatMap(\.events))
            for event in events where listed[event.id] == nil {
                retired[event.id] = max(retired[event.id] ?? 0, event.revision ?? 0)
            }
            // A replayed listing alone cannot undo a withdrawal. A higher,
            // publicly listed revision must also be readable on its own.
            for (id, floor) in retiredThrough {
                guard let revision = listed[id]?.revision, revision > floor else { continue }
                do {
                    let confirmed = try await client.event(id: id)
                    guard (confirmed.revision ?? 0) >= revision else { continue }
                    retired[id] = nil
                    next.saved.removeAll { $0.id == id }
                    next.saved.append(confirmed)
                } catch RadarError.http(404) {
                    retired[id] = revision
                }
            }
            try Task.checkCancellation()
            guard garage === reader, reader.editionData == original else { return }
            var edition = StoredRadarEdition(next, retiredThrough: retired)
            edition.suppressRetired()
            next = edition.snapshot
            let prior = RadarSnapshot.latest(events + savedEvents)
            let incoming = RadarSnapshot.latest(next.events + next.saved)
            let retained = reader.retainedIDs
            for (id, old) in prior {
                if let latest = incoming[id] {
                    if RadarSnapshot.prefers(old, over: latest) {
                        next.saved.removeAll { $0.id == id }
                        next.saved.append(old)
                    }
                } else if retained.contains(id) { next.saved.append(old) }
            }
            offline = false
            next.refreshedAt = .now
            try commit(next, reader: reader, context: context, retired: retired)
            #if MUSE_INTEGRATION && targetEnvironment(simulator)
            if !next.events.isEmpty { ArrivalClock.mark("STORE") }
            for event in next.events {
                ArrivalClock.mark("STORE_\(next.events.count)_\(event.revision ?? 0)")
            }
            #endif
            errorMessage = nil
        } catch {
            #if MUSE_INTEGRATION && PADDOCK_CLOUD_TEST && targetEnvironment(simulator)
            if Task.isCancelled { ArrivalClock.mark("REFRESH_CANCELLED") }
            else if error is URLError { ArrivalClock.mark("REFRESH_TRANSPORT") }
            else if error is RadarError { ArrivalClock.mark("REFRESH_READER") }
            else if error is DecodingError { ArrivalClock.mark("REFRESH_DECODE") }
            else { ArrivalClock.mark("REFRESH_OTHER") }
            #endif
            rememberCooldown(error, endpoint: client.endpoint)
            if !Task.isCancelled {
                offline = (error as? URLError).map { [.notConnectedToInternet, .networkConnectionLost].contains($0.code) } ?? false
                errorMessage = error.localizedDescription
            }
        }
    }

    func refreshDetail(_ id: UUID, in context: ModelContext, from client: HTTPFlowTracerClient) async {
        _ = await readDetail(id, in: context, from: client)
    }

    /// The Web Push tap and the cached poster are never an attendance grant.
    /// Check again even if this screen has been open since before a cancellation.
    func confirmVisit(_ displayed: DropEvent, in context: ModelContext, from client: HTTPFlowTracerClient) async -> Bool {
        func stillListed() -> Bool {
            events.first { $0.id == displayed.id }?.hasSameVisitFacts(as: displayed) == true
        }
        guard displayed.canCollectNow(at: .now), stillListed(),
              let fresh = await readDetail(displayed.id, in: context, from: client),
              !Task.isCancelled, garage?.key == client.endpoint.cacheKey,
              stillListed() else { return false }
        return fresh.hasSameVisitFacts(as: displayed) && fresh.canCollectNow(at: .now)
    }

    /// Only an explicit tap requests this final check. A failed refresh must
    /// never turn the last saved URL into permission to open a browser.
    func checkBooking(_ displayed: DropEvent, in context: ModelContext,
                      from client: HTTPFlowTracerClient) async -> BookingCheck {
        guard let target = displayed.bookingURL,
              let listed = events.first(where: { $0.id == displayed.id }),
              listed.revision == displayed.revision, listed.bookingURL == target
        else { return .changed }

        let fresh = await readDetail(displayed.id, in: context, from: client)
        guard !Task.isCancelled, garage?.key == client.endpoint.cacheKey else { return .unavailable }
        guard let current = events.first(where: { $0.id == displayed.id }),
              current.revision == displayed.revision, current.bookingURL == target
        else { return .changed }
        guard let fresh, fresh.revision == displayed.revision,
              fresh.bookingURL == target, fresh.title == displayed.title,
              !PlanBaseline(displayed).differs(from: fresh)
        else { return .unavailable }
        return .confirmed(target)
    }

    private func readDetail(_ id: UUID, in context: ModelContext, from client: HTTPFlowTracerClient) async -> DropEvent? {
        guard canRead(client.endpoint), let reader = garage, reader.key == client.endpoint.cacheKey,
              installedData == reader.editionData, lastSnapshot != nil,
              let listed = events.first(where: { $0.id == id }) else { return nil }
        let request = UUID()
        detailReads[id] = request
        defer { if detailReads[id] == request { detailReads[id] = nil } }
        @MainActor func current() -> Bool {
            !Task.isCancelled && garage === reader && detailReads[id] == request
                && installedData == reader.editionData
                && events.contains { $0.id == id && $0.revision == listed.revision }
        }
        do {
            let new = try await client.event(id: id)
            guard current(), var snapshot = lastSnapshot else { return nil }
            let latest = (events + savedEvents).filter { $0.id == id }.compactMap(\.revision).max() ?? 0
            guard let revision = new.revision, revision >= latest else { return nil }
            // A publisher outage can suspend just the ticket without an
            // editorial revision. Only accept a removal here, not a new
            // destination, title, venue or date from a conflicting detail.
            if revision == latest, listed.revision == revision, listed.bookingURL != nil,
               new.lifecycle == .scheduled, new.bookingURL == nil, new.officialBooking == nil {
                var suspended = listed
                suspended.officialBooking = nil
                suspended.bookingStatus = new.bookingStatus
                suspended.bookingValidUntil = new.bookingValidUntil
                // A cover refresh must not defeat a ticket withdrawal. Keep
                // the list's cover and let the next normal read refresh it.
                var removal = new
                removal.posterURL = listed.posterURL
                guard suspended == removal else { return nil }
                snapshot.saved.removeAll { $0.id == id }
                snapshot.saved.append(suspended)
                try commitBookingWithdrawal(snapshot, reader: reader, context: context)
                return suspended
            }
            // Persist a same-revision cancellation just like a list or delta
            // conflict. Other inconsistent details cannot rewrite the listing.
            if revision == latest && (new.lifecycle != .cancelled || listed.lifecycle == .cancelled) {
                return new
            }
            snapshot.saved.removeAll { $0.id == id }
            snapshot.saved.append(new)
            try commit(snapshot, reader: reader, context: context)
            return new
        } catch RadarError.http(404) {
            guard current() else { return nil }
            do { try retire([id], reader: reader, context: context) }
            catch { errorMessage = error.localizedDescription; return nil }
            await refresh(in: context, from: client)
        } catch {
            guard current() else { return nil }
            rememberCooldown(error, endpoint: client.endpoint)
            errorMessage = error.localizedDescription
        }
        return nil
    }

    // Revoke live actions and studio membership together. Keep only the
    // personal archive, strip its link, and preserve the durable cursor.
    private func retire(_ ids: Set<UUID>, reader: Garage, context: ModelContext,
                        cancellations: [DropEvent] = []) throws {
        guard var snapshot = lastSnapshot else { return }
        let known = RadarSnapshot.latest(events + savedEvents + cancellations)
        for event in cancellations where !ids.contains(event.id) {
            snapshot.saved.removeAll { $0.id == event.id }
            snapshot.saved.append(event)
        }
        var retired = retiredThrough
        let retained = reader.retainedIDs
        snapshot.saved.removeAll { ids.contains($0.id) }
        for id in ids {
            guard let event = known[id] else { continue }
            retired[id] = max(retired[id] ?? 0, event.revision ?? 0)
            if retained.contains(id) { snapshot.saved.append(event) }
        }
        if !ids.isEmpty {
            snapshot.lastFullRead = nil
            for index in snapshot.pages.indices { snapshot.pages[index].tag = nil }
        }
        var edition = StoredRadarEdition(snapshot, retiredThrough: retired)
        edition.suppressRetired()
        do {
            try commit(edition.snapshot, reader: reader, context: context, retired: retired)
        } catch {
            // A storage failure must not leave the old ticket action on screen.
            retiredThrough = retired
            show(edition.snapshot)
            throw error
        }
    }

    private func commit(_ snapshot: RadarSnapshot, reader: Garage, context: ModelContext,
                        retired: [UUID: Int]? = nil) throws {
        try reader.restoreLegacyMemories(events: events + savedEvents + snapshot.events + snapshot.saved)
        var baselines = reader.planBaselines
        let priorEvents = RadarSnapshot.latest(events + savedEvents)
        let newEvents = RadarSnapshot.latest(snapshot.events + snapshot.saved)
        for id in reader.planned where baselines[id] == nil {
            if let event = priorEvents[id] ?? newEvents[id] { baselines[id] = PlanBaseline(event) }
        }
        if baselines != reader.planBaselines { reader.planBaselines = baselines }
        let previousData = reader.editionData
        var edition = StoredRadarEdition(snapshot, retiredThrough: retired ?? retiredThrough)
        edition.suppressRetired()
        reader.editionData = try JSONEncoder().encode(edition)
        #if MUSE_INTEGRATION && targetEnvironment(simulator)
        ArrivalClock.mark("SAVE_BEGIN")
        #endif
        do { try context.save() }
        catch {
            context.rollback()
            reader.editionData = previousData
            throw error
        }
        #if MUSE_INTEGRATION && targetEnvironment(simulator)
        ArrivalClock.mark("SAVE_DONE")
        #endif
        installedData = reader.editionData
        retiredThrough = edition.retiredThrough
        show(edition.snapshot)
    }

    private func show(_ snapshot: RadarSnapshot) {
        lastSnapshot = snapshot
        offersLiveChanges = snapshot.hintsAvailable == true
        events = snapshot.events
        savedEvents = snapshot.saved
        refreshedAt = snapshot.refreshedAt
    }
}
