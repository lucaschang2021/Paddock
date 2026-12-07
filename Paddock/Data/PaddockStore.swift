import Foundation
import Observation
import SwiftData

struct AttendanceRecord: Codable, Hashable {
    let eventID: UUID
    let attendedAt: Date
    var cardEvent: DropEvent?
    var issueID: UUID?
}

@Model
final class Garage {
    @Attribute(.unique) var key: String
    var editionData: Data
    var team: String
    var appearance: String
    var planned: [UUID]
    var collectedPosters: [UUID]?
    var calendarEntries: [UUID]
    var reminderIDs: [UUID]?
    var attendanceData: Data?

    init(editionData: Data, key: String = "reader") {
        self.key = key
        self.editionData = editionData
        self.team = TeamLivery.mercedes.rawValue
        self.appearance = "system"
        self.planned = []
        self.calendarEntries = []
    }
}

extension Garage {
    var attendance: [AttendanceRecord]? {
        guard let attendanceData else { return nil }
        return try? JSONDecoder().decode([AttendanceRecord].self, from: attendanceData)
    }

    func markAttended(_ id: UUID, at date: Date, event: DropEvent? = nil) {
        var records = attendance ?? []
        guard !records.contains(where: { $0.eventID == id }) else { return }
        records.append(AttendanceRecord(eventID: id, attendedAt: date, cardEvent: event, issueID: UUID()))
        attendanceData = try? JSONEncoder().encode(records)
    }

    func removeAttendance(_ id: UUID) {
        attendanceData = try? JSONEncoder().encode((attendance ?? []).filter { $0.eventID != id })
    }

    func attendanceRecords(in interval: DateInterval) -> [AttendanceRecord] {
        (attendance ?? []).filter { interval.start <= $0.attendedAt && $0.attendedAt < interval.end }
            .sorted { $0.attendedAt < $1.attendedAt }
    }

    var retainedIDs: Set<UUID> {
        Set(planned + (collectedPosters ?? []) + (reminderIDs ?? []) + (attendance ?? []).map(\.eventID) + calendarEntries)
    }
}

@MainActor
@Observable
final class PaddockStore {
    private(set) var garage: Garage?
    private(set) var events: [DropEvent] = []
    private(set) var savedEvents: [DropEvent] = []
    private(set) var errorMessage: String?
    private(set) var isRefreshing = false
    private(set) var offline = false
    private(set) var refreshedAt: Date?
    @ObservationIgnored private var lastSnapshot: RadarSnapshot?

    private func reader(in context: ModelContext, key: String) throws -> Garage {
        if let garage, garage.key == key { return garage }
        var request = FetchDescriptor<Garage>(predicate: #Predicate { $0.key == key })
        request.fetchLimit = 1
        if let existing = try context.fetch(request).first { return existing }
        let reader = Garage(editionData: Data(), key: key)
        context.insert(reader)
        try context.save()
        return reader
    }

    func loadSample(in context: ModelContext, from client: any FlowTracerClient) async {
        guard !isRefreshing else { return }
        isRefreshing = true
        defer { isRefreshing = false }
        do {
            let reader = try reader(in: context, key: "reader")
            if !reader.editionData.isEmpty {
                events = try JSONDecoder().decode([DropEvent].self, from: reader.editionData)
            } else {
                let edition = try await client.events()
                reader.editionData = try JSONEncoder().encode(edition)
                try context.save()
                events = edition
            }
            garage = reader
            errorMessage = nil
        } catch { errorMessage = error.localizedDescription }
    }

    func refresh(in context: ModelContext, from client: HTTPFlowTracerClient) async {
        guard !isRefreshing else { return }
        isRefreshing = true
        defer { isRefreshing = false }
        do {
            let reader = try reader(in: context, key: client.endpoint.cacheKey)
            if garage == nil {
                garage = reader
                if !reader.editionData.isEmpty,
                   let cached = try? JSONDecoder().decode(RadarSnapshot.self, from: reader.editionData) {
                    show(cached)
                }
            }
            var next = try await client.snapshot(previous: lastSnapshot)
            try Task.checkCancellation()
            let prior = RadarSnapshot.latest(events + savedEvents)
            let incoming = RadarSnapshot.latest(next.events)
            let retained = reader.retainedIDs
            for (id, old) in prior {
                if let latest = incoming[id] {
                    if (old.revision ?? 0) > (latest.revision ?? 0) { next.saved.append(old) }
                } else if retained.contains(id) { next.saved.append(old) }
            }
            offline = false
            next.refreshedAt = .now
            try commit(next, reader: reader, context: context)
            errorMessage = nil
        } catch {
            if !Task.isCancelled {
                offline = (error as? URLError).map { [.notConnectedToInternet, .networkConnectionLost].contains($0.code) } ?? false
                errorMessage = error.localizedDescription
            }
        }
    }

    func refreshDetail(_ id: UUID, in context: ModelContext, from client: HTTPFlowTracerClient) async {
        guard let reader = garage, reader.key == client.endpoint.cacheKey, lastSnapshot != nil else { return }
        do {
            let new = try await client.event(id: id)
            try Task.checkCancellation()
            guard var snapshot = lastSnapshot else { return }
            let latest = (events + savedEvents).filter { $0.id == id }.compactMap(\.revision).max() ?? 0
            guard let revision = new.revision, revision > latest else { return }
            snapshot.saved.removeAll { $0.id == id }
            snapshot.saved.append(new)
            try commit(snapshot, reader: reader, context: context)
        } catch {
            if !Task.isCancelled { errorMessage = error.localizedDescription }
        }
    }

    private func commit(_ snapshot: RadarSnapshot, reader: Garage, context: ModelContext) throws {
        let previousData = reader.editionData
        reader.editionData = try JSONEncoder().encode(snapshot)
        do { try context.save() }
        catch {
            reader.editionData = previousData
            throw error
        }
        show(snapshot)
    }

    private func show(_ snapshot: RadarSnapshot) {
        lastSnapshot = snapshot
        events = snapshot.events
        savedEvents = snapshot.saved
        refreshedAt = snapshot.refreshedAt
    }
}
