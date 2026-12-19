// swift-tools-version: 5.10
import PackageDescription

// Run the app's actual reader and persistence code on macOS without booting a simulator.
let package = Package(
    name: "PaddockReader",
    platforms: [.macOS(.v14)],
    targets: [
        .target(name: "PaddockReader", path: "Paddock",
                exclude: ["Resources/Atelier.json", "Resources/Atelier.mesh", "Resources/Insignia.png",
                          "Resources/Atelier.ibl", "Resources/Atelier.shade", "Resources/Atelier.light", "Resources/Atelier.look",
                          "Resources/Atelier.field", "Resources/Atelier.wet",
                          "Resources/AtelierStills",
                          "App", "UI", "Fonts", "Info.plist", "Assets.xcassets", "en.lproj", "zh-Hans.lproj", "zh-Hant.lproj"], sources: ["Domain", "Data"],
                resources: [.copy("Resources/WorldCities.sqlite")]),
        .testTarget(name: "PaddockReaderTests", dependencies: ["PaddockReader"], path: "tests/PaddockReaderTests")
    ]
)
