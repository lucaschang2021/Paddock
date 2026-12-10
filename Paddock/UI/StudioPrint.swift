import Foundation

enum StudioTheme: String, CaseIterable, Identifiable, Codable {
    case appearance = "车手见面会", popup = "城市快闪", sponsor = "赞助商活动", fan = "粉丝活动"
    case exhibition = "主题展览", watch = "观赛派对", collaboration = "主题联名"
    var id: Self { self }

    init(event: DropEvent) {
        switch event.activityCategory {
        case "driver_appearance": self = .appearance
        case "sponsor_activation": self = .sponsor
        case "team_fan_event": self = .fan
        case "f1_exhibition": self = .exhibition
        case "themed_exhibition_collab": self = .collaboration
        case "popup_store": self = .popup
        default:
            switch event.category {
            case .watchParty, .raceWeekend: self = .watch
            case .merchDrop: self = .collaboration
            case .popup: self = .popup
            case .other: self = .fan
            }
        }
    }
}

struct StudioPrint: Identifiable, Codable {
    var id: String { serial }
    let theme: StudioTheme
    let title: String
    let subject: String
    let caption: String
    let serial: String
    let image: String?
    let ink: String
    let foil: String
    let phase: Double
    let proof: Bool

    // Commissioned editions can supply an event-specific image, layout, lettering
    // and foil treatment together. Concept identifiers occupy a local namespace.
    struct ArtDirection: Codable {
        var layout: StudioTheme
        var asset: String?
        var font: String
        var ink: String
        var foil: String
        var parallax: Double
        var reflection: Double
    }

    private static let fonts: [StudioTheme: String] = [.appearance: "InstrumentSerif-Italic", .watch: "BarlowCondensed-BoldItalic",
            .popup: "ArchivoBlack-Regular", .sponsor: "SpaceMono-Bold", .fan: "ArchivoBlack-Regular",
            .exhibition: "InstrumentSerif-Italic", .collaboration: "SpaceMono-Bold"]
    var direction: ArtDirection {
        customDirection ?? ArtDirection(layout: theme, asset: image, font: Self.fonts[theme] ?? "SpaceMono-Bold",
            ink: ink, foil: foil, parallax: theme == .watch ? 0.004 : 0.006, reflection: theme == .popup ? 0.21 : 0.38)
    }
    var foilPlate: Float {
        switch direction.layout {
        case .appearance: 0
        case .popup: 1
        case .watch: 2
        default: 3
        }
    }
    var customDirection: ArtDirection?

    // These masters are used by both the proof gallery and UUID-based issuance.
    static let masters: [UUID: StudioPrint] = Dictionary(uniqueKeysWithValues: concepts.map { print in
        (UUID(uuidString: "00000000-00CA-4000-8000-000000000" + print.serial)!, print)
    })

    static let concepts = [
        Self(theme: .appearance, title: "Champions\nEdition", subject: "PETRONAS", caption: "George Russell\nKimi Antonelli\n时间待公布", serial: "001", image: "studio-champions", ink: "062C29", foil: "D9C496", phase: 0.25, proof: true),
        Self(theme: .popup, title: "City\nPop-up", subject: "SHANGHAI", caption: "上海 · 概念场地：街角展亭\n活动时间待公布", serial: "002", image: "studio-city", ink: "F0E3C9", foil: "C5522D", phase: 0.58, proof: true),
        Self(theme: .watch, title: "Night Watch", subject: "WATCH PARTY", caption: "露天放映 · 共同观赛\n地点与日期待公布", serial: "003", image: "studio-night", ink: "111C34", foil: "8FB9F0", phase: 0.76, proof: true)
    ]

    init(theme: StudioTheme, title: String, subject: String, caption: String, serial: String, image: String?,
         ink: String, foil: String, phase: Double, proof: Bool) {
        self.theme = theme
        self.title = title
        self.subject = subject
        self.caption = caption
        self.serial = serial
        self.image = image
        self.ink = ink
        self.foil = foil
        self.phase = phase
        self.proof = proof
    }

    init(event: DropEvent, record: AttendanceRecord?) {
        if let data = record?.printData, let frozen = try? JSONDecoder().decode(Self.self, from: data) {
            self = frozen
            return
        }
        let theme = StudioTheme(event: event)
        let code = event.id.uuidString.replacingOccurrences(of: "-", with: "")
        let seed = UInt32(code.prefix(8), radix: 16) ?? 0
        let image: String?
        switch theme {
        case .popup: image = "studio-city"
        case .watch: image = "studio-night"
        case .appearance: image = "studio-champions"
        default: image = nil
        }
        self.init(theme: theme, title: event.title,
                  subject: (event.isSample ? "SAMPLE · " : "") + (event.organizer ?? theme.rawValue),
                  caption: [event.location, event.keepsakeDate(record: record)].filter { !$0.isEmpty }.joined(separator: "\n"),
                  serial: String(code.prefix(6)) + " / " + String((record?.issueID ?? event.id).uuidString.suffix(6)),
                  image: image, ink: event.accentHex, foil: theme == .appearance ? "CDB585" : event.accentHex,
                  phase: Double(seed % 997) / 997, proof: false)
        customDirection = Self.masters[event.id]?.direction
        customDirection = direction
    }
}

