import SwiftUI
import UserNotifications

enum PaddockTab: String, CaseIterable, Identifiable {
    case discover, schedule, wall, profile
    var id: Self { self }

    var title: String {
        switch self {
        case .discover: "发现"
        case .wall: "收藏墙"
        case .profile: "我的"
        case .schedule: "行程"
        }
    }

    var symbol: String {
        switch self {
        case .discover: "square.grid.2x2"
        case .wall: "square.stack.3d.up"
        case .profile: "person.crop.circle"
        case .schedule: "calendar"
        }
    }
}

struct PaddockHome: View {
    let events: [DropEvent]
    let garage: Garage
    var configureSource: () -> Void = {}
    var savedEvents: [DropEvent] = []
    var refreshDetail: (UUID) async -> Void = { _ in }
    @Environment(\.modelContext) private var context
    @Namespace private var zoom
    @State private var tab = PaddockTab.discover
    @State private var selectedCity: WorldCity?
    @State private var path: [DropRoute] = []
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var library: [DropEvent] {
        let ids = Set(events.map(\.id))
        let existing = ids.union(savedEvents.map(\.id))
        let issued = (garage.attendance ?? []).compactMap(\.cardEvent).filter { !existing.contains($0.id) }
        return events + savedEvents.filter { !ids.contains($0.id) } + issued
    }

    private struct ReminderInputs: Equatable {
        let events: [DropEvent]
        let ids: [UUID]
    }

    var body: some View {
        NavigationStack(path: $path) {
            Group {
                switch tab {
                case .discover:
                    DiscoverView(events: events, garage: garage, zoom: zoom, selectedCity: $selectedCity,
                                 configureSource: configureSource)
                case .wall:
                    PosterWall(events: library, garage: garage, zoom: zoom)
                case .profile:
                    ReaderProfile(garage: garage, configureSource: configureSource)
                case .schedule:
                    let planned = Set(garage.planned)
                    ScheduleIndex(events: library.filter { planned.contains($0.id) }, zoom: zoom)
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background { LiveryMist(accent: .gray, companion: .gray, showsMark: false) }
            .safeAreaInset(edge: .bottom, spacing: 0) {
                GlassEffectContainer(spacing: 6) {
                    VStack(spacing: 8) {
                        TimelineView(.periodic(from: .now, by: 1)) { tick in
                            // Keep the original mini-bar as the return target even if a booking opens in detail.
                            let pinned = path.first.flatMap { route in
                                route.entrance == .mini ? events.first { $0.id == route.id } : nil
                            }
                            if let event = pinned ?? DropEvent.next(in: events, after: tick.date),
                               let start = event.bookingStartTime {
                                MiniDropBar(event: event, start: start, now: tick.date, zoom: zoom)
                            }
                        }
                        FloatingTabs(selection: $tab)
                    }
                    .padding(.horizontal, 16)
                    .padding(.vertical, 4)
                    .frame(maxWidth: 640)
                    .frame(maxWidth: .infinity)
                }
            }
            .toolbar(.hidden, for: .navigationBar)
            .navigationDestination(for: DropRoute.self) { route in
                if let event = library.first(where: { $0.id == route.id }) {
                    let detail = EventDestination(event: event, garage: garage, entrance: route.entrance) {
                        guard path.last == route else { return }
                        path.removeLast()
                    }
                    Group { if reduceMotion {
                        detail
                    } else {
                        detail.navigationTransition(.zoom(sourceID: route, in: zoom))
                    } }.task(id: route.id) { if !event.isSample { await refreshDetail(route.id) } }
                }
            }
        }
        .modifier(PosterMotionScope())
        .task(id: ReminderInputs(events: library, ids: garage.reminderIDs ?? [])) {
            guard !(garage.reminderIDs ?? []).isEmpty else { return }
            let pending = await UNUserNotificationCenter.current().pendingNotificationRequests()
            for event in library where garage.reminderIDs?.contains(event.id) == true {
                if Task.isCancelled { return }
                let request = pending.first { $0.identifier == LocalEventReminder.identifier(event.id, garage: garage) }
                if !event.scheduled || request == nil {
                    LocalEventReminder.remove(event.id, garage: garage)
                    garage.reminderIDs?.removeAll { $0 == event.id }
                    try? context.save()
                } else if let request, request.content.userInfo["revision"] as? Int != event.revision {
                    do {
                        try await LocalEventReminder.schedule(event, garage: garage, askPermission: false,
                                                              existingKind: request.content.userInfo["timing"] as? String)
                    } catch {
                        if Task.isCancelled { return }
                        LocalEventReminder.remove(event.id, garage: garage)
                        garage.reminderIDs?.removeAll { $0 == event.id }
                        try? context.save()
                    }
                    if garage.reminderIDs?.contains(event.id) != true {
                        LocalEventReminder.remove(event.id, garage: garage)
                    }
                }
            }
        }
    }
}

private struct EventDestination: View {
    let event: DropEvent
    let garage: Garage
    let entrance: Entrance
    let close: () -> Void
    @State private var readingEvent = false

    var body: some View {
        if !readingEvent, entrance == .sampleKeepsake, event.isSample {
            KeepsakeInspector(event: event, record: nil, onClose: close) { readingEvent = true }
        } else if !readingEvent, entrance == .keepsake,
                  let record = garage.attendance?.first(where: { $0.eventID == event.id }) {
            KeepsakeInspector(event: record.cardEvent ?? event, record: record, onClose: close) { readingEvent = true }
        } else {
            DropDetailSheet(event: event, garage: garage, onClose: close)
        }
    }
}

private struct MiniDropBar: View {
    let event: DropEvent
    let start: Date
    let now: Date
    let zoom: Namespace.ID
    @Environment(\.dynamicTypeSize) private var type

    var body: some View {
        let route = DropRoute(event, .mini)
        NavigationLink(value: route) {
            HStack(spacing: 10) {
                EventArtwork(event: event)
                    .frame(width: 42, height: 42).clipShape(.rect(cornerRadius: 9))
                    .accessibilityHidden(true)
                let layout = type.isAccessibilitySize ? AnyLayout(VStackLayout(alignment: .leading, spacing: 2)) :
                    AnyLayout(HStackLayout(spacing: 8))
                layout {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("即将放号").font(.caption2.weight(.semibold)).foregroundStyle(.secondary)
                        Text(event.displayTitle).font(.subheadline.weight(.semibold)).lineLimit(1)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    Text(verbatim: DropClock(until: start, from: now).digits)
                        .font(.subheadline.weight(.bold)).timingType().fixedSize()
                }
                Image(systemName: "chevron.right").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
            }
            .padding(.leading, 8).padding(.trailing, 15).padding(.vertical, 7)
            .contentShape(.rect(cornerRadius: 19))
            .glassEffect(.regular.interactive(), in: .rect(cornerRadius: 19))
            .matchedTransitionSource(id: route, in: zoom)
        }
        .buttonStyle(.plain)
        .accessibilityLabel("\(event.displayTitle)，即将放号")
        .accessibilityValue(DropClock(until: start, from: now).digits)
        .accessibilityHint("打开活动详情")
        .accessibilityIdentifier("global-mini-drop")
    }
}

private struct FloatingTabs: View {
    @Binding var selection: PaddockTab
    @Environment(\.dynamicTypeSize) private var type

    @Environment(\.locale) private var locale

    var body: some View {
        let stacked = locale.language.languageCode?.identifier == "en" && !type.isAccessibilitySize
        let layout = stacked ? AnyLayout(VStackLayout(spacing: 3)) : AnyLayout(HStackLayout(spacing: 6))
        HStack(spacing: 0) {
            ForEach(PaddockTab.allCases) { item in
                Button {
                    selection = item
                } label: {
                    layout {
                        Image(systemName: item.symbol)
                            .symbolVariant(selection == item ? .fill : .none)
                        if !type.isAccessibilitySize {
                            Text(LocalizedStringKey(item.title))
                                .font((stacked ? Font.caption : .footnote).weight(selection == item ? .semibold : .regular))
                                .multilineTextAlignment(.center)
                                .lineLimit(stacked ? 2 : 1)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    .foregroundStyle(selection == item ? Color.primary : Color.secondary)
                    .frame(maxWidth: .infinity, minHeight: stacked ? 48 : 44)
                    .contentShape(.rect)
                }
                .buttonStyle(.plain)
                .accessibilityLabel(Text(LocalizedStringKey(item.title)))
                .accessibilityAddTraits(selection == item ? .isSelected : [])
                .accessibilityIdentifier("tab-\(item.rawValue)")
            }
        }
        .padding(.horizontal, 8).padding(.vertical, 2)
        .frame(maxWidth: 420)
        .glassEffect(.regular, in: .capsule)
    }
}

private struct ScheduleIndex: View {
    let events: [DropEvent]
    let zoom: Namespace.ID

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 22) {
                Text("行程").font(.largeTitle.bold()).accessibilityAddTraits(.isHeader)
                    .padding(.top, 22)
                if events.isEmpty {
                    ContentUnavailableView("还没有收藏的活动", systemImage: "bookmark",
                                           description: Text("在活动详情中轻点书签，即可加入行程。"))
                } else {
                    ForEach(events.sorted { ($0.publishedOccurrence?.start ?? .distantFuture) < ($1.publishedOccurrence?.start ?? .distantFuture) }) { event in
                        let route = DropRoute(event, .schedule)
                        NavigationLink(value: route) {
                            HStack(spacing: 12) {
                                EventArtwork(event: event)
                                    .frame(width: 56, height: 56).clipShape(.rect(cornerRadius: 8))
                                    .matchedTransitionSource(id: route, in: zoom)
                                VStack(alignment: .leading, spacing: 4) {
                                    Text(event.displayTitle).font(.headline)
                                    if event.isSample { BookingDateLabel(event: event).font(.caption).foregroundStyle(.secondary) }
                                    else {
                                        Text(event.occurrenceText).font(.caption).timingType()
                                        Text(event.statusText).font(.caption).foregroundStyle(.secondary)
                                    }
                                }
                                Spacer()
                                Image(systemName: "chevron.right").font(.footnote).foregroundStyle(.secondary)
                            }
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("schedule-\(event.displayID)")
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(22)
        }
    }
}

private struct PosterWall: View {
    let events: [DropEvent]
    let garage: Garage
    let zoom: Namespace.ID
    @Environment(\.dynamicTypeSize) private var type
    @State private var showsExamples = false
    @State private var studioOpen = false
    @State private var chooseCity = false
    @State private var city: WorldCity?
    @State private var theme: StudioTheme?

    var body: some View {
        let lookup = RadarSnapshot.latest(events)
        let records = (garage.attendance ?? []).sorted { $0.attendedAt > $1.attendedAt }
        let saved = Set(garage.collectedPosters ?? [])
        let posters = events.filter { saved.contains($0.id) }
        wallContent(records: records, lookup: lookup, posters: posters)
            .sheet(isPresented: $chooseCity) { CityPicker(selection: $city) }
            .sheet(isPresented: $studioOpen) { StudioGallery() }
    }

    private func wallContent(records: [AttendanceRecord], lookup: [UUID: DropEvent], posters: [DropEvent]) -> some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 22) {
                Text("收藏墙").font(.largeTitle.bold()).accessibilityAddTraits(.isHeader)
                HStack {
                    Text("到场 \(records.count) · 海报 \(posters.count)").font(.subheadline).foregroundStyle(.secondary)
                    Spacer()
                    Button("Card Studio") { studioOpen = true }.buttonStyle(.glass).accessibilityIdentifier("open-studio")
                }
                Text("参与纪念卡").font(.title2.bold()).accessibilityAddTraits(.isHeader)
                if !records.isEmpty {
                    HStack {
                        Button(city?.displayName ?? AppLanguage.text("全球")) { chooseCity = true }
                        Picker("活动类型", selection: $theme) {
                            Text("全部类型").tag(nil as StudioTheme?)
                            ForEach(StudioTheme.allCases) { Text(LocalizedStringKey($0.rawValue)).tag(Optional($0)) }
                        }
                    }
                }
                let visible = records.filter { record in
                    guard let event = record.cardEvent ?? lookup[record.eventID] else { return false }
                    return (city?.matches(location: event.location) ?? true) && (theme == nil || theme == StudioTheme(event: event))
                }
                if visible.isEmpty && !records.isEmpty { Text("当前筛选下没有纪念卡").foregroundStyle(.secondary) }
                if records.isEmpty {
                    Text("在活动详情记录到场后，即可在这里查看专属纪念卡。")
                        .font(.subheadline).foregroundStyle(.secondary)
                }
                LazyVStack(alignment: .leading, spacing: 16) {
                    ForEach(visible, id: \.eventID) { record in
                        if let event = record.cardEvent ?? lookup[record.eventID] {
                            let route = DropRoute(event, .keepsake)
                            NavigationLink(value: route) {
                                KeepsakeCard(event: event, record: record)
                                    .matchedTransitionSource(id: route, in: zoom)
                            }
                            .buttonStyle(.plain)
                            .accessibilityLabel("参与纪念卡，\(event.displayTitle)，\(event.displayLocation)，\(event.keepsakeDate(record: record))")
                            .accessibilityIdentifier("keepsake-\(event.displayID)")
                        }
                    }
                }
                if garage.key == "reader", events.contains(where: \.isSample) {
                    Button {
                        showsExamples.toggle()
                    } label: {
                        HStack {
                            Label("预览示例纪念卡", systemImage: "ticket")
                            Spacer()
                            Image(systemName: showsExamples ? "chevron.up" : "chevron.down")
                        }.frame(minHeight: 44)
                    }
                    .accessibilityValue(showsExamples ? "已展开" : "已收起")
                    .accessibilityIdentifier("sample-keepsake")
                    if showsExamples {
                        ForEach(events.filter(\.isSample)) { example in
                            let route = DropRoute(example, .sampleKeepsake)
                            NavigationLink(value: route) {
                                HStack(spacing: 12) {
                                    EventArtwork(event: example)
                                        .frame(width: 48, height: 42).clipShape(.rect(cornerRadius: 6))
                                        .accessibilityHidden(true)
                                    Text(example.displayTitle)
                                    Spacer()
                                    Image(systemName: "chevron.right").font(.caption)
                                }.frame(minHeight: 44)
                                .matchedTransitionSource(id: route, in: zoom)
                            }
                            .buttonStyle(.plain)
                            .accessibilityIdentifier("sample-\(example.displayID)")
                        }
                    }
                }
                Divider()
                Text("收藏海报").font(.title2.bold()).accessibilityAddTraits(.isHeader)
                if posters.isEmpty {
                    Text("在活动详情轻点「收藏海报」即可保存封面。").font(.subheadline).foregroundStyle(.secondary)
                } else {
                    let columns = Array(repeating: GridItem(.flexible(), spacing: 14), count: type.isAccessibilitySize ? 1 : 2)
                    LazyVGrid(columns: columns, alignment: .leading, spacing: 20) {
                        ForEach(posters) { event in
                            let route = DropRoute(event, .wall)
                            NavigationLink(value: route) {
                                VStack(alignment: .leading, spacing: 6) {
                                    CoverArt(event: event)
                                        .matchedTransitionSource(id: route, in: zoom)
                                    Text(event.displayTitle).font(.headline)
                                }
                            }
                            .buttonStyle(.plain)
                            .accessibilityIdentifier("wall-\(event.displayID)")
                        }
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(22)
        }
    }
}

private struct ReaderProfile: View {
    @State private var settingsOpen = false
    @Bindable var garage: Garage
    let configureSource: () -> Void

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 22) {
                HStack {
                    Text("我的").font(.largeTitle.bold()).accessibilityAddTraits(.isHeader)
                    Spacer()
                    AppearanceMenu(garage: garage)
                }
                Button { settingsOpen = true } label: {
                    HStack {
                        Label("设置", systemImage: "gearshape")
                        Spacer()
                        Image(systemName: "chevron.right").font(.footnote).foregroundStyle(.secondary)
                    }.frame(minHeight: 44).contentShape(.rect)
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("profile-settings")
                .sheet(isPresented: $settingsOpen) { ReaderSettings() }
                Text("车迷偏好").font(.title2.bold()).accessibilityAddTraits(.isHeader)
                Picker("支持的车队", selection: $garage.team) {
                    ForEach(TeamLivery.allCases.filter { $0 != .official }) { team in
                        Text(LocalizedStringKey(team.title)).tag(team.rawValue)
                    }
                }
                .pickerStyle(.menu)
                .accessibilityIdentifier("profile-team")
                Divider()
                LabeledContent("行程活动", value: String(garage.planned.count))
                LabeledContent("收藏海报", value: String(garage.collectedPosters?.count ?? 0))
                Button("配置数据来源", action: configureSource).accessibilityIdentifier("configure-source")
                Text(garage.key == "reader" ? "本机示例特辑 · 偏好与收藏保存在此设备上。" : "活动雷达 · 行程、收藏与到场记录保存在此设备上。")
                    .font(.footnote).foregroundStyle(.secondary)
            }
            .frame(maxWidth: 620, alignment: .leading)
            .frame(maxWidth: .infinity)
            .padding(22)
        }
    }
}
