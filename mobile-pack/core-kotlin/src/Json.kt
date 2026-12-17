package ai.nousresearch.hermes.mobile.signals

/**
 * A JSON value that remembers the order it was written in, so a body built here is byte-identical to the one
 * the other core builds for the same event (APP-CONTRACT-SIGNALS.md section 4).
 *
 * Numbers keep their source text: an event's minutes have to be told apart from a 1.5, and the difference is
 * a refusal, not a rounding.
 */
sealed class JsonValue {
    class Obj(val entries: List<Pair<String, JsonValue>>) : JsonValue() {
        fun get(key: String): JsonValue? {
            for (entry in entries) {
                if (entry.first == key) return entry.second
            }
            return null
        }

        fun has(key: String): Boolean = entries.any { it.first == key }

        fun keys(): List<String> = entries.map { it.first }

        fun string(key: String): String? = (get(key) as? Str)?.value

        fun integer(key: String): Long? = (get(key) as? Num)?.integerOrNull()

        fun bool(key: String): Boolean? = (get(key) as? Bool)?.value
    }

    class Arr(val items: List<JsonValue>) : JsonValue()

    class Str(val value: String) : JsonValue()

    class Num(val text: String) : JsonValue() {
        /** The value as a whole number, or null when it is not one. */
        fun integerOrNull(): Long? {
            if (text.isEmpty()) return null
            val body = if (text[0] == '-') text.substring(1) else text
            if (body.isEmpty() || body.any { it !in '0'..'9' }) return null
            return text.toLongOrNull()
        }
    }

    class Bool(val value: Boolean) : JsonValue()

    data object Null : JsonValue()
}

class JsonException(message: String) : Exception(message)

object Json {
    fun parse(text: String): JsonValue {
        val parser = Parser(text)
        val value = parser.value()
        parser.skipSpace()
        if (!parser.atEnd()) throw JsonException("trailing text at ${parser.position}")
        return value
    }

    fun write(value: JsonValue): String {
        val out = StringBuilder()
        write(value, out)
        return out.toString()
    }

    private fun write(value: JsonValue, out: StringBuilder) {
        when (value) {
            is JsonValue.Obj -> {
                out.append('{')
                value.entries.forEachIndexed { index, entry ->
                    if (index > 0) out.append(',')
                    writeString(entry.first, out)
                    out.append(':')
                    write(entry.second, out)
                }
                out.append('}')
            }
            is JsonValue.Arr -> {
                out.append('[')
                value.items.forEachIndexed { index, item ->
                    if (index > 0) out.append(',')
                    write(item, out)
                }
                out.append(']')
            }
            is JsonValue.Str -> writeString(value.value, out)
            is JsonValue.Num -> out.append(value.text)
            is JsonValue.Bool -> out.append(if (value.value) "true" else "false")
            JsonValue.Null -> out.append("null")
        }
    }

    private fun writeString(value: String, out: StringBuilder) {
        out.append('"')
        for (character in value) {
            when (character) {
                '"' -> out.append("\\\"")
                '\\' -> out.append("\\\\")
                '\n' -> out.append("\\n")
                '\r' -> out.append("\\r")
                '\t' -> out.append("\\t")
                '\b' -> out.append("\\b")
                '\u000C' -> out.append("\\f")
                else ->
                    if (character < ' ') {
                        out.append("\\u").append(character.code.toString(16).padStart(4, '0'))
                    } else {
                        out.append(character)
                    }
            }
        }
        out.append('"')
    }

    private class Parser(val source: String) {
        var position = 0

        fun atEnd(): Boolean = position >= source.length

        fun skipSpace() {
            while (position < source.length && source[position].let { it == ' ' || it == '\t' || it == '\n' || it == '\r' }) {
                position++
            }
        }

        fun value(): JsonValue {
            skipSpace()
            if (atEnd()) throw JsonException("nothing to read")
            return when (val character = source[position]) {
                '{' -> readObject()
                '[' -> readArray()
                '"' -> JsonValue.Str(readString())
                't' -> readWord("true", JsonValue.Bool(true))
                'f' -> readWord("false", JsonValue.Bool(false))
                'n' -> readWord("null", JsonValue.Null)
                else ->
                    if (character == '-' || character in '0'..'9') readNumber()
                    else throw JsonException("unexpected '$character' at $position")
            }
        }

        private fun readWord(word: String, value: JsonValue): JsonValue {
            if (!source.startsWith(word, position)) throw JsonException("expected $word at $position")
            position += word.length
            return value
        }

        private fun readNumber(): JsonValue {
            val start = position
            if (position < source.length && source[position] == '-') position++
            while (position < source.length && (source[position] in '0'..'9' || source[position] == '.' || source[position] == 'e' || source[position] == 'E' || source[position] == '+' || source[position] == '-')) {
                position++
            }
            val text = source.substring(start, position)
            if (text.isEmpty() || text == "-") throw JsonException("a number with no digits at $start")
            return JsonValue.Num(text)
        }

        private fun readString(): String {
            if (source[position] != '"') throw JsonException("expected a string at $position")
            position++
            val out = StringBuilder()
            while (true) {
                if (atEnd()) throw JsonException("a string that does not end")
                val character = source[position++]
                when (character) {
                    '"' -> return out.toString()
                    '\\' -> {
                        if (atEnd()) throw JsonException("a string that does not end")
                        when (val escape = source[position++]) {
                            '"' -> out.append('"')
                            '\\' -> out.append('\\')
                            '/' -> out.append('/')
                            'b' -> out.append('\b')
                            'f' -> out.append('\u000C')
                            'n' -> out.append('\n')
                            'r' -> out.append('\r')
                            't' -> out.append('\t')
                            'u' -> {
                                if (position + 4 > source.length) throw JsonException("half an escape")
                                val code = source.substring(position, position + 4).toIntOrNull(16)
                                    ?: throw JsonException("a bad escape at $position")
                                position += 4
                                out.append(code.toChar())
                            }
                            else -> throw JsonException("unknown escape \\$escape")
                        }
                    }
                    else -> out.append(character)
                }
            }
        }

        private fun readObject(): JsonValue.Obj {
            position++
            val entries = ArrayList<Pair<String, JsonValue>>()
            skipSpace()
            if (!atEnd() && source[position] == '}') {
                position++
                return JsonValue.Obj(entries)
            }
            while (true) {
                skipSpace()
                val key = readString()
                skipSpace()
                if (atEnd() || source[position] != ':') throw JsonException("expected ':' at $position")
                position++
                entries.add(key to value())
                skipSpace()
                if (atEnd()) throw JsonException("an object that does not end")
                when (source[position]) {
                    ',' -> position++
                    '}' -> {
                        position++
                        return JsonValue.Obj(entries)
                    }
                    else -> throw JsonException("expected ',' or '}' at $position")
                }
            }
        }

        private fun readArray(): JsonValue.Arr {
            position++
            val items = ArrayList<JsonValue>()
            skipSpace()
            if (!atEnd() && source[position] == ']') {
                position++
                return JsonValue.Arr(items)
            }
            while (true) {
                items.add(value())
                skipSpace()
                if (atEnd()) throw JsonException("an array that does not end")
                when (source[position]) {
                    ',' -> position++
                    ']' -> {
                        position++
                        return JsonValue.Arr(items)
                    }
                    else -> throw JsonException("expected ',' or ']' at $position")
                }
            }
        }
    }
}

fun obj(vararg entries: Pair<String, JsonValue>): JsonValue.Obj = JsonValue.Obj(entries.toList())

fun stringOf(value: String): JsonValue = JsonValue.Str(value)

fun numOf(value: Long): JsonValue = JsonValue.Num(value.toString())
