import SwiftUI

enum Entrance: String, Hashable {
    case feature, grid, mini, schedule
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
    @State private var featuredID: UUID?

    private var features: [DropEvent] { Array(events.prefix(2)) }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 25) {
                HStack(alignment: .center) {
                    VStack(alignment: .leading, spacing: 5) {
                        Text("PADDOCK").font(.caption.weight(.heavy)).fontDesign(.monospaced)
                            .tracking(2.1).padding(.leading, 70)
                        Text("围场").font(.largeTitle.bold()).accessibilityAddTraits(.isHeader)
                    }
                    Spacer()
                    AppearanceMenu(garage: garage)
                }
                .padding(.horizontal, 22)

                VStack(alignment: .leading, spacing: 12) {
                    HStack {
                        Text("本期精选").font(.headline).accessibilityAddTraits(.isHeader)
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
                                        Text(event.location).font(.subheadline).foregroundStyle(.secondary)
                                    }
                                    .frame(maxWidth: .infinity, alignment: .leading)
                                }
                                .buttonStyle(.plain)
                                .containerRelativeFrame(.horizontal) { width, _ in min(width * 0.94, 510) }
                                .accessibilityIdentifier("feature-\(event.posterName)")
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

                VStack(alignment: .leading, spacing: 14) {
                    HStack(alignment: .firstTextBaseline) {
                        Text("活动目录").font(.title2.bold()).accessibilityAddTraits(.isHeader)
                        Spacer()
                        Text("示例特辑").font(.caption).foregroundStyle(.secondary)
                    }
                    LazyVGrid(columns: [GridItem(.flexible(), spacing: 14), GridItem(.flexible())],
                              alignment: .leading, spacing: 20) {
                        ForEach(events) { event in
                            let route = DropRoute(event, .grid)
                            NavigationLink(value: route) {
                                VStack(alignment: .leading, spacing: 6) {
                                    CoverArt(event: event)
                                        .matchedTransitionSource(id: route, in: zoom)
                                    Text(event.category.title).font(.caption).foregroundStyle(.secondary)
                                    Text(event.title).font(.subheadline.weight(.semibold))
                                        .fixedSize(horizontal: false, vertical: true)
                                }
                                .frame(maxWidth: .infinity, alignment: .leading)
                            }
                            .buttonStyle(.plain)
                            .accessibilityIdentifier("grid-\(event.posterName)")
                        }
                    }
                }
                .padding(.horizontal, 22)
            }
            .padding(.top, 12)
            .padding(.bottom, 20)
        }
    }

    private func pageNumber(_ number: Int) -> some View {
        Text(verbatim: String(format: "%02d / %02d", number, features.count))
            .font(.caption.weight(.medium)).timingType().foregroundStyle(.secondary)
            .accessibilityLabel("精选第 \(number) 项，共 \(features.count) 项")
    }
}
