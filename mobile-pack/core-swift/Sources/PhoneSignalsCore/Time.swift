/// RFC 3339 as the contract uses it: an explicit offset, seconds precision, no fraction. The calendar arithmetic is
/// Howard Hinnant's, in whole numbers, so it does the same thing in this core, in the Kotlin core and in the Python
/// checker without any of them owning a date library.
public enum Time {
    public static func daysFromCivil(year: Int64, month: Int64, day: Int64) -> Int64 {
        let shiftedYear = year - (month <= 2 ? 1 : 0)
        let era = (shiftedYear >= 0 ? shiftedYear : shiftedYear - 399) / 400
        let yearOfEra = shiftedYear - era * 400
        let dayOfYear = (153 * (month + (month > 2 ? -3 : 9)) + 2) / 5 + day - 1
        let dayOfEra = yearOfEra * 365 + yearOfEra / 4 - yearOfEra / 100 + dayOfYear
        return era * 146097 + dayOfEra - 719468
    }

    public static func daysInMonth(year: Int64, month: Int64) -> Int64 {
        switch month {
        case 2: return (year % 4 == 0 && year % 100 != 0) || year % 400 == 0 ? 29 : 28
        case 4, 6, 9, 11: return 30
        default: return 31
        }
    }

    /// Epoch milliseconds, or nil when the text is not a timestamp the contract accepts.
    public static func parseRfc3339(_ text: String) -> Int64? {
        let characters = Array(text)
        guard characters.count >= 20 else { return nil }
        guard characters[4] == "-", characters[7] == "-", characters[10] == "T" || characters[10] == "t" else {
            return nil
        }
        guard characters[13] == ":", characters[16] == ":" else { return nil }
        guard let year = digits(characters, 0, 4),
              let month = digits(characters, 5, 7),
              let day = digits(characters, 8, 10),
              let hour = digits(characters, 11, 13),
              let minute = digits(characters, 14, 16),
              let second = digits(characters, 17, 19)
        else { return nil }
        if month < 1 || month > 12 { return nil }
        if day < 1 || day > daysInMonth(year: year, month: month) { return nil }
        if hour > 23 || minute > 59 || second > 59 { return nil }
        let rest = String(characters[19...])
        let offsetSeconds: Int64
        if rest == "Z" || rest == "z" {
            offsetSeconds = 0
        } else if rest.count == 6, rest.hasPrefix("+") || rest.hasPrefix("-"), Array(rest)[3] == ":" {
            let offsetCharacters = Array(rest)
            guard let offsetHour = digits(offsetCharacters, 1, 3), let offsetMinute = digits(offsetCharacters, 4, 6)
            else { return nil }
            if offsetHour > 23 || offsetMinute > 59 { return nil }
            let magnitude = (offsetHour * 60 + offsetMinute) * 60
            offsetSeconds = rest.hasPrefix("-") ? -magnitude : magnitude
        } else {
            return nil
        }
        let seconds = daysFromCivil(year: year, month: month, day: day) * 86400
            + hour * 3600 + minute * 60 + second - offsetSeconds
        return seconds * 1000
    }

    /// The text for a moment, in UTC, seconds precision: the form the vectors show.
    public static func formatRfc3339(_ milliseconds: Int64) -> String {
        let seconds = floorDiv(milliseconds, 1000)
        let days = floorDiv(seconds, 86400)
        var rest = seconds - days * 86400
        let civil = civilFromDays(days)
        let hour = rest / 3600
        rest -= hour * 3600
        let minute = rest / 60
        let second = rest - minute * 60
        return pad(civil.0, 4) + "-" + pad(civil.1, 2) + "-" + pad(civil.2, 2)
            + "T" + pad(hour, 2) + ":" + pad(minute, 2) + ":" + pad(second, 2) + "+00:00"
    }

    private static func civilFromDays(_ days: Int64) -> (Int64, Int64, Int64) {
        let shifted = days + 719468
        let era = (shifted >= 0 ? shifted : shifted - 146096) / 146097
        let dayOfEra = shifted - era * 146097
        let yearOfEra = (dayOfEra - dayOfEra / 1460 + dayOfEra / 36524 - dayOfEra / 146096) / 365
        var year = yearOfEra + era * 400
        let dayOfYear = dayOfEra - (365 * yearOfEra + yearOfEra / 4 - yearOfEra / 100)
        let monthPart = (5 * dayOfYear + 2) / 153
        let day = dayOfYear - (153 * monthPart + 2) / 5 + 1
        let month = monthPart + (monthPart < 10 ? 3 : -9)
        if month <= 2 { year += 1 }
        return (year, month, day)
    }

    private static func floorDiv(_ value: Int64, _ by: Int64) -> Int64 {
        let quotient = value / by
        return (value % by != 0 && ((value < 0) != (by < 0))) ? quotient - 1 : quotient
    }

    private static func pad(_ value: Int64, _ width: Int) -> String {
        var text = String(value)
        while text.count < width { text = "0" + text }
        return text
    }

    private static func digits(_ characters: [Character], _ from: Int, _ to: Int) -> Int64? {
        guard to <= characters.count else { return nil }
        var value: Int64 = 0
        for index in from..<to {
            let character = characters[index]
            guard character.isASCII, let digit = character.wholeNumberValue else { return nil }
            value = value * 10 + Int64(digit)
        }
        return value
    }
}
