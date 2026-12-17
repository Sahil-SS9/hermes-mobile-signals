import Foundation
import PhoneSignalsCore

/// The shared vectors, read from ../vectors unless PHONE_SIGNALS_VECTORS says where they are.
enum Vectors {
    static let directory: URL = {
        if let given = ProcessInfo.processInfo.environment["PHONE_SIGNALS_VECTORS"], !given.isEmpty {
            return URL(fileURLWithPath: given, isDirectory: true)
        }
        var candidate = URL(fileURLWithPath: #filePath)
        for _ in 0..<6 {
            candidate.deleteLastPathComponent()
            let vectors = candidate.appendingPathComponent("vectors", isDirectory: true)
            if FileManager.default.fileExists(atPath: vectors.appendingPathComponent("events.json").path) {
                return vectors
            }
        }
        return URL(fileURLWithPath: "vectors", isDirectory: true)
    }()

    static func document(_ name: String) throws -> JsonValue {
        let text = try String(contentsOf: directory.appendingPathComponent(name), encoding: .utf8)
        return try Json.parse(text)
    }

    static func items(_ document: JsonValue, _ key: String) -> [JsonValue] {
        document.get(key)?.items ?? []
    }

    static func objects(_ document: JsonValue, _ key: String) -> [JsonValue] {
        document.get(key)?.items ?? []
    }

    static func strings(_ document: JsonValue, _ key: String) -> [String] {
        (document.get(key)?.items ?? []).compactMap(\.stringValue)
    }

    /// A directory of our own under TMPDIR, so nothing is written where another run is working.
    static func scratch(_ label: String) throws -> URL {
        let base: URL
        if let given = ProcessInfo.processInfo.environment["TMPDIR"], !given.isEmpty {
            base = URL(fileURLWithPath: given, isDirectory: true)
        } else {
            base = FileManager.default.temporaryDirectory
        }
        let made = base.appendingPathComponent("\(label)-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: made, withIntermediateDirectories: true)
        return made
    }

    /// Runs the Python checker on a directory of vectors and answers its exit code.
    static func runCheck(_ from: URL) throws -> Int32 {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/env")
        process.arguments = ["python3", directory.appendingPathComponent("check.py").path, from.path]
        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = pipe
        try process.run()
        let output = pipe.fileHandleForReading.readDataToEndOfFile()
        process.waitUntilExit()
        if process.terminationStatus != 0 {
            let text = String(data: output, encoding: .utf8) ?? ""
            print("      check.py on \(from.lastPathComponent): \(text.split(separator: "\n").first ?? "")")
        }
        return process.terminationStatus
    }
}
