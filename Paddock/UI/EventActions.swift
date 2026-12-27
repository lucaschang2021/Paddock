import EventKit
import Foundation
import UserNotifications

enum EventActionError: LocalizedError {
    case calendarPermission, calendarUnavailable, notificationPermission, noFutureTime

    var errorDescription: String? {
        switch self {
        case .calendarPermission: AppLanguage.text("请在系统设置中允许「围场」添加日历事件。")
        case .calendarUnavailable: AppLanguage.text("系统中没有可写入的默认日历。")
        case .notificationPermission: AppLanguage.text("请在系统设置中允许「围场」发送通知。")
        case .noFutureTime: AppLanguage.text("这场活动目前没有可提醒的未来时刻。")
        }
    }
}

struct CalendarOccurrence {
    let start: Date
    let end: Date
    let zone: TimeZone?
    let allDay: Bool

    /// Gregorian date arithmetic keeps a published civil date intact across DST.
    static func civil(first: String, last: String?, zone: TimeZone) -> Self? {
        guard let days = DropEvent.localDays(first: first, last: last, zone: zone) else { return nil }
        return Self(start: days.start, end: days.end, zone: zone, allDay: true)
    }

    @MainActor
    func write(title: String, location: String?, notes: String?) async throws {
        let store = EKEventStore()
        guard try await store.requestWriteOnlyAccessToEvents() else { throw EventActionError.calendarPermission }
        guard let calendar = store.defaultCalendarForNewEvents else { throw EventActionError.calendarUnavailable }
        let entry = EKEvent(eventStore: store)
        entry.calendar = calendar
        entry.title = title
        entry.timeZone = zone
        entry.isAllDay = allDay
        entry.startDate = start
        entry.endDate = end
        entry.location = location
        entry.notes = notes
        try store.save(entry, span: .thisEvent)
    }
}

extension DropEvent {
    var scheduled: Bool { lifecycle == .scheduled }
    var statusText: String {
        switch lifecycle {
        case .scheduled:
            if hasFinished(at: Self.displayDate) { AppLanguage.text("已结束") }
            else if startsAt == nil && startDate == nil && knownUntilDate == nil { AppLanguage.text("待公布") }
            else { AppLanguage.text("已公布") }
        case .postponed: AppLanguage.text("已延期")
        case .cancelled: AppLanguage.text("已取消")
        case .completed: AppLanguage.text("已结束")
        }
    }
    var timingHint: String? {
        guard scheduled, let startsAt else { return nil }
        let untilStart = startsAt.timeIntervalSinceNow
        if untilStart > 0 && untilStart <= 86400 { return AppLanguage.text("即将开始") }
        if untilStart <= 0, let endsAt, Date.now < endsAt { return AppLanguage.text("进行中") }
        return nil
    }
    var displayID: String { isSample ? posterName : id.uuidString.lowercased() }
    var displayZone: TimeZone { TimeZone(identifier: timeZoneID) ?? .gmt }
    func timestamp(_ date: Date) -> String {
        let style = Date.FormatStyle(date: .abbreviated, time: .shortened, locale: AppLanguage.selected.locale, timeZone: displayZone)
        return date.formatted(style) + " · " + displayZone.identifier
    }
    var occurrenceText: String {
        if let startsAt { return [timestamp(startsAt), endsAt.map(timestamp)].compactMap { $0 }.joined(separator: " — ") }
        if let startDate { return [startDate, endDate == startDate ? nil : endDate].compactMap { $0 }.joined(separator: " — ") }
        if let knownUntilDate { return AppLanguage.format("截至 %@，开始日期待公布", knownUntilDate) }
        return AppLanguage.text("举办时间待公布")
    }
    var occurrence: CalendarOccurrence? {
        guard scheduled else { return nil }
        return publishedOccurrence
    }
    var publishedOccurrence: CalendarOccurrence? {
        guard knownUntilDate == nil else { return nil }
        if let startsAt {
            return CalendarOccurrence(start: startsAt, end: endsAt ?? startsAt, zone: displayZone, allDay: false)
        }
        if let startDate, let zone = TimeZone(identifier: timeZoneID) { return .civil(first: startDate, last: endDate, zone: zone) }
        if isSample, let bookingStartTime {
            return CalendarOccurrence(start: bookingStartTime, end: bookingStartTime.addingTimeInterval(900), zone: displayZone, allDay: false)
        }
        return nil
    }
    func reminderTime(now: Date) -> Date? {
        guard scheduled else { return nil }
        return [upcomingBookingTime, startsAt].compactMap { $0 }.filter { $0 > now }.min()
    }
}

enum LocalEventReminder {
    static func identifier(_ eventID: UUID, garage: Garage) -> String {
        "paddock.\(garage.key).reminder.\(eventID.uuidString)"
    }
    static func remove(_ id: UUID, garage: Garage) {
        UNUserNotificationCenter.current().removePendingNotificationRequests(withIdentifiers: [identifier(id, garage: garage)])
    }
    static func schedule(_ event: DropEvent, garage: Garage, askPermission: Bool, existingKind: String? = nil) async throws {
        let center = UNUserNotificationCenter.current()
        let status = await center.notificationSettings().authorizationStatus
        if status == .notDetermined && askPermission {
            guard try await center.requestAuthorization(options: [.alert, .sound]) else { throw EventActionError.notificationPermission }
        } else if ![.authorized, .provisional, .ephemeral].contains(status) {
            throw EventActionError.notificationPermission
        }
        let target: Date?
        switch existingKind {
        case "booking": target = event.upcomingBookingTime
        case "occurrence": target = event.startsAt
        default: target = event.reminderTime(now: .now)
        }
        guard event.scheduled, let time = target, time > .now else { throw EventActionError.noFutureTime }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = .gmt
        var components = calendar.dateComponents([.year, .month, .day, .hour, .minute, .second], from: time)
        components.timeZone = .gmt
        let content = UNMutableNotificationContent()
        content.title = (event.isSample ? AppLanguage.text("【围场示例】") : "") + event.displayTitle
        content.body = AppLanguage.text(time == event.bookingStartTime ? "预约开放时间到了。" : "活动开始时间到了。")
        content.userInfo = ["timing": time == event.bookingStartTime ? "booking" : "occurrence", "revision": event.revision ?? 0]
        content.sound = .default
        try await center.add(UNNotificationRequest(identifier: identifier(event.id, garage: garage), content: content,
            trigger: UNCalendarNotificationTrigger(dateMatching: components, repeats: false)))
    }
}
