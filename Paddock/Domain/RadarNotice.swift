import Foundation
import CoreFoundation
import CryptoKit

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
    enum Origin: Equatable, Sendable {
        case pilotLink, apns, local
    }

    let origin: Origin
    let eventID: UUID
    private(set) var revision: Int
    let readerKey: String
    let opened: Bool

    /// A public Web Push landing page can request navigation, never change
    /// readers, supply an external URL, set a revision floor or issue a card.
    /// Only this isolated feed participates. Other builds ignore this scheme.
    init?(pilotLink url: URL, reader: RadarEndpoint) {
        guard let host = reader.base.host, reader.base.absoluteString == "https://" + host,
              SHA256.hash(data: Data(host.utf8)).map({ String(format: "%02x", $0) }).joined()
                == "55b5d9a8d45851d555f38f552a8936b93b7d5c43435290f694e63d317570804c",
              let id = UUID(uuidString: url.lastPathComponent),
              url.absoluteString == "paddock-radar-v1://event/" + id.uuidString.lowercased()
        else { return nil }
        origin = .pilotLink
        eventID = id
        revision = 1
        readerKey = reader.cacheKey
        opened = true
    }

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
        origin = remote ? .apns : .local
        self.eventID = id
        self.revision = revision
        self.readerKey = readerKey
        self.opened = opened
    }

    /// An earlier banner can be tapped after a later cancellation. Carry the
    /// highest known revision through both the service read and the UI route.
    fileprivate func requiring(atLeast latest: Int) -> Self {
        var copy = self
        copy.revision = max(revision, latest)
        return copy
    }

    func visibleEvent(in events: [DropEvent], currentReader: String) -> DropEvent? {
        guard currentReader == readerKey,
              let event = RadarSnapshot.latest(events)[eventID], !event.isSample,
              (event.revision ?? 0) >= revision, event.category != .raceWeekend,
              event.activityCategory != "race_weekend" else { return nil }
        return event
    }
}

/// Keep a user's tap ahead of foreground changes. A new delivery gets a new
/// request ID only when it actually needs work, even if its fields are identical.
struct RadarNoticeInbox {
    struct Request: Equatable, Sendable {
        let id = UUID()
        let notice: RadarNotice
    }

    private let defaults: UserDefaults?
    private var reader: String?
    private var requests: [Request] = []
    private var presented: [UUID: Int] = [:]
    private var unverifiedTap: RadarNotice?
    private(set) var pendingOpen: RadarNotice?
    var next: Request? { requests.first }

    /// A notification can arrive ahead of the read replica or while the
    /// booking check is in flight. A failed refresh still leaves this floor.
    func allowsBooking(_ event: DropEvent, readerKey: String) -> Bool {
        guard reader == nil || reader == readerKey, let revision = event.revision else { return false }
        let floors = reader == nil ? restored(readerKey) : presented
        return revision >= (floors[event.id] ?? 0)
    }

    // Persist only the per-reader high-water marks. Never replay a tap,
    // notification body, device token or destination after launch.
    init(defaults: UserDefaults? = nil) {
        self.defaults = defaults
    }

    private func restored(_ key: String) -> [UUID: Int] {
        guard let data = defaults?.data(forKey: "paddock.notice.revisions." + key) else { return [:] }
        return (try? JSONDecoder().decode([UUID: Int].self, from: data)) ?? [:]
    }

    private mutating func remember(_ notice: RadarNotice) {
        guard notice.origin != .pilotLink,
              notice.revision > (presented[notice.eventID] ?? 0) else { return }
        presented[notice.eventID] = notice.revision
        if let defaults, let data = try? JSONEncoder().encode(presented) {
            defaults.set(data, forKey: "paddock.notice.revisions." + notice.readerKey)
        }
    }

    mutating func bind(_ key: String?) {
        // A cold-start delegate callback may precede the first scene activation.
        // Preserve that callback only when the configured reader matches.
        if reader != key {
            self = Self(defaults: defaults)
            reader = key
            if let key { presented = restored(key) }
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
        if reader == nil { bind(notice.readerKey) }
        guard reader == notice.readerKey else { return false }
        let previous = presented[notice.eventID] ?? 0
        if notice.opened {
            let tap = notice.requiring(atLeast: previous)
            guard pendingOpen != tap, next?.notice != tap else { return false }
            remember(tap)
            pendingOpen = nil
            unverifiedTap = nil
            enqueueTap(tap)
            return true
        }

        guard notice.revision >= previous,
              !requests.contains(where: { $0.notice.eventID == notice.eventID &&
                  $0.notice.revision >= notice.revision }) else { return false }
        // Invalidate an in-flight tap, failed read, or unconsumed route for
        // this event. A late reply to the earlier request cannot confirm it.
        if notice.revision > previous, let tap = pendingOpen ?? unverifiedTap ?? next?.notice,
           tap.opened, tap.eventID == notice.eventID {
            pendingOpen = nil
            unverifiedTap = nil
            remember(notice)
            enqueueTap(tap.requiring(atLeast: notice.revision))
            return true
        }
        requests.removeAll { !$0.notice.opened && $0.notice.eventID == notice.eventID }
        requests.append(Request(notice: notice))
        remember(notice)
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
        guard readerKey == reader, let outstanding = unverifiedTap else { return }
        let tap = outstanding.requiring(atLeast: presented[outstanding.eventID] ?? 0)
        guard tap.visibleEvent(in: events, currentReader: readerKey) != nil else { return }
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
