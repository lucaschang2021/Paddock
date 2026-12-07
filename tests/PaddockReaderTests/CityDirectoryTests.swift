import Foundation
import XCTest
@testable import PaddockReader

final class CityDirectoryTests: XCTestCase {
    private func city(_ id: Int, in code: String) throws -> WorldCity {
        let country = try XCTUnwrap(try CityDirectory.countries.get().first { $0.id == code })
        return try XCTUnwrap(try CityDirectory.cities(in: country).first { $0.id == id })
    }

    func testDirectoryIsIndependentOfEventInventory() throws {
        XCTAssertGreaterThan(try CityDirectory.countries.get().count, 240)
        XCTAssertEqual(try city(1850147, in: "JP").name, "东京")
        XCTAssertEqual(try city(3448439, in: "BR").local, "São Paulo")
    }

    func testGroupsVenuesAndReadsPublishedLocationFormats() async throws {
        let shanghai = try city(1796236, in: "CN")
        let samples = try await MockFlowTracerClient(anchor: Date()).events()
        XCTAssertEqual(samples.filter { shanghai.matches(location: $0.location) }.map(\.posterName),
                       ["silver-arrows", "pit-coffee"])
        XCTAssertTrue(shanghai.matches(location: "Shanghai, China"))
        XCTAssertFalse(shanghai.matches(location: "Shanghai, Japan"))
        XCTAssertFalse(shanghai.matches(location: "线上 · 上海"))
        XCTAssertTrue(try city(3172629, in: "IT").matches(location: "意大利 · 蒙扎市中心"))
        XCTAssertTrue(try city(292968, in: "AE").matches(location: "Yas Marina, Abu Dhabi"))
    }

    func testAmbiguousNamesRequireCountryAndDoNotMatchSubstrings() throws {
        let paris = try city(2988507, in: "FR")
        XCTAssertFalse(paris.matches(location: "Paris"))
        XCTAssertTrue(paris.matches(location: "Paris, France"))
        XCTAssertFalse(paris.matches(location: "Paris, Texas, USA"))
        XCTAssertFalse(paris.matches(location: "Parisian Garage, France"))
    }
}
