import Foundation
import Observation
import SwiftData

@Model
final class Garage {
    @Attribute(.unique) var key: String
    var editionData: Data
    var team: String
    var appearance: String
    var planned: [UUID]
    var collectedPosters: [UUID]?
    var calendarEntries: [UUID]

    init(editionData: Data) {
        self.key = "reader"
        self.editionData = editionData
        self.team = TeamLivery.mercedes.rawValue
        self.appearance = "system"
        self.planned = []
        self.calendarEntries = []
    }
}

@MainActor
@Observable
final class PaddockStore {
    private(set) var garage: Garage?
    private(set) var events: [DropEvent] = []
    private(set) var errorMessage: String?

    func load(in context: ModelContext, from client: any FlowTracerClient) async {
        guard garage == nil else { return }
        errorMessage = nil
        do {
            var request = FetchDescriptor<Garage>(predicate: #Predicate { $0.key == "reader" })
            request.fetchLimit = 1
            let existing = try context.fetch(request).first
            if let existing,
               let cached = try? JSONDecoder().decode([DropEvent].self, from: existing.editionData),
               !cached.isEmpty {
                events = cached
                garage = existing
                return
            }

            let edition = try await client.events()
            let data = try JSONEncoder().encode(edition)
            let reader: Garage
            if let existing {
                existing.editionData = data
                reader = existing
            } else {
                reader = Garage(editionData: data)
                context.insert(reader)
            }
            try context.save()
            events = edition
            garage = reader
        } catch {
            context.rollback()
            errorMessage = error.localizedDescription
        }
    }
}
