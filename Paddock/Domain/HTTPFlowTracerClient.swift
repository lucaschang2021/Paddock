import Foundation

struct RadarEndpoint: Equatable {
    let base: URL
    var cacheKey: String { "radar|" + base.absoluteString }

    init(_ input: String) throws {
        let text = input.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let url = DropEvent.webURL(text), var parts = URLComponents(url: url, resolvingAgainstBaseURL: false),
              parts.query == nil, parts.fragment == nil else { throw RadarError.invalidEndpoint }
        parts.scheme = "https"
        parts.host = parts.host?.lowercased()
        if parts.port == 443 { parts.port = nil }
        while parts.path.hasSuffix("/") { parts.path.removeLast() }
        guard let normalized = parts.url else { throw RadarError.invalidEndpoint }
        base = normalized
    }
}

enum RadarError: LocalizedError {
    case invalidEndpoint, invalidResponse, invalidEvent, pagination
    case http(Int)
    case retryLater(Int, Date)

    var errorDescription: String? {
        switch self {
        case .invalidEndpoint: "请输入有效的 HTTPS API 根地址。"
        case .invalidResponse: "服务返回了无法读取的活动列表。"
        case .invalidEvent: "服务返回的活动信息不完整。"
        case .pagination: "活动列表的分页信息无效。"
        case .http(let status), .retryLater(let status, _): "活动服务返回 HTTP \(status)。"
        }
    }
}

/// Pace foreground reads independently of delivery, without polling in the background.
struct RadarRefreshCadence {
    private(set) var seconds = 10

    mutating func record(changed: Bool, failed: Bool) {
        if failed {
            seconds = 300
        } else {
            seconds = changed ? 10 : min(300, seconds * 2)
        }
    }

    func interval(conservingPower: Bool, hasError: Bool) -> Int {
        conservingPower || hasError ? 300 : seconds
    }

    static func retryDate(_ header: String, now: Date) -> Date? {
        let value = header.trimmingCharacters(in: .whitespacesAndNewlines)
        if let seconds = Int(value), seconds >= 0 {
            return now.addingTimeInterval(Double(seconds))
        }
        let date = DateFormatter()
        date.locale = Locale(identifier: "en_US_POSIX")
        date.timeZone = TimeZone(secondsFromGMT: 0)
        date.dateFormat = "EEE, dd MMM yyyy HH:mm:ss 'GMT'"
        return date.date(from: value)
    }
}

struct RadarPage: Codable {
    var cursor: String?
    var nextCursor: String?
    var tag: String?
    var events: [DropEvent]
}

struct RadarSnapshot: Codable {
    var pages: [RadarPage]
    // Includes newer detail reads and the last known versions of items saved by the reader.
    var saved: [DropEvent]
    var refreshedAt: Date?
    var mappingVersion: Int?
    var changeSequence: Int?
    var lastFullRead: Date?
    var hintsAvailable: Bool?

    var events: [DropEvent] {
        let ids = pages.flatMap { $0.events.map(\.id) }
        let latest = Self.latest(pages.flatMap(\.events) + saved)
        var seen = Set<UUID>()
        return ids.compactMap { seen.insert($0).inserted ? latest[$0] : nil }
    }

    static func latest(_ events: [DropEvent]) -> [UUID: DropEvent] {
        var result: [UUID: DropEvent] = [:]
        for event in events {
            if let old = result[event.id], prefers(old, over: event) { continue }
            result[event.id] = event
        }
        return result
    }

    // A conflicting cache copy cannot undo a cancellation at the same revision.
    static func prefers(_ prior: DropEvent, over incoming: DropEvent) -> Bool {
        if prior.revision == incoming.revision {
            return prior.lifecycle == .cancelled && incoming.lifecycle != .cancelled
        }
        return (prior.revision ?? 0) > (incoming.revision ?? 0)
    }
}

struct HTTPFlowTracerClient: FlowTracerClient {
    // A valid removal survives a failed or stale index read. Its sequence has
    // not been acknowledged, so retry the index before resuming deltas.
    struct PendingWithdrawal: Error {
        let ids: Set<UUID>
        let cause: Error
        var cancellations: [DropEvent] = []
    }

    let endpoint: RadarEndpoint
    let session: URLSession
    private let fromHint: Bool
    private let sleep: (TimeInterval) async throws -> Void

    init(endpoint: RadarEndpoint, session: URLSession = .shared, fromHint: Bool = false,
         sleep: @escaping (TimeInterval) async throws -> Void = { seconds in
             try await Task.sleep(nanoseconds: UInt64(seconds * 1_000_000_000))
         }) {
        self.endpoint = endpoint
        self.fromHint = fromHint
        self.session = session
        self.sleep = sleep
    }

    func events() async throws -> [DropEvent] { try await snapshot(previous: nil).events }

    func snapshot(previous: RadarSnapshot?) async throws -> RadarSnapshot {
        var pages: [RadarPage] = []
        var hintsAvailable = false
        var baseSequence = previous?.changeSequence
        var cursor: String?
        var seen = Set<String>()
        var cachedPages: [String: RadarPage] = [:]
        if previous?.mappingVersion == 2 {
            for page in previous?.pages ?? [] { cachedPages[page.cursor ?? ""] = page }
        }
        repeat {
            try Task.checkCancellation()
            guard seen.insert(cursor ?? "").inserted else { throw RadarError.pagination }
            var parts = URLComponents(url: endpoint.base.appendingPathComponent("v1/events"), resolvingAgainstBaseURL: false)!
            parts.queryItems = [URLQueryItem(name: "limit", value: "100")]
            if let cursor { parts.queryItems?.append(URLQueryItem(name: "cursor", value: cursor)) }
            // Percent-encode a literal plus in opaque tokens for servers using form-style query decoding.
            parts.percentEncodedQuery = parts.percentEncodedQuery?.replacingOccurrences(of: "+", with: "%2B")
            guard let url = parts.url else { throw RadarError.pagination }
            let cached = cachedPages[cursor ?? ""]
            let (data, response) = try await get(url, tag: cached?.tag,
                                                  coldStart: previous == nil && cursor == nil && !fromHint)
            if cursor == nil {
                // Capability only. The service cannot supply an alternate host or URL.
                hintsAvailable = response.url == url &&
                    response.value(forHTTPHeaderField: "X-Paddock-Live") == "events-v1"
                // Only a complete, unconditional bootstrap (including after a
                // cursor reset) can establish this bound. Never use later pages.
                if previous == nil, hintsAvailable, response.statusCode == 200,
                   let raw = response.value(forHTTPHeaderField: "X-Paddock-Base-Seq"),
                   raw.utf8.count <= 19, let number = Int(raw), number >= 0, String(number) == raw {
                    baseSequence = number
                }
            }
            let page: RadarPage
            if response.statusCode == 304 {
                guard let cached, cached.tag != nil else { throw RadarError.invalidResponse }
                page = cached
            } else {
                let wire = try Self.decoder.decode(WirePage.self, from: data)
                guard wire.items.count <= 100 else { throw RadarError.invalidResponse }
                page = try RadarPage(cursor: cursor, nextCursor: wire.nextCursor,
                                     tag: response.value(forHTTPHeaderField: "ETag"),
                                     events: wire.items.map { try $0.event() })
            }
            if let next = page.nextCursor, next.isEmpty || next.count > 512 { throw RadarError.pagination }
            pages.append(page)
            cursor = page.nextCursor
        } while cursor != nil
        #if MUSE_INTEGRATION && targetEnvironment(simulator)
        if previous == nil && !fromHint { ArrivalClock.mark("INDEX_MAPPED") }
        #endif
        return RadarSnapshot(pages: pages, saved: [], mappingVersion: 2,
                             changeSequence: baseSequence, lastFullRead: .now,
                             hintsAvailable: hintsAvailable)
    }

    // Conditional pages remain authoritative for membership. Never alter the contents
    // of an ETagged page. Overlay newer revisions, just like a detail refresh.
    func incremental(previous: RadarSnapshot) async throws -> RadarSnapshot {
        var cancellations: [UUID: DropEvent] = [:]
        do {
            return try await readChanges(previous, cancellations: &cancellations)
        } catch var pending as PendingWithdrawal {
            pending.cancellations = Array(cancellations.values)
            throw pending
        } catch {
            guard !cancellations.isEmpty else { throw error }
            // A later broken page cannot leave a validated cancellation bookable.
            // Keep the previous cursor so the entire window will be retried.
            throw PendingWithdrawal(ids: [], cause: error, cancellations: Array(cancellations.values))
        }
    }

    private func readChanges(_ previous: RadarSnapshot,
                             cancellations: inout [UUID: DropEvent]) async throws -> RadarSnapshot {
        var seq = previous.changeSequence ?? 0
        var saved = RadarSnapshot.latest(previous.saved)
        var latest = RadarSnapshot.latest(previous.events + previous.saved)
        var next = previous
        let indexed = Set(previous.pages.flatMap { $0.events.map(\.id) })
        var required: [UUID: Int] = [:]
        for _ in 0..<4 {
            try Task.checkCancellation()
            var parts = URLComponents(url: endpoint.base.appendingPathComponent("v1/events/changes"),
                                      resolvingAgainstBaseURL: false)!
            parts.queryItems = [URLQueryItem(name: "since_seq", value: String(seq)),
                                URLQueryItem(name: "limit", value: "100")]
            guard let url = parts.url else { throw RadarError.pagination }
            let data: Data
            let response: HTTPURLResponse
            do {
                (data, response) = try await get(url, tag: nil)
            } catch RadarError.http(409), RadarError.http(410) {
                // Rebuild only from page one, never from a partial window or 304.
                guard required.isEmpty else { throw RadarError.pagination }
                return try await snapshot(previous: nil)
            }
            guard response.statusCode == 200, response.url == url else { throw RadarError.invalidResponse }
            let feed = try Self.decoder.decode(ChangePage.self, from: data)
            if let head = feed.head_seq, head >= 0, head < seq, required.isEmpty,
               feed.items.isEmpty, (feed.removed_event_ids ?? []).isEmpty, !feed.has_more {
                // Older servers report an out-of-range cursor as an empty HTTP 200.
                return try await snapshot(previous: nil)
            }
            let removed = Set(feed.removed_event_ids ?? [])
            let start = seq
            guard feed.items.count + (feed.removed_event_ids?.count ?? 0) <= 100,
                  !feed.items.isEmpty || !removed.isEmpty || !feed.has_more,
                  feed.head_seq.map({ feed.has_more ? $0 > feed.next_seq : $0 == feed.next_seq }) ?? true else {
                throw RadarError.pagination
            }
            var unknown = false
            for item in feed.items {
                guard item.seq > seq else { throw RadarError.pagination }
                seq = item.seq
                let event = try item.event.event()
                guard !removed.contains(event.id) else { throw RadarError.pagination }
                required[event.id] = max(required[event.id] ?? 0, event.revision ?? 0)
                guard indexed.contains(event.id), let current = latest[event.id] else {
                    unknown = true
                    continue
                }
                if RadarSnapshot.prefers(event, over: current) {
                    latest[event.id] = event
                    saved[event.id] = event
                }
            }
            guard removed.isEmpty ? feed.next_seq == seq : (feed.next_seq >= seq && feed.next_seq > start)
            else { throw RadarError.pagination }
            for item in feed.items {
                let id = item.event.id
                if let event = saved[id], event.lifecycle == .cancelled {
                    cancellations[id] = event
                }
            }
            if !removed.isEmpty {
                // Redacted rows have no public payload. Confirm membership on
                // the canonical list before acknowledging their final sequence.
                for id in removed { required.removeValue(forKey: id) }
                do {
                    return try await reconcileIndex(previous, required: required, through: feed.next_seq, removed: removed)
                } catch {
                    throw PendingWithdrawal(ids: removed, cause: error)
                }
            }
            next.changeSequence = seq
            if unknown {
                return try await reconcileIndex(previous, required: required, through: seq)
            }
            if !feed.has_more {
                next.saved = Array(saved.values)
                return next
            }
        }
        return try await reconcileIndex(previous, required: required, through: seq)
    }

    // A stale index (including a stale 304) must not acknowledge unseen changes.
    // One unconditional retry handles a lagging cache. Failure keeps the old cursor.
    private func reconcileIndex(_ previous: RadarSnapshot, required: [UUID: Int],
                                through sequence: Int, removed: Set<UUID> = []) async throws -> RadarSnapshot {
        for attempt in 0...1 {
            try Task.checkCancellation()
            var full = try await snapshot(previous: attempt == 0 ? previous : nil)
            let revisions = RadarSnapshot.latest(full.events)
            if removed.isDisjoint(with: revisions.keys),
               required.allSatisfy({ (revisions[$0.key]?.revision ?? -1) >= $0.value }) {
                full.changeSequence = sequence
                return full
            }
            if attempt == 0 { try await sleep(0.35) }
        }
        throw RadarError.invalidResponse
    }

    func event(id: UUID) async throws -> DropEvent {
        let url = endpoint.base.appendingPathComponent("v1/events").appendingPathComponent(id.uuidString.lowercased())
        let (data, response) = try await get(url, tag: nil, exactDetail: true)
        guard response.statusCode == 200 else { throw RadarError.invalidResponse }
        let event = try Self.decoder.decode(WireEvent.self, from: data).event()
        guard event.id == id else { throw RadarError.invalidEvent }
        return event
    }

    private func get(_ url: URL, tag: String?, coldStart: Bool = false,
                     exactDetail: Bool = false) async throws -> (Data, HTTPURLResponse) {
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 12)
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.setValue(tag, forHTTPHeaderField: "If-None-Match")
        if tag == nil { request.setValue("no-cache", forHTTPHeaderField: "Cache-Control") }
        if fromHint { request.setValue("stream", forHTTPHeaderField: "X-Paddock-Refresh") }
        for attempt in 0...(coldStart ? 3 : 2) {
            try Task.checkCancellation()
            do {
                #if MUSE_INTEGRATION && targetEnvironment(simulator)
                #if PADDOCK_CLOUD_TEST
                if url.lastPathComponent == "events" { ArrivalClock.mark("INDEX_ATTEMPT_\(attempt)") }
                #endif
                if coldStart { ArrivalClock.mark("COLD_START_\(attempt)") }
                if fromHint && url.lastPathComponent == "events" {
                    ArrivalClock.mark(attempt == 0 ? "LIST_REQUEST" : "LIST_RETRY")
                }
                #endif
                let (data, result) = try await session.data(for: request)
                guard let http = result as? HTTPURLResponse else { throw RadarError.invalidResponse }
                // Neither a ticket URL nor a withdrawal may come from a redirected resource.
                if exactDetail && http.url != url { throw RadarError.invalidResponse }
                #if MUSE_INTEGRATION && targetEnvironment(simulator)
                #if PADDOCK_CLOUD_TEST
                if url.lastPathComponent == "events" { ArrivalClock.mark("INDEX_HTTP_\(http.statusCode)") }
                #endif
                if coldStart && http.statusCode == 200 { ArrivalClock.mark("COLD_INDEX") }
                if fromHint && http.statusCode == 200 {
                    ArrivalClock.mark(url.lastPathComponent == "changes" ? "DELTA_READ" : "LIST_READ")
                }
                #endif
                if http.statusCode == 200 || http.statusCode == 304 { return (data, http) }
                let status = http.statusCode
                guard [408, 429, 500, 502, 503, 504].contains(status) else { throw RadarError.http(status) }
                var delay = Double(attempt + 1) / 2
                let now = Date.now
                if let header = http.value(forHTTPHeaderField: "Retry-After") {
                    guard let until = RadarRefreshCadence.retryDate(header, now: now) else {
                        throw RadarError.retryLater(status, now.addingTimeInterval(300))
                    }
                    let wait = until.timeIntervalSince(now)
                    guard wait <= 5, attempt < 2 else { throw RadarError.retryLater(status, until) }
                    delay = max(delay, wait)
                } else if status == 429 {
                    throw RadarError.retryLater(status, now.addingTimeInterval(60))
                }
                guard attempt < 2 else { throw RadarError.http(status) }
                try await sleep(delay)
            } catch let error as URLError {
                #if MUSE_INTEGRATION && PADDOCK_CLOUD_TEST && targetEnvironment(simulator)
                if url.lastPathComponent == "events" {
                    ArrivalClock.mark("INDEX_URL_\(error.code.rawValue)")
                }
                #endif
                // No cached page or stream is available on first launch. One
                // final timeout recovery avoids the five-minute error cadence.
                // Server denials, cooldowns and certificate errors never enter here.
                if coldStart, attempt == 2, error.code == .timedOut {
                    try await sleep(3)
                    continue
                }
                guard attempt < 2, [.timedOut, .networkConnectionLost, .cannotConnectToHost, .dnsLookupFailed].contains(error.code)
                else { throw error }
                try await sleep(Double(attempt + 1) / 2)
            }
        }
        throw RadarError.invalidResponse
    }

    private static var decoder: JSONDecoder {
        let decoder = JSONDecoder()
        let whole = ISO8601DateFormatter()
        let fraction = ISO8601DateFormatter()
        fraction.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        decoder.dateDecodingStrategy = .custom { decoder in
            let value = try decoder.singleValueContainer().decode(String.self)
            guard let date = fraction.date(from: value) ?? whole.date(from: value) else { throw RadarError.invalidEvent }
            return date
        }
        return decoder
    }
}

private struct ChangePage: Decodable {
    struct Item: Decodable {
        let seq: Int
        let event: WireEvent
    }
    let items: [Item]
    let next_seq: Int
    let has_more: Bool
    let removed_event_ids: [UUID]?
    let head_seq: Int?
}

private struct WirePage: Decodable {
    let items: [WireEvent]
    let nextCursor: String?
    enum CodingKeys: String, CodingKey { case items, nextCursor = "next_cursor" }
    init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        items = try values.decode([WireEvent].self, forKey: .items)
        nextCursor = try values.decode(String?.self, forKey: .nextCursor)
    }
}

private struct WireEvent: Decodable {
    struct Source: Decodable {
        let source_id: String
        let source_url: String
        let observed_at: Date
    }
    let id: UUID
    let revision: Int
    let kind: String
    let title: String
    let lifecycle: EventLifecycle
    let sources: [Source]
    let team, location, start_date, end_date, known_until_date, time_zone: String?
    let starts_at, ends_at, booking_at, announced_at: Date?
    let booking_channel, poster_url, accent_hex, summary, cover_title, edition: String?

    let activity_category, organizer, region, venue, booking_url, booking_status: String?
    let drivers: [String]?
    let last_verified_at, booking_valid_until: Date?

    let coordinates: EventCoordinates?
    let pricing: EventPricing?
    let official_announcement_url: String?

    func event() throws -> DropEvent {
        guard revision > 0, !title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, !sources.isEmpty,
              [start_date, end_date, known_until_date].compactMap({ $0 }).allSatisfy(Self.isCivilDate),
              known_until_date == nil || (start_date == nil && end_date == nil && starts_at == nil && ends_at == nil),
              end_date == nil || (start_date != nil && start_date! <= end_date!),
              ends_at == nil || (starts_at != nil && starts_at! <= ends_at!)
        else { throw RadarError.invalidEvent }
        let attributions = try sources.map { source in
            guard !source.source_id.isEmpty, let url = DropEvent.webURL(source.source_url) else { throw RadarError.invalidEvent }
            return EventSource(sourceID: source.source_id, sourceURL: url, observedAt: source.observed_at)
        }
        let categories: [String: EventCategory] = ["race_weekend": .raceWeekend, "popup": .popup,
                                                  "merch_drop": .merchDrop, "watch_party": .watchParty]
        return DropEvent(id: id, title: title, team: team.flatMap(TeamLivery.init(rawValue:)), category: categories[kind] ?? .other,
                         location: location ?? [venue, region].compactMap { $0 }.joined(separator: ", "), bookingStartTime: booking_at, bookingChannel: booking_channel ?? "",
                         posterURL: poster_url ?? "", accentHex: accent_hex ?? "77777D", summary: summary ?? "",
                         coverTitle: cover_title ?? title, edition: edition ?? "", timeZoneID: time_zone ?? "", announcedAt: announced_at,
                         revision: revision, publishedLifecycle: lifecycle, startDate: start_date, endDate: end_date,
                         knownUntilDate: known_until_date,
                         startsAt: starts_at, endsAt: ends_at, attributions: attributions, activityCategory: activity_category,
                         organizer: organizer, region: region, venue: venue, drivers: drivers, officialBooking: booking_url,
                         bookingStatus: booking_status, verifiedAt: last_verified_at, coordinates: coordinates, pricing: pricing,
                         announcementURL: official_announcement_url.flatMap(DropEvent.webURL),
                         bookingValidUntil: booking_valid_until)
    }

    private static func isCivilDate(_ text: String) -> Bool {
        let parts = text.split(separator: "-", omittingEmptySubsequences: false)
        guard parts.map(\.count) == [4, 2, 2],
              parts.allSatisfy({ $0.allSatisfy { $0.isASCII && $0.isNumber } }),
              let year = Int(parts[0]), year > 0,
              let month = Int(parts[1]), let day = Int(parts[2]) else { return false }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = .gmt
        let components = DateComponents(year: year, month: month, day: day)
        return components.isValidDate(in: calendar)
    }
}


/// The stream can wake a reader. Only a committed REST snapshot advances its cursor.
struct RadarHint {
    // One confirmed pulse per 12 s on a healthy stream. A missed heartbeat
    // alone is not a reason to download the index, two misses restore polling.
    private var reader: String?
    private var pulse: Date?
    private var pending = 0

    mutating func received(_ line: String, readerKey: String, now: Date) {
        let sequence = Self.sequence(line)
        guard line == ": keepalive" || sequence != nil else { return }
        if reader != readerKey { pending = 0 }
        pending = max(pending, sequence ?? 0)
        reader = readerKey
        pulse = now
    }

    func covers(_ readerKey: String, through sequence: Int?, lastIndex: Date?, now: Date) -> Bool {
        guard readerKey == reader, let pulse, let lastIndex else { return false }
        return (0..<27).contains(now.timeIntervalSince(pulse)) &&
            (0..<1800).contains(now.timeIntervalSince(lastIndex)) &&
            (pending > 0 || (sequence ?? 0) == 0) && pending <= (sequence ?? 0)
    }

    static func sequence(_ line: String) -> Int? {
        guard line.hasPrefix("data: "), (7...25).contains(line.utf8.count) else { return nil }
        let value = line.dropFirst(6)
        guard let seq = Int(value), seq > 0, String(seq) == value else { return nil }
        return seq
    }

    static func backoff(_ previous: Int) -> Int { min(60, max(2, min(previous, 30) * 2)) }
}

#if MUSE_INTEGRATION && targetEnvironment(simulator)
// Simulator-only, numeric wall-clock markers. No URLs, user data or event payloads.
enum ArrivalClock {
    #if PADDOCK_CLOUD_TEST
    private static let launch = Int64(Date().timeIntervalSince1970 * 1000)
    #endif
    static func mark(_ name: String) {
        #if PADDOCK_CLOUD_TEST
        // The test deliberately relaunches the app and keeps the first
        // timestamps for benchmark comparisons. Keep launch traces separate.
        let trace = FileManager.default.temporaryDirectory.appendingPathComponent("trace-\(launch)-" + name)
        #endif
        let ms = Int64(Date().timeIntervalSince1970 * 1000)
        let path = FileManager.default.temporaryDirectory.appendingPathComponent("arrival-" + name)
        try? Data(String(ms).utf8).write(to: path, options: .withoutOverwriting)
        #if PADDOCK_CLOUD_TEST
        try? Data(String(ms).utf8).write(to: trace, options: .withoutOverwriting)
        #endif
    }
}
#endif
