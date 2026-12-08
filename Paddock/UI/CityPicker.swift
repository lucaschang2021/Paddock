import SwiftUI

extension CityCountry {
    var displayName: String {
        AppLanguage.selected.locale.localizedString(forRegionCode: id) ?? english
    }
}

extension WorldCity {
    var displayName: String {
        switch AppLanguage.selected.localization {
        case "en": return english.isEmpty ? local : english
        case "zh-Hant": return name.applyingTransform(StringTransform("Hans-Hant"), reverse: false) ?? name
        default: return name
        }
    }

    var displayLabel: String { country.displayName + " · " + displayName }
}

struct CityPicker: View {
    @Binding var selection: WorldCity?
    @Environment(\.dismiss) private var dismiss
    @State private var search = ""

    var body: some View {
        NavigationStack {
            List {
                Button {
                    selection = nil
                    dismiss()
                } label: {
                    HStack {
                        Label("全球", systemImage: "globe")
                        Spacer()
                        if selection == nil { Image(systemName: "checkmark") }
                    }
                }.accessibilityIdentifier("all-cities")

                switch CityDirectory.countries {
                case .success(let countries):
                    let matches = countries.filter { country in
                        search.isEmpty || [country.displayName, country.name, country.english, country.id, country.iso3]
                            .contains { $0.localizedStandardContains(search) }
                    }
                    Section("国家或地区") {
                        ForEach(matches) { country in
                            NavigationLink {
                                CountryCityList(country: country, selectedID: selection?.id) { city in
                                    selection = city
                                    dismiss()
                                }
                            } label: {
                                HStack {
                                    Text(country.displayName)
                                    Spacer()
                                    if selection?.country.id == country.id { Image(systemName: "checkmark") }
                                }
                            }.accessibilityIdentifier("country-" + country.id)
                        }
                        if matches.isEmpty { ContentUnavailableView.search(text: search) }
                    }
                case .failure:
                    Text("无法读取国家与城市目录")
                }
                Section {
                    Link("地名数据 · GeoNames", destination: URL(string: "https://www.geonames.org/")!)
                } footer: {
                    Text("离线节选与整理，采用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 许可。")
                }
            }
            .navigationTitle("选择国家或地区")
            .searchable(text: $search, placement: .navigationBarDrawer(displayMode: .always), prompt: "搜索国家或地区")
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("取消") { dismiss() } }
            }
        }
    }
}

private struct CountryCityList: View {
    let country: CityCountry
    let selectedID: Int?
    let select: (WorldCity) -> Void
    @State private var cities: [WorldCity] = []
    @State private var loading = true
    @State private var failed = false
    @State private var search = ""
    @State private var limit = 100

    private var matches: [WorldCity] {
        guard !search.isEmpty else { return cities }
        let term = search.applyingTransform(StringTransform("Hant-Hans"), reverse: false) ?? search
        return cities.filter { city in
            [city.chinese, city.local, city.english].contains { $0.localizedStandardContains(search) || $0.localizedStandardContains(term) }
        }
    }

    var body: some View {
        let results = matches
        return List {
            Section("城市") {
                ForEach(results.prefix(limit)) { city in
                    Button {
                        select(city)
                    } label: {
                        HStack {
                            VStack(alignment: .leading, spacing: 3) {
                                Text(city.displayName).foregroundStyle(.primary)
                                let detail = [city.english == city.displayName ? "" : city.english, city.subdivision]
                                    .filter { !$0.isEmpty }.joined(separator: " · ")
                                if !detail.isEmpty { Text(detail).font(.caption).foregroundStyle(.secondary) }
                            }
                            Spacer()
                            if selectedID == city.id { Image(systemName: "checkmark") }
                        }
                    }.accessibilityIdentifier("city-\(city.id)")
                }
                if results.count > limit { Button("显示更多城市") { limit += 100 } }
            }
        }
        .overlay {
            if loading { ProgressView() }
            else if failed { ContentUnavailableView("无法读取城市目录", systemImage: "exclamationmark.circle") }
            else if cities.isEmpty { ContentUnavailableView("该地区暂无收录城市", systemImage: "globe") }
            else if results.isEmpty { ContentUnavailableView.search(text: search) }
        }
        .navigationTitle(country.displayName)
        .searchable(text: $search, placement: .navigationBarDrawer(displayMode: .always), prompt: "搜索城市")
        .onChange(of: search) { limit = 100 }
        .task(id: country.id) {
            do {
                cities = try await Task.detached(priority: .userInitiated) { [country] in
                    try CityDirectory.cities(in: country)
                }.value
            } catch { failed = true }
            loading = false
        }
    }
}
