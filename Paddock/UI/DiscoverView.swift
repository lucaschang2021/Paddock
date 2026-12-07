import SwiftUI

enum Entrance: String, Hashable {
    case feature, grid, mini, schedule, wall, keepsake, sampleKeepsake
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
    var configureSource: () -> Void = {}
    @State private var selectedKind = ""
    @State private var selectedPlace = ""
    @State private var featuredID: UUID?
    @Environment(\.dynamicTypeSize) private var type

    private var filtered: [DropEvent] {
        events.filter { (selectedKind.isEmpty || $0.category.rawValue == selectedKind) &&
            (selectedPlace.isEmpty || $0.location == selectedPlace) }
    }
    private var features: [DropEvent] { Array(filtered.prefix(2)) }
    private var places: [String] { Set(events.map(\.location).filter { !$0.isEmpty }).sorted() }

    var body: some View {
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

                if garage.key != "reader" || !selectedPlace.isEmpty {
                    VStack(alignment: .leading, spacing: 8) {
                        if garage.key != "reader" { kindFilter }
                        if !selectedPlace.isEmpty {
                            Label(selectedPlace, systemImage: "mappin").font(.subheadline.weight(.medium))
                        }
                    }.padding(.horizontal, 22)
                }
                if filtered.isEmpty {
                    ContentUnavailableView {
                        Label(events.isEmpty ? "暂无活动" : "没有符合条件的活动", systemImage: "flag.checkered")
                    } actions: {
                        if events.isEmpty { Button("配置数据来源", action: configureSource) }
                        else { Button("清除筛选") { selectedKind = ""; selectedPlace = "" } }
                    }
                } else {
                VStack(alignment: .leading, spacing: 12) {
                    HStack {
                        Text("本期精选").font(.title2.bold()).accessibilityAddTraits(.isHeader)
                        Spacer()
                        if let index = features.firstIndex(where: { $0.id == featuredID }) {
                            pageNumber(index + 1)
                        } else if !features.isEmpty {
                            pageNumber(1)
                        }
                    }
                    .padding(.horizontal, 22)
                    ScrollView(.horizontal) {
                        LazyHStack(alignment: .top, spacing: 12) {
                            ForEach(features) { event in
                                let route = DropRoute(event, .feature)
                                NavigationLink(value: route) {
                                    VStack(alignment: .leading, spacing: 8) {
                                        CoverArt(event: event, feature: true)
                                            .matchedTransitionSource(id: route, in: zoom)
                                        Text(event.title).font(.title3.bold())
                                        Label(event.location.isEmpty ? "地点待公布" : event.location, systemImage: "mappin").font(.subheadline).foregroundStyle(.secondary)
                                        if !event.isSample { eventFacts(event) }
                                    }
                                    .frame(maxWidth: .infinity, alignment: .leading)
                                }
                                .buttonStyle(.plain)
                                .containerRelativeFrame(.horizontal) { width, _ in min(width * 0.94, 510) }
                                .accessibilityIdentifier("feature-\(event.displayID)")
                                .id(event.id)
                            }
                        }
                        .scrollTargetLayout()
                    }
                    .contentMargins(.horizontal, 22, for: .scrollContent)
                    .scrollIndicators(.hidden)
                    .scrollTargetBehavior(.viewAligned)
                    .scrollPosition(id: $featuredID)
                }

                Divider().padding(.horizontal, 22)
                VStack(alignment: .leading, spacing: 14) {
                    HStack(alignment: .firstTextBaseline) {
                        Text("活动目录").font(.title2.bold()).accessibilityAddTraits(.isHeader)
                        Spacer()
                        Text("\(filtered.count) 项").font(.caption).timingType().foregroundStyle(.secondary)
                    }
                    LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 14), count: type.isAccessibilitySize ? 1 : 2),
                              alignment: .leading, spacing: 20) {
                        ForEach(filtered) { event in
                            let route = DropRoute(event, .grid)
                            NavigationLink(value: route) {
                                VStack(alignment: .leading, spacing: 6) {
                                    CoverArt(event: event)
                                        .matchedTransitionSource(id: route, in: zoom)
                                    Text(event.category.title).font(.caption).foregroundStyle(.secondary)
                                    Text(event.title).font(.subheadline.weight(.semibold))
                                        .fixedSize(horizontal: false, vertical: true)
                                    if !event.isSample {
                                        Text(event.location.isEmpty ? "地点待公布" : event.location).font(.caption)
                                        eventFacts(event)
                                    }
                                }
                                .frame(maxWidth: .infinity, alignment: .leading)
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
        .onChange(of: places) {
            if !selectedPlace.isEmpty && !places.contains(selectedPlace) { selectedPlace = "" }
        }
    }

    private var brandMark: some View {
        HStack(spacing: 10) {
            Image("f1-mark").resizable().renderingMode(.template).scaledToFit()
                .frame(width: 52).foregroundStyle(Color.paddockRed).accessibilityHidden(true)
            Text("PADDOCK").font(.caption.weight(.heavy)).fontDesign(.monospaced).tracking(2.1)
        }
    }

    private var editionLabel: some View {
        Text(garage.key == "reader" ? "示例特辑" : "活动雷达").font(.caption).foregroundStyle(.secondary)
    }

    private var locationMenu: some View {
        GlassEffectContainer {
            Menu {
                Picker("活动地点", selection: $selectedPlace) {
                    Text("全部地点").tag("")
                    ForEach(places, id: \.self) { Text($0).tag($0) }
                }.pickerStyle(.inline)
            } label: {
                Image(systemName: selectedPlace.isEmpty ? "mappin.and.ellipse" : "mappin.circle.fill")
                    .font(.title3.weight(.semibold)).foregroundStyle(.primary)
                    .frame(width: 48, height: 48)
                    .glassEffect(.regular.interactive(), in: .circle)
            }
            .buttonStyle(.plain)
            .accessibilityLabel("活动地点")
            .accessibilityValue(selectedPlace.isEmpty ? "全部地点" : selectedPlace)
            .accessibilityIdentifier("filter-location")
        }
    }

    private var kindFilter: some View {
        Picker("活动类型", selection: $selectedKind) {
            Text("全部类型").tag("")
            ForEach(Array(Set(events.map { $0.category.rawValue })).sorted(), id: \.self) { kind in
                Text(events.first { $0.category.rawValue == kind }?.category.title ?? kind).tag(kind)
            }
        }.accessibilityIdentifier("filter-kind")
    }

    private func eventFacts(_ event: DropEvent) -> some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(event.occurrenceText).timingType()
            Text("\(event.statusText) · 主办方待公布")
            Text(event.scheduled && event.bookingURL != nil ? "提供预约入口" : "暂无预约入口")
        }.font(.caption).foregroundStyle(.secondary)
    }

    private func pageNumber(_ number: Int) -> some View {
        Text(verbatim: String(format: "%02d / %02d", number, features.count))
            .font(.caption.weight(.medium)).timingType().foregroundStyle(.secondary)
            .accessibilityLabel("精选第 \(number) 项，共 \(features.count) 项")
    }
}
