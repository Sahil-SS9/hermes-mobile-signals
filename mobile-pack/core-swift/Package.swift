// swift-tools-version:6.0
import PackageDescription

// The core and its tests. No dependencies, so `swift build` and `swift test` download nothing.
let package = Package(
    name: "PhoneSignalsCore",
    targets: [
        .target(name: "PhoneSignalsCore"),
        // The fake phone: the real core, driven over a scripted week by real HTTP.
        .executableTarget(name: "FakePhone", dependencies: ["PhoneSignalsCore"]),
        .testTarget(name: "PhoneSignalsCoreTests", dependencies: ["PhoneSignalsCore"]),
    ]
)
