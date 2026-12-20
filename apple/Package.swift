// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "AdeetAppleCore",
    platforms: [
        .macOS(.v15),
        .iOS(.v17)
    ],
    products: [
        .library(name: "AdeetFoundation", targets: ["AdeetFoundation"]),
        .library(name: "AdeetAIProviders", targets: ["AdeetAIProviders"]),
        .library(name: "AdeetMemory", targets: ["AdeetMemory"]),
        .library(name: "AdeetAgents", targets: ["AdeetAgents"])
    ],
    targets: [
        .target(
            name: "AdeetFoundation",
            path: "Packages/AdeetFoundation/Sources"
        ),
        .target(
            name: "AdeetAIProviders",
            dependencies: ["AdeetFoundation"],
            path: "Packages/AdeetAIProviders/Sources"
        ),
        .target(
            name: "AdeetMemory",
            dependencies: ["AdeetFoundation"],
            path: "Packages/AdeetMemory/Sources"
        ),
        .target(
            name: "AdeetAgents",
            dependencies: ["AdeetFoundation", "AdeetAIProviders", "AdeetMemory"],
            path: "Packages/AdeetAgents/Sources"
        ),
        .testTarget(
            name: "AdeetAppleCoreTests",
            dependencies: [
                "AdeetFoundation",
                "AdeetAIProviders",
                "AdeetMemory",
                "AdeetAgents"
            ],
            path: "Tests/AdeetAppleCoreTests"
        )
    ]
)
