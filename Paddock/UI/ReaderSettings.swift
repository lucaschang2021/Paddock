import SwiftUI

enum AppLanguage: String, CaseIterable {
    case system, simplified = "zh-Hans", traditional = "zh-Hant", english = "en"

    static let preferenceKey = "paddock.reader.language"

    var name: String {
        switch self {
        case .system: Self.text("跟随系统")
        case .simplified: "简体中文"
        case .traditional: "繁體中文"
        case .english: "English"
        }
    }

    static var selected: Self {
        Self(rawValue: UserDefaults.standard.string(forKey: preferenceKey) ?? "") ?? .system
    }

    var localization: String {
        if self != .system { return rawValue }
        return Bundle.preferredLocalizations(from: ["zh-Hans", "zh-Hant", "en"],
            forPreferences: Locale.preferredLanguages).first ?? "zh-Hans"
    }

    var locale: Locale {
        var parts = Locale.Components(identifier: localization)
        parts.region = Locale.autoupdatingCurrent.region
        return Locale(components: parts)
    }

    // Dynamic messages and system notifications don't receive SwiftUI's locale environment.
    static func text(_ key: String) -> String {
        selected.localized(key)
    }

    func localized(_ key: String) -> String {
        guard let url = Bundle.main.url(forResource: localization, withExtension: "lproj"),
              let bundle = Bundle(url: url) else { return key }
        return bundle.localizedString(forKey: key, value: key, table: nil)
    }

    static func format(_ key: String, _ arguments: CVarArg...) -> String {
        String(format: text(key), locale: selected.locale, arguments: arguments)
    }
}

extension DropEvent {
    // Only the bundled edition has Paddock-authored translations.
    var displayTitle: String { isSample ? AppLanguage.text(title) : title }
    var displayLocation: String { isSample ? AppLanguage.text(location) : location }
    var displaySummary: String { isSample ? AppLanguage.text(summary) : summary }
    var displayBookingChannel: String { isSample ? AppLanguage.text(bookingChannel) : bookingChannel }
}

struct ReaderSettings: View {
    @Environment(\.dismiss) private var dismiss
    @AppStorage(AppLanguage.preferenceKey) private var language = AppLanguage.system
    var body: some View {
        NavigationStack {
            List {
                NavigationLink {
                    ReaderLanguageSettings()
                } label: {
                    HStack {
                        Label { Text(verbatim: language.localized("语言")) } icon: { Image(systemName: "globe") }
                        Spacer()
                        Text(verbatim: language.name).foregroundStyle(.secondary)
                    }
                }.accessibilityIdentifier("settings-language")
                NavigationLink {
                    RadarNotificationSettings()
                } label: {
                    Label("活动提醒", systemImage: "bell.badge")
                }.accessibilityIdentifier("settings-activity-alerts")
            }
            .navigationTitle(Text(verbatim: language.localized("设置")))
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("完成") { dismiss() }.accessibilityIdentifier("close-settings")
                }
            }
        }
    }
}

private struct ReaderLanguageSettings: View {
    @AppStorage(AppLanguage.preferenceKey) private var language = AppLanguage.system

    var body: some View {
        List(AppLanguage.allCases, id: \.self) { option in
            Button {
                language = option
            } label: {
                HStack {
                    Text(verbatim: option.name)
                    Spacer()
                    if option == language {
                        Image(systemName: "checkmark").foregroundStyle(.tint)
                    }
                }.contentShape(.rect)
            }
            .buttonStyle(.plain)
            .accessibilityAddTraits(option == language ? .isSelected : [])
            .accessibilityIdentifier("language-" + option.rawValue)
        }
        .navigationTitle(Text(verbatim: language.localized("语言")))
        .navigationBarTitleDisplayMode(.inline)
    }
}
