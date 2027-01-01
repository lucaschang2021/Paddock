import SwiftUI

enum Entrance: String, Hashable {
    case feature, grid, mini, schedule, wall, keepsake, sampleKeepsake, notification
}

struct DropRoute: Hashable {
    let id: UUID
    let entrance: Entrance

    init(_ event: DropEvent, _ entrance: Entrance) {
        self.id = event.id
        self.entrance = entrance
    }
}

struct DiscoverView: View {
    let events: [DropEvent]
    let garage: Garage
    let zoom: Namespace.ID
    @Binding var selectedCity: WorldCity?
    var configureSource: () -> Void = {}
    var loadedIndex = true
    @State private var selectedKind = ""
    @State private var choosingCity = false
    @State private var featuredID: UUID?
    @State private var addition: UUID?
    @State private var browsing = false
    @Environment(\.accessibilityVoiceOverEnabled) private var voiceOver
    @Environment(\.dynamicTypeSize) private var type

    private var filtered: [DropEvent] {
        events.filter { (selectedKind.isEmpty || $0.typeTitle == selectedKind) &&
            (selectedCity?.matches(location: $0.location) ?? true) }
    }
    var body: some View {
        let filtered = self.filtered
        let features = DiscoverHighlights.picks(filtered, first: addition)
        #if MUSE_INTEGRATION && targetEnvironment(simulator)
        let _ = features.isEmpty ? () : ArrivalClock.mark("FEATURE_LAYOUT")
        #endif
        let showingAddition = addition != nil && featuredID == addition && features.first?.id == addition
        ScrollView {
            VStack(alignment: .leading, spacing: 25) {
                HStack(alignment: .center) {
                    VStack(alignment: .leading, spacing: 5) {
                        ViewThatFits(in: .horizontal) {
                            HStack(spacing: 10) {
                                brandMark
                                editionLabel
                            }.fixedSize(horizontal: true, vertical: false)
                            VStack(alignment: .leading, spacing: 4) {
                                brandMark
                                editionLabel
                            }
                        }
                        Text("发现").font(.largeTitle.bold()).accessibilityAddTraits(.isHeader)
                    }
                    Spacer()
                    HStack(spacing: 8) {
                        locationMenu
                        AppearanceMenu(garage: garage)
                    }.fixedSize()
                }
                .padding(.horizontal, 22)

                if garage.key != "reader" || selectedCity != nil {
                    VStack(alignment: .leading, spacing: 8) {
                        if garage.key != "reader" { kindFilter }
                        if let selectedCity {
                            Label(selectedCity.displayLabel, systemImage: "mappin").font(.subheadline.weight(.medium))
                        }
                    }.padding(.horizontal, 22)
                }
                if filtered.isEmpty && loadedIndex {
                    ContentUnavailableView {
                        if let selectedCity {
                            Label("\(selectedCity.displayName)暂无符合条件的活动", systemImage: "mappin.and.ellipse")
                        } else {
                            Label(events.isEmpty ? "暂无活动" : "没有符合条件的活动", systemImage: "flag.checkered")
                        }
                    } actions: {
                        if selectedCity != nil { Button("选择其他城市") { choosingCity = true } }
                        if selectedCity != nil || !selectedKind.isEmpty {
                            Button("清除筛选") { selectedKind = ""; selectedCity = nil }
                        } else if events.isEmpty { Button("配置数据来源", action: configureSource) }
                    }.accessibilityIdentifier("discover-empty")
                } else if !filtered.isEmpty {
                VStack(alignment: .leading, spacing: 12) {
                    HStack {
                        Text(LocalizedStringKey(showingAddition ? "新收录" : "本期精选"))
                            .font(.title2.bold()).accessibilityAddTraits(.isHeader)
                        Spacer()
                        if let index = features.firstIndex(where: { $0.id == featuredID }) {
                            pageNumber(index + 1, count: features.count)
                        } else if !features.isEmpty {
                            pageNumber(1, count: features.count)
                        }
                    }
                    .padding(.horizontal, 22)
                    ScrollView(.horizontal) {
                        LazyHStack(alignment: .top, spacing: 12) {
                            ForEach(features) { event in
                                let route = DropRoute(event, .feature)
                                NavigationLink(value: route) {
                                    VStack(alignment: .leading, spacing: 8) {
                                        Group {
                                            if event.canPreviewSlab, event.remotePosterURL == nil {
                                                StudioFace(print: StudioPrint(event: event, record: nil))
                                                    .accessibilityHidden(true)
                                            } else {
                                                CoverArt(event: event, feature: true)
                                            }
                                        }
                                        .matchedTransitionSource(id: route, in: zoom)
                                        Text(event.displayTitle).font(.title3.bold())
                                        Label(event.location.isEmpty ? AppLanguage.text("地点待公布") : event.displayLocation, systemImage: "mappin").font(.subheadline).foregroundStyle(.secondary)
                                        if !event.isSample { eventFacts(event) }
                                    }
                                    .frame(maxWidth: .infinity, alignment: .leading)
                                    // Preserve a single tap target when a revised activity
                                    // changes from a slab to the fallback poster.
                                    .contentShape(.interaction, Rectangle())
                                }
                                .buttonStyle(.plain)
                                .containerRelativeFrame(.horizontal) { width, _ in
                                    min(features.count == 1 ? width : width * 0.94, 510)
                                }
                                .accessibilityIdentifier("feature-\(event.displayID)")
                                #if MUSE_INTEGRATION && targetEnvironment(simulator)
                                .onAppear { ArrivalClock.mark("FEATURE") }
                                .onChange(of: event.revision, initial: true) { _, revision in
                                    ArrivalClock.mark("FEATURE_\(features.count)_\(revision ?? 0)")
                                }
                                #endif
                                .id(event.id)
                            }
                        }
                        .scrollTargetLayout()
                    }
                    .contentMargins(.horizontal, 22, for: .scrollContent)
                    .scrollIndicators(.hidden)
                    .scrollTargetBehavior(.viewAligned)
                    .scrollPosition(id: $featuredID)
                    .onScrollPhaseChange { _, phase in browsing = phase != .idle }
                }

                Divider().padding(.horizontal, 22)
                VStack(alignment: .leading, spacing: 14) {
                    HStack(alignment: .firstTextBaseline) {
                        Text("活动目录").font(.title2.bold()).accessibilityAddTraits(.isHeader)
                        Spacer()
                        Text("\(filtered.count) 项").font(.caption).timingType().foregroundStyle(.secondary)
                    }
                    LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 14, alignment: .topLeading), count: type.isAccessibilitySize ? 1 : 2),
                              alignment: .leading, spacing: 20) {
                        ForEach(filtered) { event in
                            let route = DropRoute(event, .grid)
                            NavigationLink(value: route) {
                                VStack(alignment: .leading, spacing: 6) {
                                    CoverArt(event: event)
                                        .matchedTransitionSource(id: route, in: zoom)
                                    Text(LocalizedStringKey(event.typeTitle)).font(.caption).foregroundStyle(.secondary)
                                    Text(event.displayTitle).font(.subheadline.weight(.semibold))
                                        .fixedSize(horizontal: false, vertical: true)
                                    if !event.isSample {
                                        Text(event.location.isEmpty ? AppLanguage.text("地点待公布") : event.displayLocation).font(.caption)
                                        eventFacts(event)
                                    }
                                }
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .contentShape(.interaction, Rectangle())
                            }
                            .buttonStyle(.plain)
                            .accessibilityIdentifier("grid-\(event.displayID)")
                        }
                    }
                }
                .padding(.horizontal, 22)
                }
            }
            .padding(.top, 12)
            .padding(.bottom, 20)
        }
        .clipped()
        .onChange(of: events) { previous, _ in
            if let addition, !filtered.contains(where: { $0.id == addition && $0.lifecycle == .scheduled }) {
                self.addition = nil
            }
            guard loadedIndex, garage.key != "reader",
                  let id = DiscoverHighlights.added(previous: previous, visible: filtered, selected: featuredID,
                                                    current: addition, browsing: browsing || choosingCity || voiceOver,
                                                    at: DropEvent.displayDate) else { return }
            addition = id
            featuredID = id
        }
        .onChange(of: selectedCity?.id) { addition = nil }
        .onChange(of: selectedKind) { addition = nil }
        .onChange(of: garage.key) { addition = nil }
        .sheet(isPresented: $choosingCity) { CityPicker(selection: $selectedCity) }
    }

    private var brandMark: some View {
        HStack(spacing: 10) {
            Image("paddock-mark").resizable().renderingMode(.template).scaledToFit()
                .frame(width: 24).foregroundStyle(.primary).accessibilityHidden(true)
            Text("PADDOCK").font(.caption.weight(.heavy)).fontDesign(.monospaced).tracking(2.1)
        }
    }

    private var editionLabel: some View {
        Text(garage.key == "reader" ? "示例特辑" : "活动雷达").font(.caption).foregroundStyle(.secondary)
    }

    private var locationMenu: some View {
        GlassEffectContainer {
            Button {
                choosingCity = true
            } label: {
                Image(systemName: selectedCity == nil ? "mappin.and.ellipse" : "mappin.circle.fill")
                    .font(.title3.weight(.semibold)).foregroundStyle(.primary)
                    .frame(width: 48, height: 48)
                    .glassEffect(.regular.interactive(), in: .circle)
            }
            .buttonStyle(.plain)
            .accessibilityLabel("选择国家与城市")
            .accessibilityValue(selectedCity?.displayLabel ?? AppLanguage.text("全球"))
            .accessibilityIdentifier("filter-location")
        }
    }

    private var kindFilter: some View {
        Picker("活动类型", selection: $selectedKind) {
            Text("全部类型").tag("")
            ForEach(Array(Set(events.map(\.typeTitle))).sorted(), id: \.self) { kind in
                Text(LocalizedStringKey(kind)).tag(kind)
            }
        }
        .tint(.primary)
        .accessibilityIdentifier("filter-kind")
    }

    private func eventFacts(_ event: DropEvent) -> some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(event.occurrenceText).timingType().fontWeight(.medium).foregroundStyle(.primary)
                .accessibilityLabel("举办时间，\(event.occurrenceText)")
            Text("\(event.statusText) · \(event.organizer ?? AppLanguage.text("主办方待公布"))")
            Text(LocalizedStringKey(event.bookingText)).fontWeight(.semibold).foregroundStyle(.primary)
            if let hint = event.timingHint { Text(hint) }
            if event.bookingURL != nil {
                Label("提供预约入口", systemImage: "arrow.up.right.square")
            } else if event.acceptsEntry, !event.bookingChannel.isEmpty, DropEvent.webURL(event.bookingChannel) == nil {
                Text(event.displayBookingChannel)
            } else if let note = event.verifiedParticipationNote {
                Text(verbatim: note).lineLimit(type.isAccessibilitySize ? nil : 3)
            } else if event.acceptsEntry, event.bookingStatus == nil || event.bookingStatus == "unknown" {
                Text("参与方式待公布")
            }
        }.font(.caption).foregroundStyle(.secondary)
    }

    private func pageNumber(_ number: Int, count: Int) -> some View {
        Text(verbatim: String(format: "%02d / %02d", number, count))
            .font(.caption.weight(.medium)).timingType().foregroundStyle(.secondary)
            .accessibilityLabel("精选第 \(number) 项，共 \(count) 项")
    }
}
