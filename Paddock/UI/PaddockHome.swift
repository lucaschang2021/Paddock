import SwiftUI

enum PaddockTab: String, CaseIterable, Identifiable {
    case discover, agent, schedule
    var id: Self { self }

    var title: String {
        switch self {
        case .discover: "围场"
        case .agent: "助手"
        case .schedule: "行程"
        }
    }

    var symbol: String {
        switch self {
        case .discover: "square.grid.2x2"
        case .agent: "bubble.left"
        case .schedule: "calendar"
        }
    }
}

struct PaddockHome: View {
    let events: [DropEvent]
    let garage: Garage
    @Namespace private var zoom
    @State private var tab = PaddockTab.discover
    @State private var path: [DropRoute] = []
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var team: TeamLivery { TeamLivery(rawValue: garage.team) ?? .mercedes }

    var body: some View {
        NavigationStack(path: $path) {
            Group {
                switch tab {
                case .discover:
                    DiscoverView(events: events, garage: garage, zoom: zoom)
                case .agent:
                    ContentUnavailableView("围场助手", systemImage: "bubble.left", description:
                        Text("对话与海报解析将在后续版本开放。"))
                case .schedule:
                    ScheduleIndex(events: events.filter { garage.planned.contains($0.id) }, zoom: zoom)
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background { LiveryMist(accent: Color(paddockHex: team.hex)) }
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
                if let event = events.first(where: { $0.id == route.id }) {
                    let detail = DropDetailSheet(event: event, garage: garage) {
                        guard path.last == route else { return }
                        path.removeLast()
                    }
                    if reduceMotion {
                        detail
                    } else {
                        detail.navigationTransition(.zoom(sourceID: route, in: zoom))
                    }
                }
            }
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
                Image(event.posterName).resizable().scaledToFill()
                    .frame(width: 42, height: 42).clipShape(.rect(cornerRadius: 9))
                    .accessibilityHidden(true)
                let layout = type.isAccessibilitySize ? AnyLayout(VStackLayout(alignment: .leading, spacing: 2)) :
                    AnyLayout(HStackLayout(spacing: 8))
                layout {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("即将放号").font(.caption2.weight(.semibold)).foregroundStyle(.secondary)
                        Text(event.title).font(.subheadline.weight(.semibold)).lineLimit(1)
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
        .accessibilityLabel("\(event.title)，即将放号")
        .accessibilityValue(DropClock(until: start, from: now).digits)
        .accessibilityHint("打开活动详情")
        .accessibilityIdentifier("global-mini-drop")
    }
}

private struct FloatingTabs: View {
    @Binding var selection: PaddockTab
    @Environment(\.dynamicTypeSize) private var type

    var body: some View {
        HStack(spacing: 0) {
            ForEach(PaddockTab.allCases) { item in
                Button {
                    selection = item
                } label: {
                    HStack(spacing: 6) {
                        Image(systemName: item.symbol)
                            .symbolVariant(selection == item ? .fill : .none)
                        if !type.isAccessibilitySize {
                            Text(item.title).font(.footnote.weight(selection == item ? .bold : .regular))
                        }
                    }
                    .foregroundStyle(selection == item ? Color.primary : Color.secondary)
                    .frame(maxWidth: .infinity, minHeight: 44)
                    .contentShape(.rect)
                }
                .buttonStyle(.plain)
                .accessibilityLabel(item.title)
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
                    ForEach(events.sorted { ($0.bookingStartTime ?? .distantFuture) < ($1.bookingStartTime ?? .distantFuture) }) { event in
                        let route = DropRoute(event, .schedule)
                        NavigationLink(value: route) {
                            HStack(spacing: 12) {
                                Image(event.posterName).resizable().scaledToFill()
                                    .frame(width: 56, height: 56).clipShape(.rect(cornerRadius: 8))
                                    .matchedTransitionSource(id: route, in: zoom)
                                VStack(alignment: .leading, spacing: 4) {
                                    Text(event.title).font(.headline)
                                    BookingDateLabel(event: event).font(.caption).foregroundStyle(.secondary)
                                }
                                Spacer()
                                Image(systemName: "chevron.right").font(.footnote).foregroundStyle(.secondary)
                            }
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("schedule-\(event.posterName)")
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(22)
        }
    }
}
