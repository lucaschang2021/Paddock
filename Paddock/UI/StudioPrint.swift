import Foundation

enum StudioTheme: String, CaseIterable, Identifiable {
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

struct StudioPrint: Identifiable {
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
                  subject: event.organizer ?? theme.rawValue,
                  caption: [event.location, event.keepsakeDate(record: record)].filter { !$0.isEmpty }.joined(separator: "\n"),
                  serial: String(code.prefix(6)) + " / " + String((record?.issueID ?? event.id).uuidString.suffix(6)),
                  image: image, ink: event.accentHex, foil: theme == .appearance ? "CDB585" : event.accentHex,
                  phase: Double(seed % 997) / 997, proof: false)
    }
}

