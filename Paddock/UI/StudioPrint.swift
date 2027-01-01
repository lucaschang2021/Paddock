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
    var id: String { previewID?.uuidString ?? serial }
    private var previewID: UUID?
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
    var plate: SlabEdition?
    // Archive the treatment with the issued face. A missing field in older
    // printData must never opt it into current lighting or typography.
    var finish: SlabFinish?
    var printedDay: String?
    var fingerprint: String?
    // A missing cut on an archived print must continue to select the original renderer.
    var cut: SlabCut?
    var foilPlate: Float {
        if let plate { return plate.varnish }
        if let cut {
            switch cut.mount {
            case .double: return 12
            case .gold: return 13
            case .graphite: return 14
            case .ink: return 15
            case .lava: return 16
            }
        }
        // Register the trophy's curved contours independently of the
        // localized category printed below the sample.
        if direction.asset == "studio-champions" { return 0 }
        return switch direction.layout {
        case .appearance: 0
        case .popup: 1
        case .watch: 2
        default: 3
        }
    }
    var customDirection: ArtDirection?

    // Legacy issuance keeps its original photography even as proofs evolve.
    static let masters: [UUID: StudioPrint] = Dictionary(uniqueKeysWithValues: concepts.map { print in
        (UUID(uuidString: "00000000-00CA-4000-8000-000000000" + print.serial)!, print)
    })

    static let concepts = [
        Self(theme: .exhibition, title: "Champions\nEdition", subject: "PETRONAS", caption: "时间待公布", serial: "001", image: "studio-champions", ink: "062C29", foil: "D9C496", phase: 0.25, proof: true),
        Self(theme: .popup, title: "City\nPop-up", subject: "SHANGHAI", caption: "上海 · 概念场地：街角展亭\n活动时间待公布", serial: "002", image: "studio-city", ink: "F0E3C9", foil: "C5522D", phase: 0.58, proof: true),
        Self(theme: .watch, title: "Night Watch", subject: "WATCH PARTY", caption: "露天放映 · 共同观赛\n地点与日期待公布", serial: "003", image: "studio-night", ink: "111C34", foil: "8FB9F0", phase: 0.76, proof: true)
    ]

    // Proofs are local and are deliberately excluded from the legacy UUID masters.
    static let gallery: [StudioPrint] = {
        func proof(_ serial: String, _ title: String, _ theme: StudioTheme, _ category: String,
                   plate: SlabEdition? = nil, day: String? = nil) -> StudioPrint {
            var sample = StudioPrint(theme: theme, title: title, subject: "SAMPLE",
                caption: "设计样张", serial: serial, image: nil, ink: "121318", foil: "C3C5CF",
                phase: 0.5, proof: true)
            if let plate {
                sample.plate = plate
                sample.finish = SlabFinish.finish(for: plate)
                sample.printedDay = day
                sample.customDirection = plate.direction(for: theme)
            } else {
                let id = UUID(uuidString: "00000000-00CA-4000-8000-000000000" + serial)!
                let event = DropEvent(id: id, title: title, team: nil, category: .other, location: "",
                    bookingStartTime: nil, bookingChannel: "", posterURL: "", accentHex: "77777D",
                    summary: "", coverTitle: "", edition: "", timeZoneID: "", announcedAt: nil,
                    activityCategory: category)
                sample.applyCut(SlabCut(event: event))
            }
            return sample
        }
        let studies = concepts.map { original in
            var study = original
            if let finish = SlabFinish.concept(for: original.image) {
                var direction = original.direction
                direction.asset = finish.conceptPhoto
                direction.parallax = 0
                study.finish = finish
                study.customDirection = direction
            }
            return study
        }
        return studies + [
            proof("004", "The Formula 1 Exhibition - Munich", .exhibition, "f1_exhibition",
                  plate: .munich, day: "2026-07-31"),
            proof("005", "Silverstone Museum Pop-Up", .exhibition, "f1_exhibition",
                  plate: .silverstone, day: "2026-12-11"),
            proof("006", "Race Engineering", .fan, "team_fan_event"),
            proof("007", "Heritage Collection", .exhibition, "f1_exhibition"),
            proof("008", "Grid After Dark", .sponsor, "sponsor_activation"),
            proof("009", "Silver Current", .collaboration, "themed_exhibition_collab"),
            proof("010", "Apex Circuit", .fan, "f1_arcade_event")
        ]
    }()

    private mutating func applyCut(_ stamp: SlabCut) {
        cut = stamp
        finish = SlabFinish.finish(for: stamp.mount)
        fingerprint = stamp.key
        let font = stamp.mount.vehicle != nil ? "BarlowCondensed-BoldItalic" : Self.fonts[theme] ?? "SpaceMono-Bold"
        customDirection = ArtDirection(layout: theme, asset: nil,
            font: font, ink: "101216",
            foil: stamp.foil, parallax: 0, reflection: 0.2)
    }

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

    /// Use the same reviewed photograph for a new event in the directory
    /// and behind the foil, including after a subsequent offline launch.
    var thumbnailPlate: String {
        if let photo = cut?.pair { return photo.rawValue }
        switch theme {
        case .appearance, .fan: return SlabCut.Pair.engineering.rawValue
        case .exhibition, .collaboration: return SlabCut.Pair.heritage.rawValue
        case .popup, .watch, .sponsor: return SlabCut.Pair.aerodynamics.rawValue
        }
    }

    init(preview: PublishedSlab) {
        self.init(event: preview.event, record: nil, plan: preview.plan)
    }

    init(event: DropEvent, record: AttendanceRecord?) {
        self.init(event: event, record: record, plan: nil)
    }

    private init(event: DropEvent, record: AttendanceRecord?, plan: SlabPlan?) {
        if let data = record?.printData, let frozen = try? JSONDecoder().decode(Self.self, from: data) {
            self = frozen
            return
        }
        let event = record?.cardEvent ?? event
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
        let preview = record == nil && !event.isSample
        let subject = event.organizer?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        let issuedSerial = String(code.prefix(6)) + " / " + String((record?.issueID ?? event.id).uuidString.suffix(6))
        self.init(theme: theme, title: event.title,
                  subject: (event.isSample ? "SAMPLE · " : "") + (subject.isEmpty ? AppLanguage.text(theme.rawValue) : subject),
                  caption: [event.location, event.keepsakeDate(record: record)].filter { !$0.isEmpty }.joined(separator: "\n"),
                  serial: preview ? "PREVIEW" : issuedSerial,
                  image: image, ink: event.accentHex, foil: theme == .appearance ? "CDB585" : event.accentHex,
                  phase: Double(seed % 997) / 997, proof: preview)
        previewID = preview ? event.id : nil
        // Already-issued v1 prints and reconstructed legacy records keep the old composition.
        guard (record?.renderVersion ?? (record == nil ? 2 : 1)) >= 2 else {
            customDirection = Self.masters[event.id]?.direction ?? direction
            return
        }
        printedDay = record?.personalPrintDay ?? event.startDate ?? record?.localDate
        switch plan ?? SlabPlan(event: event) {
        case .commissioned(let edition):
            plate = edition
            finish = SlabFinish.finish(for: edition)
            // The same event mark appears before and after attendance. A
            // generic PREVIEW label otherwise stamps just two identical Es.
            fingerprint = code
            customDirection = edition.direction(for: theme)
        case .generated(let stamp):
            applyCut(stamp)
        }
    }
}


private extension SlabEdition {
    func direction(for theme: StudioTheme) -> StudioPrint.ArtDirection {
        let palette: (String, String, String, Double)
        switch self {
        case .silver: palette = ("BarlowCondensed-BoldItalic", "03201C", "89FFE4", 0.010)
        case .kit: palette = ("ArchivoBlack-Regular", "B1C7BE", "3E6A5A", 0.007)
        case .coffee: palette = ("InstrumentSerif-Italic", "FFE0A7", "CD500F", 0.004)
        case .monza: palette = ("BarlowCondensed-BoldItalic", "65030D", "FFCA81", 0.009)
        case .woking: palette = ("InstrumentSerif-Italic", "231F1E", "FF8726", 0.005)
        case .klcc: palette = ("BarlowCondensed-BoldItalic", "003C3A", "FFCA49", 0.006)
        case .munich: palette = ("BarlowCondensed-BoldItalic", "0E0B0B", "FFA780", 0.007)
        case .silverstone: palette = ("InstrumentSerif-Italic", "040912", "E7C992", 0.006)
        }
        return .init(layout: theme, asset: rawValue, font: palette.0, ink: palette.1,
                     foil: palette.2, parallax: palette.3, reflection: 0.28)
    }
}
