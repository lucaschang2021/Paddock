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

struct EventSource: Codable, Hashable {
    let sourceID: String
    let sourceURL: URL
    let observedAt: Date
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
    var posterURL: String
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
    // An independently reported last day does not establish a calendar interval.
    var knownUntilDate: String?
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
    // Optional in older snapshots. The organizer's offer or its verification
    // can expire before the activity itself.
    var bookingValidUntil: Date?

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

    var bookingText: String {
        // A stale sale or presale cannot outlive its occurrence.
        let actionable = Self.entryStatuses.contains(bookingStatus ?? "")
        if (actionable || (!isSample && bookingStatus == "announced")) && !acceptsEntry {
            return lifecycle == .postponed ? "预约状态待公布" : "预约已关闭"
        }
        if actionable && !isSample && bookingURL == nil { return "预约入口待确认" }
        return Self.bookingText(for: bookingStatus)
    }

    static func bookingText(for status: String?) -> String {
        switch status {
        case "announced": "预约尚未开放"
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

    /// A saved plan may outlive its listing. Never turn its archived metadata
    /// into a current booking, reminder or proof, even on the detail route.
    func isCurrent(in listedIDs: Set<UUID>) -> Bool {
        isSample || listedIDs.contains(id)
    }

    var canPreviewSlab: Bool {
        (revision ?? 0) > 0 && !sources.isEmpty && category != .raceWeekend
            && activityCategory != "race_weekend" && (lifecycle == .scheduled || lifecycle == .completed)
    }

    /// Civil-day replay for the isolated simulator only. Receipt and retry
    /// measurements, and all physical-device builds, keep real wall time.
    static var displayDate: Date {
        #if MUSE_INTEGRATION && targetEnvironment(simulator)
        let process = ProcessInfo.processInfo
        if process.arguments.contains("-ephemeral-radar"),
           process.environment["PADDOCK_API_BASE_URL"] == "https://127.0.0.1:19443",
           process.environment["PADDOCK_PUSH_REPLAY_DAY"] == "2026-12-19" {
            return Date(timeIntervalSince1970: 1_797_681_600)
        }
        #endif
        return .now
    }

    private static let entryStatuses: Set<String> = ["open", "reopened", "waitlist"]

    var acceptsEntry: Bool {
        publishedLifecycle == .scheduled && !hasFinished(at: Self.displayDate)
    }

    /// Keep the organizer's short note separate from ticket availability.
    /// It is display-only and cannot authorize a link, reminder or check-in.
    var verifiedParticipationNote: String? {
        guard (revision ?? 0) > 0, acceptsEntry, verifiedAt != nil,
              bookingStatus == nil || bookingStatus == "unknown",
              bookingChannel.isEmpty, officialBooking == nil,
              let announcementURL, sources.contains(where: { $0.sourceURL == announcementURL })
        else { return nil }
        let note = summary.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !note.isEmpty, note.count <= 96, !note.contains(where: \.isNewline),
              !note.contains("://"), !note.localizedCaseInsensitiveContains("www.") else { return nil }
        return note
    }

    var bookingURL: URL? {
        // A source's channel can point to an announcement or a social profile.
        // Only the dedicated booking URL may be used for a ticket action.
        guard (revision ?? 0) > 0, !sources.isEmpty, acceptsEntry,
              Self.entryStatuses.contains(bookingStatus ?? ""),
              let destination = verifiedBookingDestination else { return nil }
        return destination
    }

    // A fragment on the announcement does not establish an independent sale.
    var verifiedBookingDestination: URL? {
        if let bookingValidUntil, Self.displayDate >= bookingValidUntil { return nil }
        guard let officialBooking, let destination = Self.bookingDestination(officialBooking) else { return nil }
        if let announcementURL,
           announcementURL.port == nil || announcementURL.port == 443,
           destination.host(percentEncoded: true)?.lowercased() == announcementURL.host(percentEncoded: true)?.lowercased(),
           destination.query(percentEncoded: true) == announcementURL.query(percentEncoded: true) {
            let ticket = destination.path(percentEncoded: true)
            let source = announcementURL.path(percentEncoded: true)
            if (ticket.isEmpty ? "/" : ticket) == (source.isEmpty ? "/" : source) { return nil }
        }
        return destination
    }

    // Source posts remain readable in provenance. They cannot authorize a
    // ticket action or a booking-open alert, even when a feed labels one open.
    private static let discoveryDomains = [
        "instagram.com", "xiaohongshu.com", "xhslink.com", "douyin.com", "threads.net", "threads.com"
    ]

    /// Only public web destinations belong on the ticket button. Keep local
    /// development API addresses and announcement links on separate paths.
    static func bookingDestination(_ text: String) -> URL? {
        guard let url = webURL(text), let host = url.host(percentEncoded: true)?.lowercased(),
              url.port == nil || url.port == 443,
              host.utf8.count <= 253, !host.contains("%"), !host.hasSuffix(".local"),
              !host.hasSuffix(".localhost"), !host.hasSuffix(".internal"),
              !discoveryDomains.contains(where: { host == $0 || host.hasSuffix("." + $0) })
        else { return nil }
        let labels = host.split(separator: ".", omittingEmptySubsequences: false)
        guard labels.count >= 2, let suffix = labels.last, suffix.count >= 2,
              suffix.allSatisfy({ $0.isLetter }) || suffix.hasPrefix("xn--"),
              labels.allSatisfy({ label in
                  (1...63).contains(label.count) && label.first != "-" && label.last != "-" &&
                  label.allSatisfy { $0.isASCII && ($0.isLetter || $0.isNumber || $0 == "-") }
              }) else { return nil }
        return url
    }
    /// A publisher may refresh the cover and renew the ticket check without
    /// changing the event revision. Never relax equality for dates, venue,
    /// lifecycle, sources, the booking destination or the archived print.
    func hasSameVisitFacts(as displayed: DropEvent) -> Bool {
        var comparable = self
        comparable.posterURL = displayed.posterURL
        comparable.bookingValidUntil = displayed.bookingValidUntil
        return comparable == displayed
    }

    var remotePosterURL: URL? {
        guard !isSample, lifecycle == .scheduled else { return nil }
        return Self.artworkDestination(posterURL, announcement: announcementURL)
    }

    /// A post or ticket URL cannot authorize an image request. Only accept
    /// static assets belonging to the official publisher and its own CDN tenant.
    static func artworkDestination(_ text: String, announcement: URL?) -> URL? {
        guard text.utf8.count <= 420, let url = webURL(text),
              let announcement, announcement.scheme == "https",
              announcement.port == nil, announcement.user == nil, announcement.password == nil,
              let owner = announcement.host, url.port == nil, url.fragment == nil,
              url.absoluteString == text, !text.contains(".."), !text.contains("/./"),
              !text.replacingOccurrences(of: "%20", with: "").contains("%"),
              !text.contains("\\"), !text.contains("@"),
              ["jpg", "jpeg", "png", "webp"].contains(url.pathExtension.lowercased())
        else { return nil }
        let host = url.host ?? ""
        let path = url.path(percentEncoded: true)
        if host == "assets.foleon.com" {
            guard ["www.formula1.com", "corp.formula1.com"].contains(owner),
                  path.hasPrefix("/eu-central-1/de-uploads-7e3kk3/51057/"),
                  url.query == "ext=webp&width=800" else { return nil }
            return url
        }
        if host == "cdn.sanity.io" {
            guard owner == "www.williamsf1.com", path.hasPrefix("/images/fnx611yr/productionv2/"),
                  url.query == nil || url.query?.range(
                    of: #"^(?:rect=[0-9,]+&)?w=[0-9]{3,4}&h=[0-9]{3,4}&auto=format$"#,
                    options: .regularExpression) != nil else { return nil }
            return url
        }
        guard url.query == nil else { return nil }
        if host == "media.formula1.com", owner == "www.formula1.com",
           path.hasPrefix("/image/upload/"), path.contains("/fom-website/") { return url }
        let directories = ["f1exhibition.com": "/app/uploads/", "www.silverstone.co.uk": "/sites/default/files/",
                           "www.difc.com": "/media/", "www.f1lasvegasgp.com": "/wp-content/uploads/",
                           "www.williamsf1.com": "/images/"]
        guard owner == host, let directory = directories[host], path.hasPrefix(directory) else { return nil }
        return url
    }

    // Accept a complete backend-provided link. Descriptive booking channels remain text.
    static func webURL(_ text: String) -> URL? {
        guard !text.isEmpty, text.rangeOfCharacter(from: .whitespacesAndNewlines) == nil,
              let parts = URLComponents(string: text, encodingInvalidCharacters: false), parts.scheme?.lowercased() == "https",
              let host = parts.host, !host.isEmpty, parts.user == nil, parts.password == nil
        else { return nil }
        return parts.url
    }

    var posterName: String { isSample ? URL(string: posterURL)?.host ?? "" : id.uuidString.lowercased() }

    var timeZone: TimeZone { TimeZone(identifier: timeZoneID) ?? .gmt }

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

    var lastCivilDate: String? { endDate ?? knownUntilDate }

    /// One-tap, self-reported attendance needs a known local event window.
    /// A last-day-only announcement is not evidence that it has opened.
    func canCollectNow(at time: Date) -> Bool {
        guard canPreviewSlab, lifecycle == .scheduled, knownUntilDate == nil,
              let zone = TimeZone(identifier: timeZoneID) else { return false }
        let days = startDate.flatMap { Self.localDays(first: $0, last: endDate, zone: zone) }
        guard let first = startsAt ?? days?.start, let end = endsAt ?? days?.end else { return false }
        return first <= time && time < end
    }

    /// Manual journal entries respect the bounds we actually know. A last-day
    /// announcement never supplies a guessed first day for instant issuance.
    func permitsVisit(_ visit: Date, at now: Date, in zone: TimeZone) -> Bool {
        guard visit <= now else { return false }
        if isSample { return true }
        guard canRecordAttendance(at: now) else { return false }
        let days = startDate.flatMap { Self.localDays(first: $0, last: endDate, zone: zone) }
        let last = knownUntilDate.flatMap { Self.localDays(first: $0, last: nil, zone: zone) }
        if startDate != nil && days == nil || knownUntilDate != nil && last == nil { return false }
        if let begin = startsAt ?? days?.start, visit < begin { return false }
        if let end = endsAt ?? days?.end ?? last?.end, visit >= end { return false }
        return true
    }

    var keepsakeUnlockDate: Date? {
        guard !isSample, lifecycle == .scheduled else { return nil }
        if let endsAt { return endsAt }
        guard let lastCivilDate, let zone = TimeZone(identifier: timeZoneID) else { return nil }
        return Self.localDays(first: lastCivilDate, last: nil, zone: zone)?.end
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
        // A retrospective entry can suggest the known final day without
        // inventing an opening time or using it for a published occurrence.
        let suggestion = days ?? knownUntilDate.flatMap { Self.localDays(first: $0, last: nil, zone: zone) }
        guard let suggestion, suggestion.start <= now else { return now }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = zone
        let noon = calendar.date(bySettingHour: 12, minute: 0, second: 0, of: suggestion.start)
        return min(now, noon ?? suggestion.start)
    }

    func canRecordAttendance(at time: Date) -> Bool {
        guard !isSample else { return false }
        if lifecycle == .completed { return true }
        guard lifecycle == .scheduled else { return false }
        if knownUntilDate != nil { return hasFinished(at: time) }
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

    static func next(in events: [Self], after now: Date) -> Self? {
        events.lazy.compactMap { event -> (Date, Self)? in
            guard event.lifecycle == .scheduled, let start = event.upcomingBookingTime, start > now else { return nil }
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

/// A live addition may be on the last page of the index. Keep pagination
/// untouched and use one in-memory ID to put it within reach on this visit.
enum DiscoverHighlights {
    static func added(previous: [DropEvent], visible: [DropEvent], selected: UUID?,
                      current: UUID?, browsing: Bool, at time: Date) -> UUID? {
        guard !previous.isEmpty, !browsing else { return nil }
        if let selected, selected != current, selected != previous.first?.id,
           previous.contains(where: { $0.id == selected && $0.lifecycle == .scheduled }) {
            return nil
        }
        let known = Set(previous.map(\.id))
        return visible.first {
            !known.contains($0.id) && $0.revision == 1 && $0.publishedLifecycle == .scheduled &&
            !$0.sources.isEmpty && $0.category != .raceWeekend && $0.activityCategory != "race_weekend" &&
            !$0.hasFinished(at: time)
        }?.id
    }

    static func picks(_ visible: [DropEvent], first id: UUID?) -> [DropEvent] {
        guard let id, let event = visible.first(where: { $0.id == id && $0.lifecycle == .scheduled }),
              let other = visible.first(where: { $0.id != id }) else { return Array(visible.prefix(2)) }
        return [event, other]
    }
}

protocol FlowTracerClient {
    func events() async throws -> [DropEvent]
}
