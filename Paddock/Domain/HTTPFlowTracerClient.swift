import Foundation
import os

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

    var errorDescription: String? {
        switch self {
        case .invalidEndpoint: "请输入有效的 HTTPS API 根地址。"
        case .invalidResponse: "服务返回了无法读取的活动列表。"
        case .invalidEvent: "服务返回的活动信息不完整。"
        case .pagination: "活动列表的分页信息无效。"
        case .http(let status): "活动服务返回 HTTP \(status)。"
        }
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
    var didResetCache: Bool = false

    enum CodingKeys: String, CodingKey {
        case pages, saved, refreshedAt, mappingVersion, changeSequence, lastFullRead
    }

    var events: [DropEvent] {
        let ids = pages.flatMap { $0.events.map(\.id) }
        let latest = Self.latest(pages.flatMap(\.events) + saved)
        var seen = Set<UUID>()
        return ids.compactMap { seen.insert($0).inserted ? latest[$0] : nil }
    }

    static func latest(_ events: [DropEvent]) -> [UUID: DropEvent] {
        var result: [UUID: DropEvent] = [:]
        for event in events where (result[event.id]?.revision ?? 0) <= (event.revision ?? 0) {
            result[event.id] = event
        }
        return result
    }
}

struct HTTPFlowTracerClient: FlowTracerClient {
    private static let logger = Logger(subsystem: "com.paddock.reader", category: "radar")
    let endpoint: RadarEndpoint
    let session: URLSession
    private let sleep: (TimeInterval) async throws -> Void

    init(endpoint: RadarEndpoint, session: URLSession = .shared,
         sleep: @escaping (TimeInterval) async throws -> Void = { seconds in
             try await Task.sleep(nanoseconds: UInt64(seconds * 1_000_000_000))
         }) {
        self.endpoint = endpoint
        self.session = session
        self.sleep = sleep
    }

    func events() async throws -> [DropEvent] { try await snapshot(previous: nil).events }

    func snapshot(previous: RadarSnapshot?) async throws -> RadarSnapshot {
        var pages: [RadarPage] = []
        var cursor: String?
        var seen = Set<String>()
        var cachedPages: [String: RadarPage] = [:]
        var usedCachedPage = false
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
            let (data, response) = try await get(url, tag: cached?.tag)
            let page: RadarPage
            if response.statusCode == 304 {
                guard let cached, cached.tag != nil else { throw RadarError.invalidResponse }
                usedCachedPage = true
                page = cached
            } else {
                let wire = try Self.decoder.decode(WirePage.self, from: data)
                guard wire.items.count <= 100 else { throw RadarError.invalidResponse }
                let decodedEvents: [DropEvent] = wire.items.enumerated().compactMap { index, row in
                    guard let item = row.value else {
                        let reason = row.error.map { String(describing: $0) } ?? "unknown"
                        Self.logger.warning("Skipping undecodable event at index \(index, privacy: .public): \(reason, privacy: .public)")
                        return nil
                    }
                    do {
                        return try item.event(logger: Self.logger)
                    } catch {
                        Self.logger.warning("Skipping invalid event \(item.id.uuidString, privacy: .public): \(error.localizedDescription, privacy: .public)")
                        return nil
                    }
                }
                page = RadarPage(cursor: cursor, nextCursor: wire.nextCursor,
                                 tag: response.value(forHTTPHeaderField: "ETag"),
                                 events: decodedEvents)
            }
            if let next = page.nextCursor, next.isEmpty || next.count > 512 { throw RadarError.pagination }
            pages.append(page)
            cursor = page.nextCursor
        } while cursor != nil
        let previousPageEvents = RadarSnapshot.latest(previous?.pages.flatMap(\.events) ?? [])
        let incomingPageEvents = RadarSnapshot.latest(pages.flatMap(\.events))
        let revisionRegressed = incomingPageEvents.contains { id, incoming in
            guard let oldRev = previousPageEvents[id]?.revision, let newRev = incoming.revision else { return false }
            return newRev < oldRev
        }
        if revisionRegressed {
            Self.logger.warning("Detected server revision regression on full read; resetting snapshot cache.")
            if usedCachedPage {
                var fresh = try await snapshot(previous: nil)
                fresh.didResetCache = true
                return fresh
            }
            return RadarSnapshot(pages: pages, saved: [], mappingVersion: 2,
                                 changeSequence: nil, lastFullRead: .now, didResetCache: true)
        }
        return RadarSnapshot(pages: pages, saved: [], mappingVersion: 2,
                             changeSequence: previous?.changeSequence, lastFullRead: .now)
    }

    // Conditional pages remain authoritative for membership. Never alter the contents
    // of an ETagged page. Overlay newer revisions, just like a detail refresh.
    func incremental(previous: RadarSnapshot) async throws -> RadarSnapshot {
        var seq = previous.changeSequence ?? 0
        var saved = RadarSnapshot.latest(previous.saved)
        var latest = RadarSnapshot.latest(previous.events + previous.saved)
        var next = previous
        next.didResetCache = false
        for _ in 0..<4 {
            try Task.checkCancellation()
            var parts = URLComponents(url: endpoint.base.appendingPathComponent("v1/events/changes"),
                                      resolvingAgainstBaseURL: false)!
            parts.queryItems = [URLQueryItem(name: "since_seq", value: String(seq)),
                                URLQueryItem(name: "limit", value: "100")]
            guard let url = parts.url else { throw RadarError.pagination }
            let (data, response) = try await get(url, tag: nil)
            guard response.statusCode == 200 else { throw RadarError.invalidResponse }
            let feed = try Self.decoder.decode(ChangePage.self, from: data)
            guard feed.items.count <= 100, !feed.items.isEmpty || !feed.has_more else {
                throw RadarError.pagination
            }
            if let head = feed.head_seq, head < seq {
                Self.logger.warning("Server head_seq \(head, privacy: .public) < stored changeSequence \(seq, privacy: .public); resetting cache.")
                var full = try await snapshot(previous: nil)
                full.changeSequence = max(0, head)
                full.didResetCache = true
                return full
            }
            if feed.items.isEmpty && !feed.has_more && feed.next_seq < seq {
                Self.logger.warning("Server next_seq \(feed.next_seq, privacy: .public) < stored changeSequence \(seq, privacy: .public); resetting cache.")
                var full = try await snapshot(previous: nil)
                full.changeSequence = max(0, feed.next_seq)
                full.didResetCache = true
                return full
            }
            var reconcileMembership = false
            for item in feed.items {
                guard item.seq > seq else { throw RadarError.pagination }
                seq = item.seq
                if item.notification_type == "event_withdrawn" || item.notification_type == "event_unpublished" {
                    reconcileMembership = true
                    continue
                }
                guard let wire = item.event.value else {
                    let reason = item.event.error.map { String(describing: $0) } ?? "unknown"
                    Self.logger.warning("Skipping undecodable change event at seq \(item.seq, privacy: .public): \(reason, privacy: .public)")
                    continue
                }
                let event: DropEvent
                do {
                    event = try wire.event(logger: Self.logger)
                } catch {
                    Self.logger.warning("Skipping invalid change event \(wire.id.uuidString, privacy: .public) at seq \(item.seq, privacy: .public): \(error.localizedDescription, privacy: .public)")
                    continue
                }
                guard let current = latest[event.id] else { reconcileMembership = true; continue }
                if (event.revision ?? 0) > (current.revision ?? 0) {
                    latest[event.id] = event
                    saved[event.id] = event
                }
            }
            guard feed.next_seq == seq else { throw RadarError.pagination }
            next.changeSequence = seq
            if reconcileMembership {
                // New identities or withdrawn events must reconcile against the canonical index.
                var full = try await snapshot(previous: previous)
                full.changeSequence = full.didResetCache ? nil : seq
                return full
            }
            if !feed.has_more {
                next.saved = Array(saved.values)
                return next
            }
        }
        var full = try await snapshot(previous: previous)
        full.changeSequence = full.didResetCache ? nil : seq
        return full
    }

    func event(id: UUID) async throws -> DropEvent {
        let url = endpoint.base.appendingPathComponent("v1/events").appendingPathComponent(id.uuidString.lowercased())
        let (data, response) = try await get(url, tag: nil)
        guard response.statusCode == 200 else { throw RadarError.invalidResponse }
        let event = try Self.decoder.decode(WireEvent.self, from: data).event(logger: Self.logger)
        guard event.id == id else { throw RadarError.invalidEvent }
        return event
    }

    private func get(_ url: URL, tag: String?) async throws -> (Data, HTTPURLResponse) {
        for attempt in 0...2 {
            try Task.checkCancellation()
            var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData,
                                     timeoutInterval: attempt == 0 ? 6 : 8)
            request.setValue("application/json", forHTTPHeaderField: "Accept")
            request.setValue(tag, forHTTPHeaderField: "If-None-Match")
            do {
                let (data, result) = try await session.data(for: request)
                guard let http = result as? HTTPURLResponse else { throw RadarError.invalidResponse }
                if http.statusCode == 200 || http.statusCode == 304 { return (data, http) }
                guard attempt < 2, [408, 429, 500, 502, 503, 504].contains(http.statusCode)
                else { throw RadarError.http(http.statusCode) }
                var delay = Double(attempt + 1) * 0.4
                if let header = http.value(forHTTPHeaderField: "Retry-After") {
                    // Leave a longer or date-based server cooldown for a later user refresh.
                    guard let seconds = Int(header), (0...5).contains(seconds) else { throw RadarError.http(http.statusCode) }
                    delay = max(delay, Double(seconds))
                }
                try await sleep(delay)
            } catch let error as URLError {
                guard attempt < 2, [.timedOut, .networkConnectionLost, .cannotConnectToHost, .dnsLookupFailed].contains(error.code)
                else { throw error }
                try await sleep(Double(attempt + 1) * 0.4)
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

private struct Failable<Value: Decodable>: Decodable {
    let value: Value?
    let error: Error?

    init(from decoder: Decoder) throws {
        do {
            value = try Value(from: decoder)
            error = nil
        } catch {
            value = nil
            self.error = error
        }
    }
}

private struct ChangePage: Decodable {
    struct Item: Decodable {
        let seq: Int
        let notification_type: String?
        let event: Failable<WireEvent>
    }
    let items: [Item]
    let next_seq: Int
    let has_more: Bool
    let head_seq: Int?
}

private struct WirePage: Decodable {
    let items: [Failable<WireEvent>]
    let nextCursor: String?
    enum CodingKeys: String, CodingKey { case items, nextCursor = "next_cursor" }
    init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        items = try values.decode([Failable<WireEvent>].self, forKey: .items)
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
    let sources: [Failable<Source>]?
    let team, location, start_date, end_date, time_zone: String?
    let starts_at, ends_at, booking_at, announced_at: Date?
    let booking_channel, poster_url, accent_hex, summary, cover_title, edition: String?

    let activity_category, organizer, region, venue, booking_url, booking_status: String?
    let drivers: [String]?
    let last_verified_at: Date?

    let coordinates: EventCoordinates?
    let pricing: EventPricing?
    let official_announcement_url: String?

    func event(logger: Logger? = nil) throws -> DropEvent {
        guard revision > 0, !title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
              [start_date, end_date].compactMap({ $0 }).allSatisfy(Self.isCivilDate),
              end_date == nil || (start_date != nil && start_date! <= end_date!),
              ends_at == nil || (starts_at != nil && starts_at! <= ends_at!)
        else { throw RadarError.invalidEvent }
        let eventID = id.uuidString
        let attributions: [EventSource] = (sources ?? []).compactMap { entry in
            guard let source = entry.value else {
                let reason = entry.error.map { String(describing: $0) } ?? "unknown"
                logger?.warning("Skipping malformed source entry for event \(eventID, privacy: .public): \(reason, privacy: .public)")
                return nil
            }
            guard !source.source_id.isEmpty, let url = DropEvent.webURL(source.source_url) else {
                logger?.warning("Skipping invalid source URL for event \(eventID, privacy: .public) source=\(source.source_id, privacy: .public)")
                return nil
            }
            return EventSource(sourceID: source.source_id, sourceURL: url, observedAt: source.observed_at)
        }
        let categories: [String: EventCategory] = ["race_weekend": .raceWeekend, "popup": .popup,
                                                  "merch_drop": .merchDrop, "watch_party": .watchParty]
        return DropEvent(id: id, title: title, team: team.flatMap(TeamLivery.init(rawValue:)), category: categories[kind] ?? .other,
                         location: location ?? [venue, region].compactMap { $0 }.joined(separator: ", "), bookingStartTime: booking_at, bookingChannel: booking_channel ?? "",
                         posterURL: poster_url ?? "", accentHex: accent_hex ?? "77777D", summary: summary ?? "",
                         coverTitle: cover_title ?? title, edition: edition ?? "", timeZoneID: time_zone ?? "", announcedAt: announced_at,
                         revision: revision, publishedLifecycle: lifecycle, startDate: start_date, endDate: end_date,
                         startsAt: starts_at, endsAt: ends_at, attributions: attributions, activityCategory: activity_category,
                         organizer: organizer, region: region, venue: venue, drivers: drivers, officialBooking: booking_url,
                         bookingStatus: booking_status, verifiedAt: last_verified_at, coordinates: coordinates, pricing: pricing,
                         announcementURL: official_announcement_url.flatMap(DropEvent.webURL))
    }

    private static func isCivilDate(_ text: String) -> Bool {
        let parts = text.split(separator: "-", omittingEmptySubsequences: false)
        guard parts.map(\.count) == [4, 2, 2], let year = Int(parts[0]), let month = Int(parts[1]), let day = Int(parts[2]) else { return false }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = .gmt
        let components = DateComponents(year: year, month: month, day: day)
        return components.isValidDate(in: calendar)
    }
}
