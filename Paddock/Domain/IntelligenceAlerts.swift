import Foundation

enum IntelligenceAlertKind: String, Codable, Hashable {
    case newEvent = "new_event"
    case bookingOpened = "booking_opened"
    case scheduleChanged = "schedule_changed"
    case eventCancelled = "event_cancelled"
    case eventPostponed = "event_postponed"
}

struct IntelligenceAlert: Codable, Hashable, Identifiable {
    let eventID: UUID
    let revision: Int
    let kind: IntelligenceAlertKind
    let title: String
    let body: String

    var id: String { alertKey }
    var alertKey: String { "\(eventID.uuidString.lowercased())|\(revision)|\(kind.rawValue)" }
}

enum IntelligenceAlertPlanner {
    static func plan(
        previous: [DropEvent],
        current: [DropEvent],
        plannedIDs: Set<UUID>,
        deliveredKeys: Set<String> = [],
        now: Date = .now
    ) -> [IntelligenceAlert] {
        let priorByID = RadarSnapshot.latest(previous)
        var seenKeys = deliveredKeys
        var alerts: [IntelligenceAlert] = []

        func emit(_ alert: IntelligenceAlert) {
            guard seenKeys.insert(alert.alertKey).inserted else { return }
            alerts.append(alert)
        }

        for event in current {
            guard !event.isSample, !event.isUnpublished,
                  let revision = event.revision, revision > 0 else { continue }

            guard let old = priorByID[event.id] else {
                if event.lifecycle == .scheduled,
                   !event.hasFinished(at: now),
                   !event.requiresVerifiedBooking {
                    let place = event.location.isEmpty ? "地点待公布" : event.location
                    emit(IntelligenceAlert(
                        eventID: event.id,
                        revision: revision,
                        kind: .newEvent,
                        title: "新 F1 活动上线",
                        body: "\(event.title) · \(place)"
                    ))
                }
                continue
            }

            guard revision > (old.revision ?? 0) else { continue }
            let isWatched = plannedIDs.contains(event.id)

            if isWatched, old.lifecycle != .cancelled, event.lifecycle == .cancelled {
                emit(IntelligenceAlert(
                    eventID: event.id,
                    revision: revision,
                    kind: .eventCancelled,
                    title: "行程活动已取消",
                    body: "\(event.title) 已取消，请及时调整安排。"
                ))
                continue
            }

            if isWatched, old.lifecycle != .postponed, event.lifecycle == .postponed {
                emit(IntelligenceAlert(
                    eventID: event.id,
                    revision: revision,
                    kind: .eventPostponed,
                    title: "行程活动已延期",
                    body: "\(event.title) 已延期，请关注最新公布时间。"
                ))
            }

            let wasOpen = ["open", "reopened"].contains(old.bookingStatus ?? "") && old.bookingURL != nil
            let isNowOpen = event.lifecycle == .scheduled
                && !event.hasFinished(at: now)
                && ["open", "reopened"].contains(event.bookingStatus ?? "")
                && event.bookingURL != nil
            if isNowOpen && !wasOpen {
                emit(IntelligenceAlert(
                    eventID: event.id,
                    revision: revision,
                    kind: .bookingOpened,
                    title: "活动预约已开放",
                    body: "\(event.title) 现已开放预约。"
                ))
            }

            if isWatched, event.lifecycle == .scheduled, !event.hasFinished(at: now) {
                let scheduleRevised = old.startDate != event.startDate
                    || old.endDate != event.endDate
                    || old.startsAt != event.startsAt
                    || old.venue != event.venue
                    || old.location != event.location
                if scheduleRevised {
                    emit(IntelligenceAlert(
                        eventID: event.id,
                        revision: revision,
                        kind: .scheduleChanged,
                        title: "行程活动信息更新",
                        body: "\(event.title) 的日期或场地信息已更新。"
                    ))
                }
            }
        }

        return alerts
    }
}
