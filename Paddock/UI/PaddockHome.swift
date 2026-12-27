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
    var loadedIndex = true
    var refreshDetail: (UUID) async -> Void = { _ in }
    var checkBooking: @MainActor (DropEvent) async -> BookingCheck = { _ in .unavailable }
    @Environment(\.modelContext) private var context
    @Namespace private var zoom
    @State private var tab = PaddockTab.discover
    @State private var selectedCity: WorldCity?
    @State private var path: [DropRoute] = []
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var discoverable: [DropEvent] {
        events.filter { $0.isSample || ($0.category != .raceWeekend && $0.activityCategory != "race_weekend") }
    }

    private var listedIDs: Set<UUID> { Set(events.map(\.id)) }

    private var library: [DropEvent] {
        let ids = Set(events.map(\.id))
        let existing = ids.union(savedEvents.map(\.id))
        let issued = (garage.attendance ?? []).compactMap(\.cardEvent).filter { !existing.contains($0.id) }
        return events + savedEvents.filter { !ids.contains($0.id) } + issued
    }

    private struct ReminderInputs: Equatable {
        let events: [DropEvent]
        let ids: [UUID]
        let loaded: Bool
    }

    private func openNotice() {
        guard let notice = RadarNotices.shared.pendingOpen,
              let event = notice.visibleEvent(in: events, currentReader: garage.key) else { return }
        tab = .discover
        selectedCity = nil
        path = [DropRoute(event, .notification)]
        RadarNotices.shared.consumed(notice)
    }

    // The diagnostic runner alternates the original and idle schedules on
    // the same simulator. There is no runtime switch in a device build.
    private var idleBeforeIndex: Bool {
        #if MUSE_INTEGRATION && PADDOCK_CLOUD_TEST && targetEnvironment(simulator)
        return !ArrivalClock.sample.hasPrefix("A")
        #else
        return true
        #endif
    }

    var body: some View {
        let visible = discoverable
        // Keep the original mini-bar as the return target even if a booking opens in detail.
        let pinned = path.first.flatMap { route in
            route.entrance == .mini ? events.first { $0.id == route.id } : nil
        }
        let countdowns = visible.filter { $0.lifecycle == .scheduled && $0.upcomingBookingTime != nil }
        NavigationStack(path: $path) {
            Group {
                switch tab {
                case .discover:
                    DiscoverView(events: visible, garage: garage, zoom: zoom, selectedCity: $selectedCity,
                                 configureSource: configureSource, loadedIndex: loadedIndex)
                case .wall:
                    PosterWall(events: library, garage: garage, zoom: zoom)
                case .profile:
                    ReaderProfile(garage: garage, configureSource: configureSource)
                case .schedule:
                    let planned = Set(garage.planned)
                    ScheduleIndex(events: library.filter { planned.contains($0.id) }, listedIDs: listedIDs,
                                  garage: garage, zoom: zoom, checkBooking: checkBooking)
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background {
                LiveryMist(accent: .gray, companion: .gray, showsMark: false,
                          waitingForIndex: idleBeforeIndex && !loadedIndex && visible.isEmpty)
            }
            .safeAreaInset(edge: .bottom, spacing: 0) {
                GlassEffectContainer(spacing: 6) {
                    VStack(spacing: 8) {
                        if !idleBeforeIndex || pinned != nil || !countdowns.isEmpty {
                            TimelineView(.periodic(from: .now, by: 1)) { tick in
                                if let event = pinned ?? DropEvent.next(in: countdowns, after: tick.date),
                                   let start = event.bookingStartTime {
                                    MiniDropBar(event: event, start: start, now: tick.date, zoom: zoom)
                                }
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
                    let current = event.isCurrent(in: listedIDs)
                    let detail = EventDestination(event: event, garage: garage, current: current, entrance: route.entrance,
                                                  checkBooking: checkBooking) {
                        guard path.last == route else { return }
                        path.removeLast()
                    }
                    Group { if reduceMotion || route.entrance == .notification {
                        detail
                    } else {
                        detail.navigationTransition(.zoom(sourceID: route, in: zoom))
                    } }.task(id: route.id) { if current && !event.isSample { await refreshDetail(route.id) } }
                }
            }
        }
        .modifier(PosterMotionScope())
        .onChange(of: RadarNotices.shared.pendingOpen, initial: true) { _, _ in openNotice() }
        .onChange(of: events) { _, _ in openNotice() }
        .onChange(of: library.map(\.id)) { _, ids in
            if let route = path.last, !ids.contains(route.id) { path.removeLast() }
        }
        .task(id: ReminderInputs(events: events, ids: garage.reminderIDs ?? [], loaded: loadedIndex)) {
            guard loadedIndex, let ids = garage.reminderIDs, !ids.isEmpty else { return }
            let pending = await UNUserNotificationCenter.current().pendingNotificationRequests()
            let listed = RadarSnapshot.latest(events)
            for id in ids {
                if Task.isCancelled { return }
                let request = pending.first { $0.identifier == LocalEventReminder.identifier(id, garage: garage) }
                guard let event = listed[id], event.scheduled, let request else {
                    LocalEventReminder.remove(id, garage: garage)
                    garage.reminderIDs?.removeAll { $0 == id }
                    try? context.save()
                    continue
                }
                if request.content.userInfo["revision"] as? Int != event.revision {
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
    let current: Bool
    let entrance: Entrance
    let checkBooking: @MainActor (DropEvent) async -> BookingCheck
    let close: () -> Void
    @State private var readingEvent = false

    var body: some View {
        if !readingEvent, entrance == .sampleKeepsake, event.isSample {
            KeepsakeInspector(event: event, record: nil, onClose: close) { readingEvent = true }
        } else if !readingEvent, entrance == .keepsake,
                  let record = garage.attendance?.first(where: { $0.eventID == event.id }) {
            KeepsakeInspector(event: record.cardEvent ?? event, record: record, onClose: close) { readingEvent = true }
        } else {
            DropDetailSheet(event: event, garage: garage, current: current, checkBooking: checkBooking, onClose: close)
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
    let listedIDs: Set<UUID>
    let garage: Garage
    let zoom: Namespace.ID
    let checkBooking: @MainActor (DropEvent) async -> BookingCheck

    private func section(_ event: DropEvent) -> Int {
        if !event.isCurrent(in: listedIDs) { return 2 }
        if event.lifecycle == .cancelled || event.hasFinished(at: .now) { return 2 }
        if event.lifecycle == .postponed || event.publishedOccurrence == nil { return 1 }
        if let occurrence = event.publishedOccurrence, occurrence.end < .now { return 2 }
        return 0
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 22) {
                Text("行程").font(.largeTitle.bold()).accessibilityAddTraits(.isHeader)
                if events.isEmpty {
                    ContentUnavailableView("还没有行程", systemImage: "calendar",
                                           description: Text("在活动详情中轻点「加入行程」。"))
                } else {
                    let baselines = garage.planBaselines
                    ForEach(0..<3, id: \.self) { index in
                        let rows = events.filter { section($0) == index }.sorted {
                            ($0.publishedOccurrence?.start ?? .distantFuture) < ($1.publishedOccurrence?.start ?? .distantFuture)
                        }
                        if !rows.isEmpty {
                            Text(LocalizedStringKey(["即将参加", "日期待定", "历史行程"][index])).font(.title2.bold())
                            ForEach(rows) { event in
                                let route = DropRoute(event, .schedule)
                                NavigationLink(value: route) {
                                    HStack(spacing: 12) {
                                        EventArtwork(event: event).frame(width: 56, height: 56).clipShape(.rect(cornerRadius: 8))
                                            .matchedTransitionSource(id: route, in: zoom)
                                        VStack(alignment: .leading, spacing: 4) {
                                            Text(event.displayTitle).font(.headline)
                                            if event.isSample { Text(verbatim: "SAMPLE").font(.caption2.bold()); BookingDateLabel(event: event) }
                                            else if !event.isCurrent(in: listedIDs) {
                                                Label("本地存档", systemImage: "archivebox").font(.caption)
                                            }
                                            else {
                                                Text(event.occurrenceText).font(.caption).timingType()
                                                Text(event.statusText + " · " + AppLanguage.text(event.bookingText)).font(.caption)
                                                if let original = baselines[event.id], original.differs(from: event) {
                                                    Label("行程信息有变，请核对参与方式", systemImage: "exclamationmark.circle").font(.footnote.bold())
                                                    if original.booking != event.bookingStatus {
                                                        Text(AppLanguage.text(DropEvent.bookingText(for: original.booking)) + " → " + AppLanguage.text(event.bookingText)).font(.caption)
                                                    }
                                                    if original.startDate != event.startDate || original.startsAt != event.startsAt || original.endDate != event.lastCivilDate || original.endsAt != event.endsAt {
                                                        Text("举办日期已更新").font(.caption)
                                                    }
                                                }
                                            }
                                        }
                                        Spacer()
                                        Image(systemName: "chevron.right").font(.caption)
                                    }
                                }.buttonStyle(.plain).accessibilityIdentifier("schedule-\(event.displayID)")
                                if event.isCurrent(in: listedIDs), let url = event.bookingURL {
                                    BookingButton(event: event, url: url, check: checkBooking)
                                        .font(.subheadline)
                                }
                            }
                        }
                    }
                }
            }.padding(22).frame(maxWidth: .infinity, alignment: .leading)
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
    @State private var bookmarks = false
    @State private var city = ""
    @State private var kind = ""
    @State private var archive: Archive?

    private enum Archive: String, Identifiable {
        case month, year
        var id: Self { self }
    }

    private var records: [AttendanceRecord] {
        (garage.attendance ?? []).filter { $0.cardEvent?.isSample == (garage.key == "reader") }
            .sorted { $0.attendedAt > $1.attendedAt }
    }
    private var columns: [GridItem] { Array(repeating: GridItem(.flexible(), spacing: 14, alignment: .topLeading), count: type.isAccessibilitySize ? 1 : 2) }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                Text("收藏墙").font(.largeTitle.bold()).accessibilityAddTraits(.isHeader)
                if garage.key == "reader" { Text(verbatim: "SAMPLE").font(.caption.bold()) }
                Picker("收藏", selection: $bookmarks) {
                    Text("参与纪念卡").tag(false)
                    Text("收藏活动").tag(true)
                }.pickerStyle(.segmented).accessibilityIdentifier("wall-section")
                if bookmarks {
                    let saved = Set(garage.collectedPosters ?? [])
                    if saved.isEmpty { Text("还没有收藏的活动").foregroundStyle(.secondary) }
                    LazyVGrid(columns: columns, spacing: 18) {
                        ForEach(events.filter { saved.contains($0.id) }) { event in
                            let route = DropRoute(event, .wall)
                            NavigationLink(value: route) {
                                VStack(alignment: .leading) {
                                    CoverArt(event: event).matchedTransitionSource(id: route, in: zoom)
                                    Text(event.displayTitle).font(.headline)
                                }
                            }.buttonStyle(.plain).accessibilityIdentifier("wall-\(event.displayID)")
                        }
                    }
                } else {
                    HStack {
                        Button("月度回顾") { archive = .month }.accessibilityIdentifier("monthly-recap")
                        Button("年度年鉴") { archive = .year }.accessibilityIdentifier("season-yearbook")
                    }.buttonStyle(.glass)
                    if records.isEmpty {
                        Text("在活动详情记录到场后，即可在这里查看专属纪念卡。").foregroundStyle(.secondary)
                    } else {
                        filters
                        let visible = records.filter { (city.isEmpty || $0.city == city) && (kind.isEmpty || $0.cardEvent?.typeTitle == kind) }
                        if visible.isEmpty { Text("当前筛选下没有纪念卡").foregroundStyle(.secondary) }
                        LazyVGrid(columns: columns, spacing: 18) {
                            ForEach(visible, id: \.eventID) { record in
                                if let event = record.cardEvent {
                                    let route = DropRoute(event, .keepsake)
                                    NavigationLink(value: route) {
                                        MemoryTile(record: record).matchedTransitionSource(id: route, in: zoom)
                                    }.buttonStyle(.plain)
                                        .accessibilityLabel("参与纪念卡，\(event.displayTitle)，\(event.displayLocation)，\(event.keepsakeDate(record: record))")
                                        .accessibilityIdentifier("keepsake-\(event.displayID)")
                                }
                            }
                        }
                    }
                    Divider()
                    Button("Card Studio") { studioOpen = true }.buttonStyle(.glass).accessibilityIdentifier("open-studio")
                    if garage.key == "reader" {
                        Button("预览示例纪念卡") { showsExamples.toggle() }.accessibilityIdentifier("sample-keepsake")
                        if showsExamples {
                            ForEach(events.filter(\.isSample)) { event in
                                let route = DropRoute(event, .sampleKeepsake)
                                NavigationLink(value: route) {
                                    Text(event.displayTitle).frame(minHeight: 44)
                                        .matchedTransitionSource(id: route, in: zoom)
                                }.accessibilityIdentifier("sample-\(event.displayID)")
                            }
                        }
                    }
                }
            }.padding(22).frame(maxWidth: .infinity, alignment: .leading)
        }
        .sheet(isPresented: $studioOpen) { StudioGallery(garage: garage) }
        .fullScreenCover(item: $archive) { MemoryArchive(garage: garage, annual: $0 == .year) }
    }

    private var filters: some View {
        HStack {
            Picker("城市", selection: $city) {
                Text("全球").tag("")
                ForEach(Set(records.compactMap(\.city)).sorted(), id: \.self) { Text($0).tag($0) }
            }
            Picker("活动类型", selection: $kind) {
                Text("全部类型").tag("")
                ForEach(Set(records.compactMap { $0.cardEvent?.typeTitle }).sorted(), id: \.self) {
                    Text(LocalizedStringKey($0)).tag($0)
                }
            }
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
                TextField("车迷昵称", text: Binding(get: { garage.displayName ?? "" }, set: { garage.displayName = $0 }))
                    .textFieldStyle(.roundedBorder)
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
                LabeledContent("参与纪念卡", value: String(garage.attendance?.count ?? 0))
                LabeledContent("收藏活动", value: String(garage.collectedPosters?.count ?? 0))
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
