import Foundation

/// A hand-aligned print belongs to both an event and a specific photograph.
/// Other editions derive their ink from their own artwork in the native card crop.
struct KeepsakePrint: Equatable {
    enum Subject: Int {
        case airflow, textile, espresso, tifosi, track, letterpress
    }

    let subject: Subject
    let registeredCover: Bool
    let variation: SIMD3<Float>

    private struct Registration {
        let artwork: String
        let subject: Subject
    }

    private static let registrations: [String: Registration] = [
        "764E2901-D46A-4B48-95D2-7E8B2DB10001": Registration(artwork: "asset://silver-arrows", subject: .airflow),
        "764E2901-D46A-4B48-95D2-7E8B2DB10002": Registration(artwork: "asset://team-kit", subject: .textile),
        "764E2901-D46A-4B48-95D2-7E8B2DB10003": Registration(artwork: "asset://pit-coffee", subject: .espresso),
        "764E2901-D46A-4B48-95D2-7E8B2DB10004": Registration(artwork: "asset://monza", subject: .tifosi)
    ]

    init(event: DropEvent) {
        if let plate = Self.registrations[event.id.uuidString], plate.artwork == event.posterURL,
           event.isSample || event.remotePosterURL != nil {
            subject = plate.subject
            registeredCover = true
        } else {
            subject = Self.subject(for: event)
            registeredCover = false
        }
        // Stable across launches, API revisions and offline reads. Each edition gets its own cut.
        var hash: UInt64 = 14695981039346656037
        for byte in event.id.uuidString.utf8 { hash = (hash ^ UInt64(byte)) &* 1099511628211 }
        hash ^= hash >> 33
        hash = hash &* 0xff51afd7ed558ccd
        hash ^= hash >> 33
        func part(_ shift: Int) -> Float { Float((hash >> shift) & 0xffff) / 65535 }
        variation = SIMD3(part(0), part(16), part(32))
    }

    private static func subject(for event: DropEvent) -> Subject {
        let headline = [event.title, event.coverTitle, event.edition].joined(separator: " ")
        let subjects: [(Subject, [String])] = [
            (.espresso, ["咖啡", "coffee", "cafe", "espresso"]),
            (.textile, ["服饰", "夹克", "队服", "teamwear", "jersey", "apparel", "jacket"]),
            (.airflow, ["展车", "赛车展", "show car", "showcar", "car exhibition"])
        ]
        for text in [headline, event.summary] where !text.isEmpty {
            let folded = text.folding(options: [.caseInsensitive, .diacriticInsensitive], locale: Locale(identifier: "en_US_POSIX"))
            if let match = subjects.first(where: { $0.1.contains(where: folded.contains) }) { return match.0 }
        }
        switch event.category {
        case .raceWeekend: return .track
        case .watchParty: return .tifosi
        case .popup, .merchDrop, .other: return .letterpress
        }
    }

    /// Large relief type for editions that arrive without a photograph.
    static func imprint(for event: DropEvent) -> String {
        let text = event.edition.isEmpty ? event.title : event.edition
        let words = text.split(whereSeparator: \.isWhitespace)
        if words.count >= 2, words.allSatisfy({ $0.first?.isASCII == true }) {
            return words.prefix(3).compactMap(\.first).map(String.init).joined().uppercased()
        }
        return String(text.filter { $0.isLetter || $0.isNumber }.prefix(3)).uppercased()
    }
}


/// New names are immutable print masters. An issued face stores this key and its
/// art direction together. Keep existing cases and asset names across releases.
enum SlabEdition: String, Codable, CaseIterable {
    case silver = "slab-silver-v2"
    case kit = "slab-kit-v2"
    case coffee = "slab-coffee-v2"
    case monza = "slab-monza-v2"
    case woking = "slab-woking-v2"
    case klcc = "slab-klcc-v2"

    static func commissioned(for event: DropEvent) -> Self? {
        let registration = KeepsakePrint(event: event)
        if event.isSample && registration.registeredCover {
            switch registration.subject {
            case .airflow: return .silver
            case .textile: return .kit
            case .espresso: return .coffee
            case .tifosi: return .monza
            default: return nil
            }
        }
        // A restored database can assign a different UUID. This particular print
        // is bound to the exact first-party announcement, edition, and civil day.
        let plaza = "https://www.mymesra.com.my/promotions/fromtracktoyou/"
        if !event.isSample, event.organizer == "PETRONAS",
           event.activityCategory == "team_fan_event",
           event.title == "From Track To You: The Champions Edition",
           event.startDate == "2026-12-11", event.endDate == "2026-12-13",
           event.venue == "Plaza PETRONAS, KLCC",
           event.announcementURL?.absoluteString == plaza, !event.sources.isEmpty {
            return .klcc
        }
        let hq = "https://www.mclaren.com/racing/mclaren-racing-club/2026/mclaren-hq-events/"
        if !event.isSample, event.team == .mclaren,
           event.title == "McLaren Racing Club Member Day",
           event.startDate == "2026-11-15", event.activityCategory == "driver_appearance",
           event.sources.contains(where: { $0.sourceURL.absoluteString == hq }) {
            return .woking
        }
        return nil
    }

    var varnish: Float {
        switch self {
        case .silver: 4
        case .kit: 5
        case .coffee: 6
        case .monza: 7
        case .woking: 8
        case .klcc: 9
        }
    }
}
