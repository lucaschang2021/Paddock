import Foundation

enum TeamLivery: String, CaseIterable, Codable, Identifiable {
    case mercedes, ferrari, mclaren, redbull
    case astonMartin = "aston_martin", alpine, williams, rb, haas, audi, cadillac
    case official = "f1_official"

    var id: Self { self }

    var title: String {
        switch self {
        case .mercedes: "梅赛德斯-AMG"
        case .ferrari: "法拉利"
        case .mclaren: "迈凯伦"
        case .redbull: "红牛"
        case .astonMartin: "阿斯顿·马丁"
        case .alpine: "Alpine"
        case .williams: "威廉姆斯"
        case .rb: "Racing Bulls"
        case .haas: "哈斯"
        case .audi: "奥迪"
        case .cadillac: "凯迪拉克"
        case .official: "Formula 1"
        }
    }

    var hex: String {
        switch self {
        case .mercedes: "00D2BE"
        case .ferrari: "DC0000"
        case .mclaren: "FF8000"
        case .redbull: "3671C6"
        default: "77777D"
        }
    }
}

enum EventCategory: String, Codable {
    case popup, merchDrop, watchParty, raceWeekend, other

    var title: String {
        switch self {
        case .popup: "线下快闪"
        case .merchDrop: "限定发售"
        case .watchParty: "观赛派对"
        case .raceWeekend: "比赛周末"
        case .other: "其他活动"
        }
    }
}

enum EventLifecycle: String, Codable {
    case scheduled, postponed, cancelled, completed
}

enum SourcePlatform: String, Codable, Equatable {
    case instagram, xiaohongshu, douyin, threads, official, web

    var isSocial: Bool {
        switch self {
        case .instagram, .xiaohongshu, .douyin, .threads: true
        case .official, .web: false
        }
    }
}

struct EventSource: Codable, Hashable {
    let sourceID: String
    let sourceURL: URL
    let observedAt: Date

    static let socialSourceIDs: Set<String> = [
        "muse-instagram-cloud",
        "muse-xiaohongshu-cloud",
        "muse-douyin-cloud",
        "muse-threads-cloud"
    ]

    var platform: SourcePlatform {
        let host = (sourceURL.host ?? "").lowercased()
        let id = sourceID.lowercased()
        if host == "instagram.com" || host.hasSuffix(".instagram.com") || id == "muse-instagram-cloud" {
            return .instagram
        }
        if host == "xiaohongshu.com" || host.hasSuffix(".xiaohongshu.com") || id == "muse-xiaohongshu-cloud" {
            return .xiaohongshu
        }
        if host == "douyin.com" || host.hasSuffix(".douyin.com") || id == "muse-douyin-cloud" {
            return .douyin
        }
        if host == "threads.net" || host.hasSuffix(".threads.net")
            || host == "threads.com" || host.hasSuffix(".threads.com")
            || id == "muse-threads-cloud" {
            return .threads
        }
        if id == "muse-official-cloud" || id.hasPrefix("official-") || id.contains("-official") {
            return .official
        }
        return .web
    }

    var isSocialFeed: Bool {
        Self.socialSourceIDs.contains(sourceID.lowercased()) || platform.isSocial
    }

    var displayLabel: String {
        switch platform {
        case .instagram: return "Instagram"
        case .xiaohongshu: return "小红书"
        case .douyin: return "抖音"
        case .threads: return "Threads"
        case .official:
            if let domain = Self.cleanHost(sourceURL.host) {
                return "官方公告 · \(domain)"
            }
            return "官方公告"
        case .web:
            return Self.cleanHost(sourceURL.host) ?? sourceID
        }
    }

    private static func cleanHost(_ raw: String?) -> String? {
        guard var host = raw?.lowercased(), !host.isEmpty else { return nil }
        if host.hasPrefix("www.") { host.removeFirst(4) }
        return host.isEmpty ? nil : host
    }
}

struct EventCoordinates: Codable, Hashable {
    let latitude, longitude: Double
}

struct EventPricing: Codable, Hashable {
    let amount_min, amount_max: Double?
    let currency, display_label: String?
}

struct DropEvent: Identifiable, Codable, Hashable {
    let id: UUID
    let title: String
    let team: TeamLivery?
    let category: EventCategory
    let location: String
    let bookingStartTime: Date?
    let bookingChannel: String
    let posterURL: String
    let accentHex: String
    let summary: String

    // Editorial metadata for the bundled edition.
    let coverTitle: String
    let edition: String
    let timeZoneID: String
    let announcedAt: Date?

    // Absent in the original, on-device Sprint 001 edition.
    var revision: Int?
    var publishedLifecycle: EventLifecycle?
    var startDate: String?
    var endDate: String?
    var startsAt: Date?
    var endsAt: Date?
    var attributions: [EventSource]?

    var activityCategory: String?
    var organizer: String?
    var region: String?
    var venue: String?
    var drivers: [String]?
    var officialBooking: String?
    var bookingStatus: String?
    var verifiedAt: Date?
    var coordinates: EventCoordinates?
    var pricing: EventPricing?
    var announcementURL: URL?
    var unpublished: Bool?

    var typeTitle: String {
        switch activityCategory {
        case "driver_appearance": "车手见面会"
        case "team_fan_event": "车迷活动"
        case "sponsor_activation": "赞助商活动"
        case "popup_store": "品牌快闪"
        case "f1_exhibition": "赛车展览"
        case "f1_arcade_event": "模拟赛车活动"
        case "themed_exhibition_collab": "主题联展"
        case "race_weekend": "比赛周末"
        default: category.title
        }
    }

    var bookingText: String { Self.bookingText(for: bookingStatus) }

    static func bookingText(for status: String?) -> String {
        switch status {
        case "announced": "预约已公布"
        case "open": "可预约"
        case "reopened": "重新开放预约"
        case "waitlist": "候补登记"
        case "sold_out": "已售罄"
        case "closed": "预约已关闭"
        default: "预约状态待公布"
        }
    }

    var upcomingBookingTime: Date? {
        ["sold_out", "closed", "open", "reopened", "waitlist"].contains(bookingStatus ?? "") ? nil : bookingStartTime
    }

    var sources: [EventSource] { attributions ?? [] }
    var lastObservedAt: Date? { sources.map(\.observedAt).max() }
    var lifecycle: EventLifecycle { publishedLifecycle ?? .scheduled }
    var isSample: Bool { revision == nil }
    var isUnpublished: Bool { unpublished == true }
    var requiresVerifiedBooking: Bool { sources.isEmpty || sources.contains(where: \.isSocialFeed) }
    var bookingURL: URL? {
        guard !isSample, !isUnpublished, lifecycle == .scheduled, !hasFinished(at: .now) else { return nil }
        if requiresVerifiedBooking {
            guard ["open", "reopened", "waitlist"].contains(bookingStatus ?? ""),
                  let officialBooking else { return nil }
            return Self.webURL(officialBooking)
        }
        guard !["closed", "sold_out", "cancelled", "announced"].contains(bookingStatus ?? "") else { return nil }
        return Self.webURL(officialBooking ?? bookingChannel)
    }
    var remotePosterURL: URL? { isSample ? nil : Self.webURL(posterURL) }

    // Accept a complete backend-provided link. Descriptive booking channels remain text.
    static func webURL(_ text: String) -> URL? {
        guard !text.isEmpty, text.rangeOfCharacter(from: .whitespacesAndNewlines) == nil,
              let parts = URLComponents(string: text, encodingInvalidCharacters: false), parts.scheme?.lowercased() == "https",
              let host = parts.host, !host.isEmpty, parts.user == nil, parts.password == nil
        else { return nil }
        return parts.url
    }

    var posterName: String { isSample ? URL(string: posterURL)?.host ?? "" : id.uuidString.lowercased() }

    var knownTimeZone: TimeZone? { TimeZone(identifier: timeZoneID) }
    var timeZone: TimeZone { knownTimeZone ?? .gmt }

    func formattedTimestamp(_ date: Date, locale: Locale, fallbackZone: TimeZone = .current) -> String {
        let zone = knownTimeZone ?? fallbackZone
        let style = Date.FormatStyle(date: .abbreviated, time: .shortened, locale: locale, timeZone: zone)
        if let knownTimeZone {
            return date.formatted(style) + " · " + knownTimeZone.identifier
        }
        return date.formatted(style)
    }

    func formattedOccurrence(locale: Locale, postponedPrefix: String = "原定",
                             pendingText: String = "举办时间待公布",
                             fallbackZone: TimeZone = .current) -> String {
        let base: String?
        if let startsAt {
            base = [formattedTimestamp(startsAt, locale: locale, fallbackZone: fallbackZone),
                    endsAt.map { formattedTimestamp($0, locale: locale, fallbackZone: fallbackZone) }]
                .compactMap { $0 }.joined(separator: " — ")
        } else if let startDate {
            base = [startDate, endDate == startDate ? nil : endDate].compactMap { $0 }.joined(separator: " — ")
        } else {
            base = nil
        }
        guard let base else { return pendingText }
        return lifecycle == .postponed ? "\(postponedPrefix) \(base)" : base
    }

    /// The final published civil day is inclusive in the venue's time zone.
    static func localDays(first: String, last: String?, zone: TimeZone) -> DateInterval? {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = zone
        let format = DateFormatter()
        format.locale = Locale(identifier: "en_US_POSIX")
        format.calendar = calendar
        format.timeZone = zone
        format.dateFormat = "yyyy-MM-dd"
        format.isLenient = false
        let lastDay = last ?? first
        guard let start = format.date(from: first), let inclusive = format.date(from: lastDay),
              format.string(from: start) == first, format.string(from: inclusive) == lastDay,
              inclusive >= start, let end = calendar.date(byAdding: .day, value: 1, to: inclusive)
        else { return nil }
        return DateInterval(start: start, end: end)
    }

    var keepsakeUnlockDate: Date? {
        guard !isSample, lifecycle == .scheduled else { return nil }
        if let endsAt { return endsAt }
        guard let endDate, let zone = TimeZone(identifier: timeZoneID) else { return nil }
        return Self.localDays(first: endDate, last: nil, zone: zone)?.end
    }

    func hasFinished(at time: Date) -> Bool {
        !isSample && (lifecycle == .completed || keepsakeUnlockDate.map { $0 <= time } == true)
    }

    /// An editable suggestion only for a new entry. Civil dates belong to
    /// the venue. Never turn a missing start time into a published fact.
    func suggestedAttendance(at now: Date, fallbackZone: TimeZone = .current) -> Date {
        let zone = TimeZone(identifier: timeZoneID) ?? fallbackZone
        let days = startDate.flatMap { Self.localDays(first: $0, last: endDate, zone: zone) }
        if let days, days.start <= now, now < days.end, endsAt.map({ now <= $0 }) ?? true {
            return now
        }
        if let startsAt, startsAt <= now { return startsAt }
        guard let days, days.start <= now else { return now }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = zone
        let noon = calendar.date(bySettingHour: 12, minute: 0, second: 0, of: days.start)
        return min(now, noon ?? days.start)
    }

    func canRecordAttendance(at time: Date) -> Bool {
        guard !isSample else { return false }
        if lifecycle == .completed { return true }
        guard lifecycle == .scheduled else { return false }
        if let startsAt { return startsAt <= time }
        // Even without a venue zone, a civil date which has not begun anywhere is in the future.
        if let startDate, let zone = TimeZone(identifier: timeZoneID) ?? TimeZone(secondsFromGMT: 14 * 3600),
           let days = Self.localDays(first: startDate, last: nil, zone: zone) {
            return days.start <= time
        }
        return true
    }

    func progress(at now: Date) -> Double? {
        guard lifecycle == .scheduled, let announcedAt, let start = bookingStartTime, start > announcedAt else { return nil }
        return min(1, max(0, now.timeIntervalSince(announcedAt) / start.timeIntervalSince(announcedAt)))
    }

    func isDemotedInDiscover(at now: Date) -> Bool {
        !isSample && (lifecycle == .cancelled || hasFinished(at: now))
    }

    func discoverSortDate() -> Date? {
        if let startsAt { return startsAt }
        if let startDate {
            let zone = knownTimeZone ?? .gmt
            return Self.localDays(first: startDate, last: nil, zone: zone)?.start
        }
        return nil
    }

    func discoverRank(at now: Date) -> Int {
        if lifecycle == .cancelled { return 4 }
        if hasFinished(at: now) { return 3 }
        if lifecycle == .postponed { return 2 }
        if discoverSortDate() == nil { return 1 }
        return 0
    }

    static func discoverOrdered(_ events: [Self], at now: Date = .now) -> [Self] {
        guard !events.allSatisfy(\.isSample) else { return events }
        return events.sorted { lhs, rhs in
            let leftRank = lhs.discoverRank(at: now)
            let rightRank = rhs.discoverRank(at: now)
            if leftRank != rightRank { return leftRank < rightRank }
            let leftDate = lhs.discoverSortDate()
            let rightDate = rhs.discoverSortDate()
            switch (leftDate, rightDate) {
            case let (l?, r?) where l != r:
                return leftRank == 3 ? l > r : l < r
            case (.some, .none):
                return true
            case (.none, .some):
                return false
            default:
                return lhs.id.uuidString < rhs.id.uuidString
            }
        }
    }

    static func discoverFeatured(from ordered: [Self], at now: Date = .now, limit: Int = 2) -> [Self] {
        let active = ordered.filter { !$0.isDemotedInDiscover(at: now) }
        return Array((active.isEmpty ? ordered : active).prefix(limit))
    }

    static func next(in events: [Self], after now: Date) -> Self? {
        events.lazy.compactMap { event -> (Date, Self)? in
            guard !event.isUnpublished, event.lifecycle == .scheduled, let start = event.upcomingBookingTime, start > now else { return nil }
            return (start, event)
        }.min { $0.0 < $1.0 }?.1
    }
}

struct DropClock {
    let seconds: Int

    init(until start: Date, from now: Date) {
        seconds = max(0, Int(ceil(start.timeIntervalSince(now))))
    }

    var digits: String {
        let days = seconds / 86_400
        let hours = (seconds / 3_600) % 24
        let minutes = (seconds / 60) % 60
        let time = String(format: "%02d:%02d:%02d", hours, minutes, seconds % 60)
        return days == 0 ? time : "\(days)天 \(time)"
    }
}

protocol FlowTracerClient {
    func events() async throws -> [DropEvent]
}
