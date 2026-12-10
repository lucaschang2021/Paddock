import SwiftUI
import SwiftData

struct MemoryTile: View {
    let record: AttendanceRecord
    var body: some View {
        if let event = record.cardEvent {
            VStack(alignment: .leading, spacing: 6) {
                StudioFace(print: StudioPrint(event: event, record: record))
                    .aspectRatio(KeepsakeCard.aspect, contentMode: .fit)
                    .clipShape(.rect(cornerRadius: 8))
                if event.isSample { Text(verbatim: "SAMPLE").font(.caption2.bold()) }
                Text(event.displayTitle).font(.subheadline.weight(.semibold))
                Text([record.localDate, record.city].compactMap { $0 }.joined(separator: " · "))
                    .font(.caption).timingType().foregroundStyle(.secondary)
            }.frame(maxWidth: .infinity, alignment: .leading)
        }
    }
}

private struct JournalEntry: View {
    let record: AttendanceRecord
    @Environment(\.modelContext) private var context
    @State private var photo: UIImage?

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            if let photo { Image(uiImage: photo).resizable().scaledToFit().frame(maxHeight: 320) }
            if let note = record.note, !note.isEmpty { Text(note).font(.body.italic()) }
            if record.recoveredSnapshot == true { Text("由旧版活动缓存补存").font(.caption) }
        }.task(id: record.photoID) {
            photo = (try? MemoryPhoto.find(record.photoID, in: context)).flatMap { UIImage(data: $0.jpeg) }
        }
    }
}

struct MemoryArchive: View {
    let garage: Garage
    let annual: Bool
    @Environment(\.dismiss) private var dismiss
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.dynamicTypeSize) private var type
    @Namespace private var zoom
    @State private var selection: String?
    @State private var cardWall = false
    @State private var columns = 2
    @State private var path: [UUID] = []

    private var months: [MemoryChapter] {
        MemoryChapter.months(garage.attendance ?? [], sample: garage.key == "reader")
    }
    private var periods: [String] {
        annual ? Array(Set(months.map { String($0.id.prefix(4)) })).sorted(by: >) : months.map(\.id)
    }
    private func title(for period: String) -> String {
        guard period.count == 7 else { return period }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = .gmt
        let parts = period.split(separator: "-").compactMap { Int($0) }
        guard parts.count == 2, let date = calendar.date(from: DateComponents(year: parts[0], month: parts[1], day: 1)) else { return period }
        return date.formatted(Date.FormatStyle(locale: AppLanguage.selected.locale, calendar: calendar, timeZone: .gmt).year().month(.wide))
    }

    private var chapters: [MemoryChapter] {
        guard let period = selection ?? periods.first else { return [] }
        return months.filter { annual ? $0.id.hasPrefix(period + "-") : $0.id == period }
    }

    var body: some View {
        NavigationStack(path: $path) {
            ScrollView {
                VStack(alignment: .leading, spacing: 22) {
                    if garage.key == "reader" { Text(verbatim: "SAMPLE").font(.caption.bold()) }
                    if let period = selection ?? periods.first {
                        Menu {
                            ForEach(periods, id: \.self) { item in Button(title(for: item)) { selection = item } }
                        } label: {
                            HStack(alignment: .firstTextBaseline, spacing: 10) {
                                Text(title(for: period)).font(.largeTitle.weight(.semibold)).timingType()
                                Image(systemName: "chevron.down").font(.subheadline)
                            }
                        }
                        summary(chapters.flatMap(\.records))
                        if annual {
                            Picker("浏览方式", selection: $cardWall) {
                                Text("时间轴").tag(false)
                                Text("卡墙").tag(true)
                            }.pickerStyle(.segmented)
                        }
                        if annual && cardWall {
                            Stepper(value: $columns, in: 1...4) { Text("每行 \(columns) 张") }
                            LazyVGrid(columns: Array(repeating: GridItem(.flexible()), count: type.isAccessibilitySize ? 1 : columns)) {
                                ForEach(chapters.flatMap(\.records), id: \.eventID) { tile($0) }
                            }
                            .simultaneousGesture(MagnifyGesture().onEnded { gesture in
                                if gesture.magnification > 1.12 { columns = max(1, columns - 1) }
                                if gesture.magnification < 0.88 { columns = min(4, columns + 1) }
                            })
                        } else {
                            ForEach(chapters) { month in
                                if annual { Text(title(for: month.id)).font(.title.bold()).timingType() }
                                ForEach(month.records, id: \.eventID) { record in
                                    tile(record)
                                    JournalEntry(record: record)
                                    Divider()
                                }
                            }
                        }
                    } else {
                        ContentUnavailableView("尚无到场记录", systemImage: "book.closed")
                    }
                }.padding(22).frame(maxWidth: 640, alignment: .leading).frame(maxWidth: .infinity)
            }
            .navigationTitle(annual ? "年度年鉴" : "月度回顾")
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("完成") { dismiss() } } }
            .navigationDestination(for: UUID.self) { id in
                if let record = garage.attendance?.first(where: { $0.eventID == id }), let event = record.cardEvent {
                    let inspector = ArchiveCard(event: event, record: record, garage: garage) {
                        if path.last == id { path.removeLast() }
                    }
                    if reduceMotion { inspector }
                    else { inspector.navigationTransition(.zoom(sourceID: id, in: zoom)) }
                } else {
                    Color.clear.task { if path.last == id { path.removeLast() } }
                }
            }
        }
    }

    private func tile(_ record: AttendanceRecord) -> some View {
        NavigationLink(value: record.eventID) {
            MemoryTile(record: record).matchedTransitionSource(id: record.eventID, in: zoom)
        }.buttonStyle(.plain).accessibilityIdentifier("archive-card-" + record.eventID.uuidString.lowercased())
    }

    private func summary(_ records: [AttendanceRecord]) -> some View {
        let cities = Set(records.compactMap(\.city)).sorted()
        let groups = Dictionary(grouping: records) { $0.cardEvent?.typeTitle ?? "其他活动" }
        return VStack(alignment: .leading, spacing: 6) {
            Text("参加 \(records.count) 场 · 到访 \(cities.count) 城").font(.title3.weight(.semibold)).accessibilityIdentifier("archive-totals")
            if !cities.isEmpty { Text(cities.joined(separator: " / ")).font(.subheadline) }
            Text(groups.keys.sorted().map { AppLanguage.text($0) + " × " + String(groups[$0]!.count) }.joined(separator: " · "))
                .font(.footnote).foregroundStyle(.secondary)
        }
    }
}

private struct ArchiveCard: View {
    let event: DropEvent
    let record: AttendanceRecord
    let garage: Garage
    let close: () -> Void
    @State private var detail = false

    var body: some View {
        KeepsakeInspector(event: event, record: record, onClose: close, actionTitle: "编辑到场记录") { detail = true }
            .sheet(isPresented: $detail) {
                MemoryEditor(event: event, garage: garage)
            }
    }
}
