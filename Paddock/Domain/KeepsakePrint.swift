import Foundation

/// The four bundled prints are registered to the photographed subjects in their square covers.
/// Online posters use their own image contours and pigments, in their native card crop.
struct KeepsakePrint: Equatable {
    enum Subject: Int {
        case airflow, textile, espresso, tifosi, track, letterpress
    }

    let subject: Subject
    let registeredCover: Bool
    let variation: SIMD3<Float>

    init(event: DropEvent) {
        let plates: [String: Subject] = ["silver-arrows": .airflow, "team-kit": .textile,
                                          "pit-coffee": .espresso, "monza": .tifosi]
        if event.isSample, let plate = plates[event.posterName] {
            subject = plate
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
        let title = [event.title, event.coverTitle, event.edition].joined(separator: " ")
            .folding(options: [.caseInsensitive, .diacriticInsensitive], locale: Locale(identifier: "en_US_POSIX"))
        if ["咖啡", "coffee", "cafe", "espresso"].contains(where: title.contains) { return .espresso }
        if ["服饰", "夹克", "队服", "teamwear", "jersey", "apparel", "jacket"].contains(where: title.contains) {
            return .textile
        }
        if ["展车", "赛车展", "show car", "showcar", "car exhibition"].contains(where: title.contains) {
            return .airflow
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
