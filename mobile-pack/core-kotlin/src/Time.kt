package ai.nousresearch.hermes.mobile.signals

/**
 * RFC 3339 as the contract uses it: an explicit offset, seconds precision, no fraction. The calendar arithmetic
 * is Howard Hinnant's, in whole numbers, so it does the same thing in this core, in the Swift core and in the
 * Python checker without any of them owning a date library.
 */
object Time {
    private const val MILLIS_PER_DAY = 86400L * 1000L

    fun daysFromCivil(year: Long, month: Long, day: Long): Long {
        val shiftedYear = year - if (month <= 2) 1 else 0
        val era = (if (shiftedYear >= 0) shiftedYear else shiftedYear - 399) / 400
        val yearOfEra = shiftedYear - era * 400
        val dayOfYear = (153 * (month + (if (month > 2) -3 else 9)) + 2) / 5 + day - 1
        val dayOfEra = yearOfEra * 365 + yearOfEra / 4 - yearOfEra / 100 + dayOfYear
        return era * 146097 + dayOfEra - 719468
    }

    fun daysInMonth(year: Long, month: Long): Long = when {
        month == 2L -> if ((year % 4 == 0L && year % 100 != 0L) || year % 400 == 0L) 29 else 28
        month == 4L || month == 6L || month == 9L || month == 11L -> 30
        else -> 31
    }

    /** Epoch milliseconds, or null when the text is not a timestamp the contract accepts. */
    fun parseRfc3339(text: String): Long? {
        if (text.length < 20) return null
        if (text[4] != '-' || text[7] != '-' || (text[10] != 'T' && text[10] != 't')) return null
        if (text[13] != ':' || text[16] != ':') return null
        val year = digits(text, 0, 4) ?: return null
        val month = digits(text, 5, 7) ?: return null
        val day = digits(text, 8, 10) ?: return null
        val hour = digits(text, 11, 13) ?: return null
        val minute = digits(text, 14, 16) ?: return null
        val second = digits(text, 17, 19) ?: return null
        if (month < 1 || month > 12) return null
        if (day < 1 || day > daysInMonth(year, month)) return null
        if (hour > 23 || minute > 59 || second > 59) return null
        val rest = text.substring(19)
        val offsetSeconds: Long = when {
            rest == "Z" || rest == "z" -> 0L
            rest.length == 6 && (rest[0] == '+' || rest[0] == '-') && rest[3] == ':' -> {
                val offsetHour = digits(rest, 1, 3) ?: return null
                val offsetMinute = digits(rest, 4, 6) ?: return null
                if (offsetHour > 23 || offsetMinute > 59) return null
                val magnitude = (offsetHour * 60 + offsetMinute) * 60
                if (rest[0] == '-') -magnitude else magnitude
            }
            else -> return null
        }
        val seconds = daysFromCivil(year, month, day) * 86400 + hour * 3600 + minute * 60 + second - offsetSeconds
        return seconds * 1000
    }

    /** The text for a moment, in UTC, seconds precision: the form the vectors show. */
    fun formatRfc3339(milliseconds: Long): String {
        val seconds = floorDiv(milliseconds, 1000)
        val days = floorDiv(seconds, 86400)
        var rest = seconds - days * 86400
        val civil = civilFromDays(days)
        val hour = rest / 3600
        rest -= hour * 3600
        val minute = rest / 60
        val second = rest - minute * 60
        return "${pad(civil[0], 4)}-${pad(civil[1], 2)}-${pad(civil[2], 2)}" +
            "T${pad(hour, 2)}:${pad(minute, 2)}:${pad(second, 2)}+00:00"
    }

    private fun civilFromDays(days: Long): LongArray {
        val shifted = days + 719468
        val era = (if (shifted >= 0) shifted else shifted - 146096) / 146097
        val dayOfEra = shifted - era * 146097
        val yearOfEra = (dayOfEra - dayOfEra / 1460 + dayOfEra / 36524 - dayOfEra / 146096) / 365
        var year = yearOfEra + era * 400
        val dayOfYear = dayOfEra - (365 * yearOfEra + yearOfEra / 4 - yearOfEra / 100)
        val monthPart = (5 * dayOfYear + 2) / 153
        val day = dayOfYear - (153 * monthPart + 2) / 5 + 1
        val month = monthPart + if (monthPart < 10) 3 else -9
        if (month <= 2) year += 1
        return longArrayOf(year, month, day)
    }

    private fun floorDiv(value: Long, by: Long): Long {
        val quotient = value / by
        return if ((value % by != 0L) && ((value < 0) != (by < 0))) quotient - 1 else quotient
    }

    private fun pad(value: Long, width: Int): String {
        val text = value.toString()
        return if (text.length >= width) text else "0".repeat(width - text.length) + text
    }

    private fun digits(text: String, from: Int, to: Int): Long? {
        if (to > text.length) return null
        var value = 0L
        for (index in from until to) {
            val character = text[index]
            if (character !in '0'..'9') return null
            value = value * 10 + (character - '0')
        }
        return value
    }
}
