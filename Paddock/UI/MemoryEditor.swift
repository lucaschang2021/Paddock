import SwiftUI
import SwiftData
import PhotosUI
import ImageIO

struct MemoryEditor: View {
    let event: DropEvent
    let garage: Garage
    @Environment(\.modelContext) private var context
    @Environment(\.dismiss) private var dismiss
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var date: Date
    @State private var note: String
    @State private var city: String
    @State private var selected: PhotosPickerItem?
    @State private var photo: Data?
    @State private var photoChanged = false
    @State private var loadingPhoto = false
    @State private var issued: AttendanceRecord?
    @State private var removing = false
    @State private var error: String?

    init(event: DropEvent, garage: Garage) {
        self.event = event
        self.garage = garage
        let record = garage.attendance?.first { $0.eventID == event.id }
        _date = State(initialValue: record?.attendedAt ?? event.suggestedAttendance(at: .now))
        _note = State(initialValue: record?.note ?? "")
        _city = State(initialValue: record?.city ?? "")
    }

    private var existing: AttendanceRecord? { garage.attendance?.first { $0.eventID == event.id } }
    private var zone: TimeZone {
        TimeZone(identifier: existing?.zoneID ?? event.timeZoneID) ?? .current
    }
    private var validVisit: Bool {
        if let existing, existing.attendedAt == date { return true }
        return (existing?.cardEvent ?? event).permitsVisit(date, at: .now, in: zone)
    }

    var body: some View {
        NavigationStack {
            if let issued, let original = issued.cardEvent {
                ScrollView {
                VStack(spacing: 24) {
                    if original.isSample { Text(verbatim: "SAMPLE").font(.caption.bold()) }
                    Text("已加入收藏墙").font(.largeTitle.bold())
                    StudioFace(print: StudioPrint(event: original, record: issued))
                        .aspectRatio(KeepsakeCard.aspect, contentMode: .fit)
                    Text(original.displayTitle).font(.title3.weight(.semibold))
                    Text(issued.localDate ?? "").timingType()
                        .accessibilityIdentifier("memory-local-date")
                    Button("完成") { dismiss() }.buttonStyle(.glassProminent)
                        .accessibilityIdentifier("memory-done")
                }
                .padding(24)
                }
                .transition(reduceMotion ? .identity : .scale(scale: 0.94).combined(with: .opacity))
            } else {
                Form {
                    Section {
                        if event.isSample { Text(verbatim: "SAMPLE").font(.caption.bold()) }
                        Text((existing?.cardEvent ?? event).displayTitle).font(.headline)
                        DatePicker("到场时间", selection: $date, in: ...Date.now).timingType()
                            .environment(\.timeZone, zone)
                        if !validVisit {
                            Text("请选择活动期间的到场时间。").font(.footnote).foregroundStyle(.red)
                        }
                        Text(zone.identifier).font(.caption).timingType()
                    } footer: { Text("这是你自己的到场记录。照片和笔记保存在本机。") }
                    Section {
                        TextField("到访城市", text: $city)
                        TextField("一句话回忆", text: $note, axis: .vertical)
                            .accessibilityIdentifier("memory-note")
                        if let photo, let image = UIImage(data: photo) {
                            Image(uiImage: image).resizable().scaledToFit().frame(maxHeight: 200)
                            Button("移除照片") { selected = nil; self.photo = nil; photoChanged = true }
                        }
                        PhotosPicker(selection: $selected, matching: .images) {
                            Label("选择现场照片", systemImage: "photo")
                        }
                        if loadingPhoto { ProgressView() }
                    }
                    if existing != nil {
                        Button("删除到场记录", role: .destructive) { removing = true }
                    }
                }
                .navigationTitle(existing == nil ? "记录我已到场" : "编辑到场记录")
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) { Button("取消") { dismiss() } }
                    ToolbarItem(placement: .confirmationAction) {
                        Button("保存") { save() }.disabled(loadingPhoto || !validVisit)
                            .accessibilityIdentifier("save-memory")
                    }
                }
            }
        }
        .task {
            do {
                if !photoChanged { photo = try MemoryPhoto.find(existing?.photoID, in: context)?.jpeg }
                if existing == nil && city.isEmpty { city = CityDirectory.matchedCity(in: event.location) ?? "" }
            } catch { self.error = error.localizedDescription }
        }
        .task(id: selected) {
            guard let selected else { loadingPhoto = false; return }
            loadingPhoto = true
            defer { if !Task.isCancelled { loadingPhoto = false } }
            do {
                let data = try await selected.loadTransferable(type: Data.self)
                try Task.checkCancellation()
                guard let data, let source = CGImageSourceCreateWithData(data as CFData, nil),
                      let thumbnail = CGImageSourceCreateThumbnailAtIndex(source, 0, [
                        kCGImageSourceCreateThumbnailFromImageAlways: true,
                        kCGImageSourceCreateThumbnailWithTransform: true,
                        kCGImageSourceThumbnailMaxPixelSize: 1600
                      ] as CFDictionary), let jpeg = UIImage(cgImage: thumbnail).jpegData(compressionQuality: 0.85)
                else { throw CocoaError(.fileReadCorruptFile) }
                photo = jpeg
                photoChanged = true
            } catch { if !Task.isCancelled { self.error = error.localizedDescription } }
        }
        .confirmationDialog("删除到场记录及其照片？", isPresented: $removing) {
            Button("确认删除", role: .destructive) { remove() }
        }
        .alert("保存失败", isPresented: Binding(get: { error != nil }, set: { if !$0 { error = nil } })) {
            Button("好") { error = nil }
        } message: { Text(error ?? "") }
    }

    private func save() {
        let isNew = existing == nil
        guard validVisit else { return }
        do {
            var record = existing ?? AttendanceRecord(eventID: event.id, attendedAt: date,
                cardEvent: event, issueID: UUID(), artworkVersion: 4, renderVersion: AttendanceRecord.visitDayVersion)
            let priorDay = record.personalPrintDay
            record.setDate(date, zone: zone)
            let place = city.trimmingCharacters(in: .whitespacesAndNewlines)
            record.city = place.isEmpty ? nil : place
            record.note = note.trimmingCharacters(in: .whitespacesAndNewlines)
            if photoChanged {
                if let old = try MemoryPhoto.find(record.photoID, in: context) { context.delete(old) }
                let replacement = photo.map { MemoryPhoto(jpeg: $0) }
                if let replacement { context.insert(replacement) }
                record.photoID = replacement?.id
            }
            if record.printData == nil, let original = record.cardEvent {
                record.printData = try JSONEncoder().encode(StudioPrint(event: original, record: record))
            } else if let bytes = record.printData, let day = record.personalPrintDay, priorDay != day {
                // A deliberate journal correction changes only the day stamp.
                var master = try JSONDecoder().decode(StudioPrint.self, from: bytes)
                master.printedDay = day
                record.printData = try JSONEncoder().encode(master)
            }
            try garage.updateMemory(record)
            try context.save()
            if isNew {
                withAnimation(reduceMotion ? nil : .spring(duration: 0.45)) { issued = record }
            } else { dismiss() }
        } catch { context.rollback(); self.error = error.localizedDescription }
    }

    private func remove() {
        do {
            if let old = try MemoryPhoto.find(existing?.photoID, in: context) { context.delete(old) }
            try garage.removeAttendance(event.id)
            try context.save()
            dismiss()
        } catch { context.rollback(); self.error = error.localizedDescription }
    }
}
