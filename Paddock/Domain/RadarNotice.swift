import Foundation
import CoreFoundation

/// Only an explicit rejection of a POST proves the enrollment is no longer usable.
/// A timeout, server error or failed DELETE cannot establish that.
enum RadarEnrollmentResponse: Equatable {
    case confirmed, pairingRequired, unconfirmed

    init(status: Int, registering: Bool) {
        if status == 204 { self = .confirmed }
        else if registering && (status == 403 || status == 410) { self = .pairingRequired }
        else { self = .unconfirmed }
    }
}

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

/// Keep a user's tap ahead of foreground changes. A new delivery gets a new
/// request ID only when it actually needs work, even if its fields are identical.
struct RadarNoticeInbox {
    struct Request: Equatable, Sendable {
        let id = UUID()
        let notice: RadarNotice
    }

    private var reader: String?
    private var requests: [Request] = []
    private var presented: [UUID: Int] = [:]
    private var unverifiedTap: RadarNotice?
    private(set) var pendingOpen: RadarNotice?
    var next: Request? { requests.first }

    init() {}

    mutating func bind(_ key: String?) {
        // A cold-start delegate callback may precede the first scene activation.
        // Preserve that callback only when the configured reader matches.
        if reader != key {
            self = Self()
            reader = key
        }
        if let tap = unverifiedTap {
            unverifiedTap = nil
            enqueueTap(tap)
        }
    }

    /// The return value controls foreground presentation, independently of whether
    /// a previously failed read should be retried.
    @discardableResult
    mutating func receive(_ notice: RadarNotice) -> Bool {
        if reader == nil { reader = notice.readerKey }
        guard reader == notice.readerKey else { return false }
        if notice.opened {
            guard pendingOpen != notice, next?.notice != notice else { return false }
            presented[notice.eventID] = max(presented[notice.eventID] ?? 0, notice.revision)
            pendingOpen = nil
            unverifiedTap = nil
            enqueueTap(notice)
            return true
        }

        let previous = presented[notice.eventID] ?? 0
        guard notice.revision >= previous,
              !requests.contains(where: { $0.notice.eventID == notice.eventID &&
                  $0.notice.revision >= notice.revision }) else { return false }
        requests.removeAll { !$0.notice.opened && $0.notice.eventID == notice.eventID }
        requests.append(Request(notice: notice))
        presented[notice.eventID] = notice.revision
        return notice.revision > previous
    }

    private mutating func enqueueTap(_ tap: RadarNotice) {
        requests.removeAll { $0.notice.opened ||
            ($0.notice.eventID == tap.eventID && $0.notice.revision <= tap.revision) }
        requests.insert(Request(notice: tap), at: 0)
    }

    mutating func finish(_ request: Request, confirmedEvents: [DropEvent]?) {
        guard request == next else { return }
        requests.removeFirst()
        if request.notice.opened { unverifiedTap = request.notice }
        if let confirmedEvents, let reader {
            confirm(confirmedEvents, readerKey: reader)
        }
    }

    /// Called after a successful service read, never just because a cached
    /// edition was decoded. A late result cannot redirect a different reader.
    mutating func confirm(_ events: [DropEvent], readerKey: String) {
        guard readerKey == reader, let tap = unverifiedTap,
              tap.visibleEvent(in: events, currentReader: readerKey) != nil else { return }
        unverifiedTap = nil
        pendingOpen = tap
    }

    mutating func consumed(_ notice: RadarNotice) {
        if pendingOpen == notice { pendingOpen = nil }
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
