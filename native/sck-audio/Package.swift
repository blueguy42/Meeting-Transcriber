// swift-tools-version:6.0
// Swift 6 language mode: strict concurrency checking is on for every target.
import PackageDescription

let package = Package(
    name: "sck-audio",
    platforms: [.macOS(.v13)],
    targets: [
        // What sck-audio says and understands (src/meeting_transcriber/platforms/helper_protocol.py is the Python side).
        .target(name: "SckAudioProtocol", path: "Sources/SckAudioProtocol"),
        .executableTarget(name: "sck-audio", dependencies: ["SckAudioProtocol"], path: "Sources/sck-audio"),
        .testTarget(name: "SckAudioProtocolTests", dependencies: ["SckAudioProtocol"], path: "Tests/SckAudioProtocolTests"),
    ]
)
