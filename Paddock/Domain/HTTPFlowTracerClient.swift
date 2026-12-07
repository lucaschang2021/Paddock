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
    var projection: RadarPage?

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
        // The native projection has a 100-row limit and no cursor. The canonical
        // index supplies the full membership, lifecycle and nullable source facts.
        var nativeURL = URLComponents(url: endpoint.base.appendingPathComponent("v1/ios/drop-events"), resolvingAgainstBaseURL: false)!
        nativeURL.queryItems = [URLQueryItem(name: "limit", value: "100"), URLQueryItem(name: "preserve_null_team", value: "true")]
        let (bytes, response) = try await get(nativeURL.url!, tag: previous?.projection?.tag)
        let projection: RadarPage
        if response.statusCode == 304 {
            guard let cached = previous?.projection, cached.tag != nil else { throw RadarError.invalidResponse }
            projection = cached
        } else {
            let records = try Self.decoder.decode([DropEvent].self, from: bytes)
            guard records.count <= 100, records.allSatisfy({ ($0.revision ?? 0) > 0 }) else { throw RadarError.invalidEvent }
            projection = RadarPage(tag: response.value(forHTTPHeaderField: "ETag"), events: records)
        }
        let projected = RadarSnapshot.latest(projection.events)
        var pages: [RadarPage] = []
        var cursor: String?
        var seen = Set<String>()
        var cachedPages: [String: RadarPage] = [:]
        for page in previous?.pages ?? [] { cachedPages[page.cursor ?? ""] = page }
        repeat {
            try Task.checkCancellation()
            guard pages.count < 1000, seen.insert(cursor ?? "").inserted else { throw RadarError.pagination }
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
                page = cached
            } else {
                let wire = try Self.decoder.decode(WirePage.self, from: data)
                guard wire.items.count <= 100 else { throw RadarError.invalidResponse }
                page = try RadarPage(cursor: cursor, nextCursor: wire.nextCursor,
                                     tag: response.value(forHTTPHeaderField: "ETag"),
                                     events: wire.items.map { try $0.event(projected: projected[$0.id]) })
            }
            if let next = page.nextCursor, next.isEmpty || next.count > 512 { throw RadarError.pagination }
            pages.append(page)
            cursor = page.nextCursor
        } while cursor != nil
        return RadarSnapshot(pages: pages, saved: [], projection: projection)
    }

    func event(id: UUID) async throws -> DropEvent {
        let url = endpoint.base.appendingPathComponent("v1/events").appendingPathComponent(id.uuidString.lowercased())
        let (data, response) = try await get(url, tag: nil)
        guard response.statusCode == 200 else { throw RadarError.invalidResponse }
        let event = try Self.decoder.decode(WireEvent.self, from: data).event()
        guard event.id == id else { throw RadarError.invalidEvent }
        return event
    }

    private func get(_ url: URL, tag: String?) async throws -> (Data, HTTPURLResponse) {
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 12)
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.setValue(tag, forHTTPHeaderField: "If-None-Match")
        for attempt in 0...2 {
            try Task.checkCancellation()
            do {
                let (data, result) = try await session.data(for: request)
                guard let http = result as? HTTPURLResponse else { throw RadarError.invalidResponse }
                if http.statusCode == 200 || http.statusCode == 304 { return (data, http) }
                guard attempt < 2, [408, 429, 500, 502, 503, 504].contains(http.statusCode)
                else { throw RadarError.http(http.statusCode) }
                var delay = Double(attempt + 1) / 2
                if let header = http.value(forHTTPHeaderField: "Retry-After") {
                    // Leave a longer or date-based server cooldown for a later user refresh.
                    guard let seconds = Int(header), (0...5).contains(seconds) else { throw RadarError.http(http.statusCode) }
                    delay = max(delay, Double(seconds))
                }
                try await sleep(delay)
            } catch let error as URLError {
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
    let team, location, start_date, end_date, time_zone: String?
    let starts_at, ends_at, booking_at, announced_at: Date?
    let booking_channel, poster_url, accent_hex, summary, cover_title, edition: String?

    let activity_category, organizer, region, venue, booking_url, booking_status: String?
    let drivers: [String]?
    let last_verified_at: Date?

    func event(projected: DropEvent? = nil) throws -> DropEvent {
        let native = projected?.revision == revision ? projected : nil
        guard revision > 0, !title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, !sources.isEmpty,
              [start_date, end_date].compactMap({ $0 }).allSatisfy(Self.isCivilDate),
              end_date == nil || (start_date != nil && start_date! <= end_date!),
              ends_at == nil || (starts_at != nil && starts_at! <= ends_at!)
        else { throw RadarError.invalidEvent }
        let attributions = try sources.map { source in
            guard !source.source_id.isEmpty, let url = DropEvent.webURL(source.source_url) else { throw RadarError.invalidEvent }
            return EventSource(sourceID: source.source_id, sourceURL: url, observedAt: source.observed_at)
        }
        let categories: [String: EventCategory] = ["race_weekend": .raceWeekend, "popup": .popup,
                                                  "merch_drop": .merchDrop, "watch_party": .watchParty]
        return DropEvent(id: id, title: native?.title ?? title, team: team.flatMap(TeamLivery.init(rawValue:)), category: categories[kind] ?? native?.category ?? .other,
                         location: location ?? [venue, region].compactMap { $0 }.joined(separator: ", "), bookingStartTime: booking_at, bookingChannel: booking_channel ?? "",
                         posterURL: native?.posterURL ?? poster_url ?? "", accentHex: native?.accentHex ?? accent_hex ?? "77777D", summary: summary ?? "",
                         coverTitle: native?.coverTitle ?? cover_title ?? title, edition: native?.edition ?? edition ?? "", timeZoneID: time_zone ?? "", announcedAt: announced_at,
                         revision: revision, publishedLifecycle: lifecycle, startDate: start_date, endDate: end_date,
                         startsAt: starts_at, endsAt: ends_at, attributions: attributions, activityCategory: activity_category,
                         organizer: organizer, region: region, venue: venue, drivers: drivers, officialBooking: booking_url,
                         bookingStatus: booking_status, verifiedAt: last_verified_at)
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
