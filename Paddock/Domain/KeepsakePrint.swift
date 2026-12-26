import Foundation

/// Rotation around x is pitch, around y is roll. Transform the physical
/// vector before extracting the two axes used by PosterLight.
enum SlabAxes: CaseIterable {
    case upright, homeLeft, homeRight, inverted

    func screen(_ vector: SIMD3<Double>) -> SIMD3<Double> {
        switch self {
        case .upright: vector
        case .homeLeft: SIMD3(vector.y, -vector.x, vector.z)
        case .homeRight: SIMD3(-vector.y, vector.x, vector.z)
        case .inverted: SIMD3(-vector.x, -vector.y, vector.z)
        }
    }
}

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
        variation = Self.variation(for: event.id)
    }

    // The delivery path doesn't have to search the announcement text for a seed.
    static func variation(for id: UUID) -> SIMD3<Float> {
        var hash: UInt64 = 14695981039346656037
        for byte in id.uuidString.utf8 { hash = (hash ^ UInt64(byte)) &* 1099511628211 }
        hash ^= hash >> 33
        hash = hash &* 0xff51afd7ed558ccd
        hash ^= hash >> 33
        func part(_ shift: Int) -> Float { Float((hash >> shift) & 0xffff) / 65535 }
        return SIMD3(part(0), part(16), part(32))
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
    case munich = "slab-munich-v3"
    case silverstone = "slab-silverstone-v3"

    /// Issued identifiers remain unchanged. Only reviewed local, photographic
    /// plates can be drawn, including when an older master is opened offline.
    static func photograph(for key: String) -> String? {
        switch key {
        case "slab-silver-v2", "slab-silver-v3": "slab-silver-v3"
        case "slab-coffee-v2", "slab-coffee-v3": "slab-coffee-v3"
        case "slab-monza-v2", "slab-monza-v3": "slab-monza-v3"
        case "slab-klcc-v2", "slab-klcc-v3": "slab-klcc-v3"
        case "slab-woking-v2", "slab-woking-v3": "slab-woking-v3"
        case "studio-city", "slab-city-v3": "slab-city-v3"
        case "slab-crown-v4", "slab-shanghai-v4", "slab-start-v4": key
        case "studio-champions", "studio-night", "slab-kit-v2", "slab-munich-v3", "slab-silverstone-v3": key
        default: nil
        }
    }

    static func commissioned(for event: DropEvent) -> Self? {
        if event.isSample {
            let registration = KeepsakePrint(event: event)
            guard registration.registeredCover else { return nil }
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
        if !event.isSample, event.activityCategory == "f1_exhibition", !event.sources.isEmpty {
            if event.title == "The Formula 1 Exhibition - Munich",
               event.organizer == "The Formula 1 Exhibition",
               event.venue == "Pineapple Park (former Paketposthalle)",
               event.startDate == "2026-07-31", event.endDate == "2027-04-04",
               event.announcementURL?.absoluteString == "https://f1exhibition.com/munich/" {
                return .munich
            }
            let winter = "https://www.silverstone.co.uk/news/christmas-silverstone-2026-7-festive-activities-enjoy-circuit"
            if event.title == "Silverstone Museum Pop-Up", event.organizer == "Silverstone",
               event.venue == "Christmas at Silverstone, Silverstone Circuit",
               event.startDate == "2026-12-11", event.endDate == "2026-12-31",
               event.announcementURL?.absoluteString == winter {
                return .silverstone
            }
        }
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
        case .munich: 10
        case .silverstone: 11
        }
    }
}

/// Fixed printing plates shared with printedStock in PosterFoil.metal. An
/// absent value selects the archived renderer, including for the same photo.
enum SlabFinish: Int, Codable, CaseIterable {
    case crown = 1, shanghai = 2, startingGrid = 3, silverstone = 5, apex = 10
    case airflow = 11, twill = 12, espresso = 13, tifosi = 14, woking = 15, klcc = 16

    static func concept(for asset: String?) -> Self? {
        switch asset {
        case "studio-champions": .crown
        case "studio-city": .shanghai
        case "studio-night": .startingGrid
        default: nil
        }
    }

    var conceptPhoto: String? {
        switch self {
        case .crown: "slab-crown-v4"
        case .shanghai: "slab-shanghai-v4"
        case .startingGrid: "slab-start-v4"
        default: nil
        }
    }

    static func finish(for edition: SlabEdition) -> Self? {
        switch edition {
        case .silver: .airflow
        case .kit: .twill
        case .coffee: .espresso
        case .monza: .tifosi
        case .woking: .woking
        case .klcc: .klcc
        case .munich: nil
        case .silverstone: .silverstone
        }
    }

    static func finish(for mount: SlabCut.Mount) -> Self? {
        mount == .lava ? .apex : nil
    }
}

/// A stored cut is independent of the network, current catalog and attendance ID.
/// The entire UUID is also engraved, so even identical colour/shape choices differ.
struct SlabCut: Codable, Equatable {
    enum Pair: String, Codable, CaseIterable {
        case engineering = "slab-pair0-v3"
        case heritage = "slab-pair1-v3"
        case aerodynamics = "slab-pair2-v3"
    }

    enum Mount: String, Codable {
        case double, gold, graphite, ink, lava
        var vehicle: String? {
            switch self {
            case .ink: "slab-ink-car-v3"
            case .lava: "slab-lava-car-v3"
            case .double, .gold, .graphite: nil
            }
        }
    }
    let mount: Mount
    let key: String
    let tilt, pitch, register: Double
    let foil, enamel: String
    let mirrored: Bool
    // Archive the colour decision so future palette changes cannot repaint
    // a collected car. Pre-colour prints and the two sample photos use nil.
    let paintRotation: Double?
    // Older cuts have neither this photograph key nor a custom grating.
    // Preserve the original pairing by theme for those prints and samples.
    let pair: Pair?

    // This selection is a property of the stored die. Never use the feed
    // position or issue count, which change on pagination and replay.
    enum TrackScreen: Int, CaseIterable {
        case chequered = 0, dots = 1, pinstripe = 2
    }

    var trackScreen: TrackScreen {
        if register < 0.30 { return .chequered }
        if register < 0.70 { return .dots }
        return .pinstripe
    }

    /// Shear, line density and phase of the diffraction grating. These are
    /// fixed to the cut. Motion changes only its illumination.
    var grating: SIMD3<Float> {
        guard pair != nil else { return SIMD3(0, 1, 0) }
        return SIMD3(Float((tilt - 0.5) * 0.6), Float(0.78 + 0.44 * pitch), Float(register))
    }

    init(event: DropEvent) {
        key = event.id.uuidString.replacingOccurrences(of: "-", with: "")
        let v = KeepsakePrint.variation(for: event.id)
        switch event.activityCategory {
        case "f1_exhibition", "popup_store": mount = .gold
        case "themed_exhibition_collab": mount = .ink
        case "driver_appearance": mount = event.team == .mclaren || v.y > 0.68 ? .lava : .ink
        case "team_fan_event": mount = .double
        case "f1_arcade_event": mount = .lava
        case "sponsor_activation": mount = .graphite
        default:
            switch event.category {
            case .watchParty, .raceWeekend: mount = v.z > 0.5 ? .graphite : .lava
            case .popup, .merchDrop: mount = .gold
            case .other: mount = .double
            }
        }
        tilt = Double(v.x)
        pitch = Double(v.y)
        register = Double(v.z)
        mirrored = v.y > 0.5
        // Select from three still-life plates, with an extra impression of
        // the category's signature subject. Low bits decouple the choice from
        // the continuous slant and the handedness of the image.
        if event.isSample || mount.vehicle != nil {
            pair = nil
        } else {
            switch Int((v.x * 65535).rounded()) % 4 {
            case 0: pair = .engineering
            case 1: pair = .heritage
            case 2: pair = .aerodynamics
            default: pair = mount == .gold ? .heritage : (mount == .graphite ? .aerodynamics : .engineering)
            }
        }
        let finishes = [
            ("CAF2E6", "096B61"), ("B6CEF3", "234AA3"), ("F5D8A2", "AD511C"),
            ("FFD0BC", "A81E30"), ("DBCDF8", "624886"), ("DCF1B9", "3E7049"),
            ("E2DFD9", "394054"), ("ABDEFB", "105A7D")
        ]
        let pair = finishes[min(finishes.count - 1, Int(Double(v.z) * Double(finishes.count)))]
        foil = pair.0
        let accent = event.accentHex.trimmingCharacters(in: CharacterSet(charactersIn: "#")).uppercased()
        let usable = accent.utf8.count == 6 && accent.allSatisfy(\.isHexDigit) &&
            !["000000", "FFFFFF", "77777D"].contains(accent)
        enamel = event.team.flatMap { $0.hex == "77777D" ? nil : $0.hex } ?? (usable ? accent : pair.1)
        if !event.isSample, mount.vehicle != nil, let target = Self.hue(enamel) {
            // Only the orange body or the silver car's teal pinstripe holds
            // appreciable chroma. Neutral rubber and carbon stay neutral.
            paintRotation = target - (mount == .ink ? 174 : 28)
        } else {
            paintRotation = nil
        }
    }

    private static func hue(_ enamel: String) -> Double? {
        guard let rgb = UInt32(enamel, radix: 16) else { return nil }
        let r = Double((rgb >> 16) & 255)
        let g = Double((rgb >> 8) & 255)
        let b = Double(rgb & 255)
        guard max(r, g, b) - min(r, g, b) > 18 else { return nil }
        return atan2(sqrt(3) * (g - b), 2 * r - g - b) * 180 / .pi
    }
}

/// A notification is an invalidation hint, never a source of art, venue or title.
/// Plan only from the reader's reconciled index. Issuance uses this same resolver.
enum SlabPlan: Equatable {
    case commissioned(SlabEdition)
    case generated(SlabCut)

    init(event: DropEvent) {
        if let edition = SlabEdition.commissioned(for: event) { self = .commissioned(edition) }
        else { self = .generated(SlabCut(event: event)) }
    }
}

struct PublishedSlab: Identifiable, Equatable {
    struct ID: Hashable, Identifiable {
        let source: String
        let eventID: UUID
        var id: Self { self }
    }

    let id: ID
    let event: DropEvent
    let plan: SlabPlan

    /// Do not resurrect a delisted event just because it survives in saved
    /// plans or attendance. RadarSnapshot.events resolves the highest revision
    /// for each indexed UUID, preserving membership and order across pages.
    static func read(editionData: Data, source: String) throws -> [Self] {
        guard source.hasPrefix("radar|"), source.count > 6 else { return [] }
        let snapshot = try JSONDecoder().decode(RadarSnapshot.self, from: editionData)
        return snapshot.events.compactMap { item in
            guard item.canPreviewSlab else { return nil }
            return Self(id: ID(source: source, eventID: item.id), event: item, plan: SlabPlan(event: item))
        }
    }
}
