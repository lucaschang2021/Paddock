import Foundation

enum TeamLivery: String, CaseIterable, Codable, Identifiable {
    case mercedes, ferrari, mclaren, redbull

    var id: Self { self }

    var title: String {
        switch self {
        case .mercedes: "梅赛德斯-AMG"
        case .ferrari: "法拉利"
        case .mclaren: "迈凯伦"
        case .redbull: "红牛"
        }
    }

    var hex: String {
        switch self {
        case .mercedes: "00D2BE"
        case .ferrari: "DC0000"
        case .mclaren: "FF8000"
        case .redbull: "3671C6"
        }
    }
}

enum EventCategory: String, Codable {
    case popup, merchDrop, watchParty

    var title: String {
        switch self {
        case .popup: "线下快闪"
        case .merchDrop: "限定发售"
        case .watchParty: "观赛派对"
        }
    }
}

struct DropEvent: Identifiable, Codable, Hashable {
    let id: UUID
    let title: String
    let team: TeamLivery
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
    let announcedAt: Date

    var posterName: String { URL(string: posterURL)?.host ?? "" }

    var timeZone: TimeZone { TimeZone(identifier: timeZoneID) ?? .gmt }

    func progress(at now: Date) -> Double? {
        guard let start = bookingStartTime, start > announcedAt else { return nil }
        return min(1, max(0, now.timeIntervalSince(announcedAt) / start.timeIntervalSince(announcedAt)))
    }

    static func next(in events: [Self], after now: Date) -> Self? {
        events.compactMap { event -> (Date, Self)? in
            guard let start = event.bookingStartTime, start > now else { return nil }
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
