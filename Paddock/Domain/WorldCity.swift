import Foundation
import SQLite3

struct CityCountry: Identifiable, Sendable {
    let id: String
    let iso3: String
    let english: String
    let name: String
}

struct WorldCity: Identifiable, Sendable {
    let id: Int
    let country: CityCountry
    let local: String
    let english: String
    let chinese: String
    let subdivision: String
    let countryMask: Int
    let globalMask: Int

    var name: String { chinese.isEmpty ? local : chinese }
    var label: String { country.name + " · " + name }

    func matches(location: String) -> Bool {
        let separators = CharacterSet(charactersIn: ",，·•/;；\n")
        let parts = location.components(separatedBy: separators).map(CityDirectory.key).filter { !$0.isEmpty }
        guard !parts.contains(where: { ["线上", "在线", "online", "virtual"].contains($0) }) else { return false }
        let countries = Set(parts.compactMap { CityDirectory.countryCodes[$0] })
        guard countries.isEmpty || countries == Set([country.id]) else { return false }
        let mask = countries.isEmpty ? globalMask : countryMask
        let names = [local, english, chinese].enumerated().compactMap { index, name in
            !name.isEmpty && mask & (1 << index) != 0 ? CityDirectory.cityKey(name) : nil
        }
        return parts.contains { names.contains(CityDirectory.cityKey($0)) }
    }
}

enum CityDirectory {
    private enum ReadError: Error { case unavailable }

    static func key(_ text: String) -> String {
        text.trimmingCharacters(in: .whitespacesAndNewlines)
            .folding(options: [.diacriticInsensitive, .widthInsensitive], locale: Locale(identifier: "en_US_POSIX"))
            .lowercased()
    }

    static func cityKey(_ name: String) -> String {
        var value = key(name)
        if value.hasSuffix("市中心") { value.removeLast(3) }
        else if value.count > 2 && value.hasSuffix("市") { value.removeLast() }
        return value
    }

    static let countries: Result<[CityCountry], Error> = Result {
        let locale = Locale(identifier: "zh-Hans")
        let entries: [CityCountry] = try read("SELECT code, iso3, english FROM country") { row in
            let id = string(row, 0)
            let english = string(row, 2)
            return CityCountry(id: id, iso3: string(row, 1), english: english,
                               name: locale.localizedString(forRegionCode: id) ?? english)
        }
        return entries.sorted { $0.name.compare($1.name, locale: locale) == .orderedAscending }
    }

    static let countryCodes: [String: String] = {
        var codes: [String: String] = [:]
        let english = Locale(identifier: "en")
        for country in (try? countries.get()) ?? [] {
            for name in [country.id, country.iso3, country.name, country.english,
                         english.localizedString(forRegionCode: country.id) ?? ""] where !name.isEmpty {
                codes[key(name)] = country.id
            }
        }
        codes["uk"] = "GB"
        return codes
    }()

    static func cities(in country: CityCountry) throws -> [WorldCity] {
        try read("""
            SELECT id, local, english, chinese, subdivision, country_mask, global_mask
            FROM city WHERE country = ? ORDER BY population DESC, id
            """, country: country.id) { row in
            WorldCity(id: Int(sqlite3_column_int64(row, 0)), country: country,
                      local: string(row, 1), english: string(row, 2), chinese: string(row, 3),
                      subdivision: string(row, 4), countryMask: Int(sqlite3_column_int(row, 5)),
                      globalMask: Int(sqlite3_column_int(row, 6)))
        }
    }

    // Use the directory's ambiguity masks and country checks before naming a city.
    static func matchedCity(in location: String) -> String? {
        let parts = location.components(separatedBy: CharacterSet(charactersIn: ",，·•/;；\n"))
            .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }.filter { !$0.isEmpty }
        let countriesByID = Dictionary(uniqueKeysWithValues: ((try? countries.get()) ?? []).map { ($0.id, $0) })
        var matches = Set<String>()
        for part in Set(parts) where countryCodes[key(part)] == nil {
            let rows: [WorldCity?]? = try? read("""
                SELECT id, country, local, english, chinese, subdivision, country_mask, global_mask FROM city
                WHERE local = ?1 COLLATE NOCASE OR english = ?1 COLLATE NOCASE OR chinese = ?1
                """, country: part) { row in
                    guard let country = countriesByID[string(row, 1)] else { return nil }
                    return WorldCity(id: Int(sqlite3_column_int64(row, 0)), country: country,
                                     local: string(row, 2), english: string(row, 3), chinese: string(row, 4),
                                     subdivision: string(row, 5), countryMask: Int(sqlite3_column_int(row, 6)),
                                     globalMask: Int(sqlite3_column_int(row, 7)))
                }
            for city in (rows ?? []).compactMap({ $0 }) where city.matches(location: location) {
                matches.insert(city.country.id + " · " + city.name)
            }
        }
        return matches.count == 1 ? matches.first : nil
    }

    private static func string(_ row: OpaquePointer, _ column: Int32) -> String {
        sqlite3_column_text(row, column).map { String(cString: $0) } ?? ""
    }

    private static func read<T>(_ sql: String, country: String? = nil,
                                decode: (OpaquePointer) -> T) throws -> [T] {
        #if SWIFT_PACKAGE
        let bundle = Bundle.module
        #else
        let bundle = Bundle.main
        #endif
        guard let file = bundle.url(forResource: "WorldCities", withExtension: "sqlite") else { throw ReadError.unavailable }
        var db: OpaquePointer?
        defer { sqlite3_close(db) }
        guard sqlite3_open_v2(file.path, &db, SQLITE_OPEN_READONLY, nil) == SQLITE_OK else { throw ReadError.unavailable }
        var statement: OpaquePointer?
        defer { sqlite3_finalize(statement) }
        guard sqlite3_prepare_v2(db, sql, -1, &statement, nil) == SQLITE_OK, let row = statement else { throw ReadError.unavailable }
        if let country {
            let copyText = unsafeBitCast(-1, to: sqlite3_destructor_type.self)
            guard sqlite3_bind_text(row, 1, country, -1, copyText) == SQLITE_OK else { throw ReadError.unavailable }
        }
        var result: [T] = []
        var status = sqlite3_step(row)
        while status == SQLITE_ROW {
            result.append(decode(row))
            status = sqlite3_step(row)
        }
        guard status == SQLITE_DONE else { throw ReadError.unavailable }
        return result
    }
}
