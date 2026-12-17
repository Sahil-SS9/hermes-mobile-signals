/// A JSON value that remembers the order it was written in, so a body built here is byte-identical to the one the
/// Kotlin core builds for the same event (APP-CONTRACT-SIGNALS.md section 4).
///
/// Numbers keep their source text: an event's minutes have to be told apart from a 1.5, and the difference is a
/// refusal, not a rounding.
public enum JsonValue {
    case object([(String, JsonValue)])
    case array([JsonValue])
    case string(String)
    case number(String)
    case bool(Bool)
    case null

    public var entries: [(String, JsonValue)]? {
        if case let .object(entries) = self { return entries }
        return nil
    }

    public var items: [JsonValue]? {
        if case let .array(items) = self { return items }
        return nil
    }

    public var stringValue: String? {
        if case let .string(value) = self { return value }
        return nil
    }

    public var boolValue: Bool? {
        if case let .bool(value) = self { return value }
        return nil
    }

    /// The value as a whole number, or nil when it is not one.
    public var integerValue: Int64? {
        guard case let .number(text) = self else { return nil }
        let body = text.hasPrefix("-") ? String(text.dropFirst()) : text
        if body.isEmpty || !body.allSatisfy({ $0.isASCII && $0.isNumber }) { return nil }
        return Int64(text)
    }

    public func get(_ key: String) -> JsonValue? {
        for entry in entries ?? [] where entry.0 == key { return entry.1 }
        return nil
    }

    public func has(_ key: String) -> Bool {
        get(key) != nil
    }

    public var keys: [String] { (entries ?? []).map(\.0) }

    public func string(_ key: String) -> String? { get(key)?.stringValue }

    public func integer(_ key: String) -> Int64? { get(key)?.integerValue }

    public func bool(_ key: String) -> Bool? { get(key)?.boolValue }
}

public struct JsonError: Error, CustomStringConvertible {
    public let message: String
    public var description: String { message }
}

public enum Json {
    public static func parse(_ text: String) throws -> JsonValue {
        var parser = Parser(characters: Array(text))
        let value = try parser.value()
        parser.skipSpace()
        guard parser.atEnd else { throw JsonError(message: "trailing text at \(parser.position)") }
        return value
    }

    /// The bytes both cores send: no spaces, keys in the order they were written.
    public static func write(_ value: JsonValue) -> String {
        var out = ""
        write(value, into: &out)
        return out
    }

    private static func write(_ value: JsonValue, into out: inout String) {
        switch value {
        case let .object(entries):
            out += "{"
            for (index, entry) in entries.enumerated() {
                if index > 0 { out += "," }
                writeString(entry.0, into: &out)
                out += ":"
                write(entry.1, into: &out)
            }
            out += "}"
        case let .array(items):
            out += "["
            for (index, item) in items.enumerated() {
                if index > 0 { out += "," }
                write(item, into: &out)
            }
            out += "]"
        case let .string(value):
            writeString(value, into: &out)
        case let .number(text):
            out += text
        case let .bool(value):
            out += value ? "true" : "false"
        case .null:
            out += "null"
        }
    }

    private static func writeString(_ value: String, into out: inout String) {
        out += "\""
        for character in value {
            switch character {
            case "\"": out += "\\\""
            case "\\": out += "\\\\"
            case "\n": out += "\\n"
            case "\r": out += "\\r"
            case "\t": out += "\\t"
            case "\u{08}": out += "\\b"
            case "\u{0C}": out += "\\f"
            default:
                if let scalar = character.unicodeScalars.first, scalar.value < 0x20 {
                    let hex = String(scalar.value, radix: 16)
                    out += "\\u" + String(repeating: "0", count: 4 - hex.count) + hex
                } else {
                    out.append(character)
                }
            }
        }
        out += "\""
    }

    private struct Parser {
        let characters: [Character]
        var position = 0

        var atEnd: Bool { position >= characters.count }

        mutating func skipSpace() {
            while position < characters.count {
                let character = characters[position]
                if character == " " || character == "\t" || character == "\n" || character == "\r" {
                    position += 1
                } else {
                    return
                }
            }
        }

        mutating func value() throws -> JsonValue {
            skipSpace()
            guard position < characters.count else { throw JsonError(message: "nothing to read") }
            switch characters[position] {
            case "{": return try readObject()
            case "[": return try readArray()
            case "\"": return .string(try readString())
            case "t": return try readWord("true", .bool(true))
            case "f": return try readWord("false", .bool(false))
            case "n": return try readWord("null", .null)
            case "-", "0"..."9": return try readNumber()
            default: throw JsonError(message: "unexpected '\(characters[position])' at \(position)")
            }
        }

        private mutating func readWord(_ word: String, _ value: JsonValue) throws -> JsonValue {
            for expected in word {
                guard position < characters.count, characters[position] == expected else {
                    throw JsonError(message: "expected \(word) at \(position)")
                }
                position += 1
            }
            return value
        }

        private mutating func readNumber() throws -> JsonValue {
            let start = position
            while position < characters.count {
                let character = characters[position]
                if character.isASCII && (character.isNumber || character == "." || character == "e"
                    || character == "E" || character == "+" || character == "-")
                {
                    position += 1
                } else {
                    break
                }
            }
            let text = String(characters[start..<position])
            if text.isEmpty || text == "-" { throw JsonError(message: "a number with no digits at \(start)") }
            return .number(text)
        }

        private mutating func readString() throws -> String {
            guard characters[position] == "\"" else { throw JsonError(message: "expected a string at \(position)") }
            position += 1
            var out = ""
            while true {
                guard position < characters.count else { throw JsonError(message: "a string that does not end") }
                let character = characters[position]
                position += 1
                if character == "\"" { return out }
                if character != "\\" {
                    out.append(character)
                    continue
                }
                guard position < characters.count else { throw JsonError(message: "a string that does not end") }
                let escape = characters[position]
                position += 1
                switch escape {
                case "\"": out.append("\"")
                case "\\": out.append("\\")
                case "/": out.append("/")
                case "b": out.append("\u{08}")
                case "f": out.append("\u{0C}")
                case "n": out.append("\n")
                case "r": out.append("\r")
                case "t": out.append("\t")
                case "u":
                    guard position + 4 <= characters.count else { throw JsonError(message: "half an escape") }
                    let hex = String(characters[position..<(position + 4)])
                    position += 4
                    guard let code = UInt32(hex, radix: 16), let scalar = Unicode.Scalar(code) else {
                        throw JsonError(message: "a bad escape at \(position)")
                    }
                    out.append(Character(scalar))
                default:
                    throw JsonError(message: "unknown escape \\\(escape)")
                }
            }
        }

        private mutating func readObject() throws -> JsonValue {
            position += 1
            var entries: [(String, JsonValue)] = []
            skipSpace()
            if !atEnd, characters[position] == "}" {
                position += 1
                return .object(entries)
            }
            while true {
                skipSpace()
                let key = try readString()
                skipSpace()
                guard !atEnd, characters[position] == ":" else { throw JsonError(message: "expected ':' at \(position)") }
                position += 1
                entries.append((key, try value()))
                skipSpace()
                guard !atEnd else { throw JsonError(message: "an object that does not end") }
                if characters[position] == "," {
                    position += 1
                } else if characters[position] == "}" {
                    position += 1
                    return .object(entries)
                } else {
                    throw JsonError(message: "expected ',' or '}' at \(position)")
                }
            }
        }

        private mutating func readArray() throws -> JsonValue {
            position += 1
            var items: [JsonValue] = []
            skipSpace()
            if !atEnd, characters[position] == "]" {
                position += 1
                return .array(items)
            }
            while true {
                items.append(try value())
                skipSpace()
                guard !atEnd else { throw JsonError(message: "an array that does not end") }
                if characters[position] == "," {
                    position += 1
                } else if characters[position] == "]" {
                    position += 1
                    return .array(items)
                } else {
                    throw JsonError(message: "expected ',' or ']' at \(position)")
                }
            }
        }
    }
}

public func jsonObject(_ entries: [(String, JsonValue)]) -> JsonValue { .object(entries) }

public func jsonNumber(_ value: Int64) -> JsonValue { .number(String(value)) }
