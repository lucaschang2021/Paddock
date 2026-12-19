import Foundation
import CoreFoundation

/// Notifications are invalidation hints. Never follow URLs, dates or booking instructions
/// from a notification. An authenticated service read supplies the event and its actions.
struct RadarNotice: Equatable, Sendable {
    let eventID: UUID
    let revision: Int
    let readerKey: String
    let opened: Bool

    init?(_ fields: [AnyHashable: Any], readerKey: String, remote: Bool, opened: Bool) {
        guard readerKey.hasPrefix("radar|https://"),
              let raw = fields["event_id"] as? String, raw.count == 36,
              let id = UUID(uuidString: raw),
              let number = fields["revision"] as? NSNumber,
              CFGetTypeID(number) != CFBooleanGetTypeID(),
              let revision = Int(number.stringValue), (1...Int(Int32.max)).contains(revision),
              let kind = fields["kind"] as? String, IntelligenceAlertKind(rawValue: kind) != nil else { return nil }
        if remote {
            guard let version = fields["paddock"] as? NSNumber,
                  CFGetTypeID(version) != CFBooleanGetTypeID(), version.stringValue == "1",
                  fields["reader_key"] == nil else { return nil }
        } else {
            guard fields["reader_key"] as? String == readerKey else { return nil }
        }
        self.eventID = id
        self.revision = revision
        self.readerKey = readerKey
        self.opened = opened
    }

    func visibleEvent(in events: [DropEvent], currentReader: String) -> DropEvent? {
        guard currentReader == readerKey else { return nil }
        return events.first { $0.id == eventID && !$0.isSample
            && ($0.revision ?? 0) >= revision && $0.category != .raceWeekend
            && $0.activityCategory != "race_weekend" }
    }
}

struct PushTrialOrigin: Equatable {
    let endpoint: RadarEndpoint
    init?(_ configured: String?, reader: RadarEndpoint?) {
        guard let configured, !configured.isEmpty, let reader, let pin = try? RadarEndpoint(configured),
              pin == reader, pin.base.path.isEmpty || pin.base.path == "/",
              let host = pin.base.host, host != "paddock-api.vercel.app",
              host.contains("."), !host.hasSuffix("."), !host.hasSuffix(".localhost"),
              !host.hasSuffix(".local"), !host.contains(":"),
              host.split(separator: ".").last?.first?.isLetter == true,
              pin.base.port == nil else { return nil }
        endpoint = pin
    }
}
