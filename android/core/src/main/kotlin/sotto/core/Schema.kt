package sotto.core

/**
 * What the app keeps in SQLite, after sotto/store.py. Android's helper runs these, and so do the tests on a computer.
 * It has to work with the SQLite of Android 9, which is 3.22.
 */
object Schema {
    const val VERSION = 3

    private const val SNIPPETS = "CREATE TABLE snippets(id INTEGER PRIMARY KEY, trigger TEXT NOT NULL UNIQUE, text TEXT NOT NULL)"

    /** ts: seconds since 1970. failed: why it couldn't be turned into text, and sound: the file that is kept until it can. device: where it was said, empty: here. */
    private const val HISTORY = "CREATE TABLE history(id INTEGER PRIMARY KEY, ts REAL NOT NULL, raw TEXT NOT NULL, text TEXT NOT NULL, app TEXT NOT NULL DEFAULT '', words INTEGER NOT NULL DEFAULT 0," +
        " speech_s REAL NOT NULL, latency_ms INTEGER NOT NULL DEFAULT 0, polished INTEGER NOT NULL DEFAULT 0, folder TEXT NOT NULL DEFAULT '', device TEXT NOT NULL DEFAULT ''," +
        " failed TEXT NOT NULL DEFAULT '', sound TEXT NOT NULL DEFAULT '')"
    private const val HISTORY_TS = "CREATE INDEX history_ts ON history(ts)"

    private val THIRD = listOf(
        "CREATE TABLE styles(category TEXT PRIMARY KEY, style TEXT NOT NULL, note TEXT NOT NULL DEFAULT '')",
        "CREATE TABLE devices(id TEXT PRIMARY KEY, name TEXT NOT NULL)", // the names of synced devices
        // Recordings only come from other devices. at: when it was said or shown, by the clock, or 0.
        "CREATE TABLE notes(id INTEGER PRIMARY KEY, started REAL NOT NULL, title TEXT NOT NULL, seconds REAL NOT NULL, kind TEXT NOT NULL, written TEXT NOT NULL, private INTEGER NOT NULL, device TEXT NOT NULL DEFAULT '')",
        "CREATE TABLE parts(note INTEGER NOT NULL, n INTEGER NOT NULL, start REAL NOT NULL, raw TEXT NOT NULL, text TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY(note, n))",
        "CREATE TABLE slides(note INTEGER NOT NULL, n INTEGER NOT NULL, start REAL NOT NULL, text TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY(note, n))",
        // Who speaks in a recording, as JSON. It can arrive before the recording does.
        "CREATE TABLE speakers(id INTEGER PRIMARY KEY, started REAL NOT NULL UNIQUE, voices TEXT NOT NULL, names TEXT NOT NULL, device TEXT NOT NULL DEFAULT '')",
        "CREATE TRIGGER notes_gone AFTER DELETE ON notes BEGIN DELETE FROM parts WHERE note=OLD.id; DELETE FROM slides WHERE note=OLD.id; DELETE FROM speakers WHERE started=OLD.started; END",
    )

    val create = listOf(
        HISTORY, HISTORY_TS,
        "CREATE TABLE dictionary(id INTEGER PRIMARY KEY, word TEXT NOT NULL UNIQUE, sounds TEXT NOT NULL DEFAULT ''," +
            " source TEXT NOT NULL DEFAULT 'you', uses INTEGER NOT NULL DEFAULT 0, near TEXT NOT NULL DEFAULT '{}')",
        // What was heard, what it should have been, and how often. Negative: the user undid our correction.
        "CREATE TABLE confusions(heard TEXT NOT NULL, typed TEXT NOT NULL, n INTEGER NOT NULL, PRIMARY KEY(heard, typed))",
        "CREATE TABLE seen(word TEXT PRIMARY KEY, n INTEGER NOT NULL)", // unusual words, on their way to being learned
        "CREATE TABLE ignored(word TEXT PRIMARY KEY)", // deleted by the user: don't learn these again
        // Totals survive deleting history, and work when history is switched off.
        "CREATE TABLE totals(id INTEGER PRIMARY KEY CHECK(id=1), words INTEGER NOT NULL, seconds REAL NOT NULL)",
        "INSERT INTO totals VALUES(1,0,0)",
        SNIPPETS,
    ) + THIRD

    fun upgrade(from: Int): List<String> = (if (from < 2) listOf(SNIPPETS) else emptyList()) + (if (from < 3) listOf(
        "ALTER TABLE history RENAME TO history_2", "DROP INDEX history_at", HISTORY, HISTORY_TS,
        "INSERT INTO history(id, ts, raw, text, words, speech_s, latency_ms, failed, sound) SELECT id, at/1000.0, raw, text, length(trim(text)) - length(replace(trim(text), ' ', '')) + (trim(text)<>'')," +
            " seconds, waited_ms, failed, sound FROM history_2",
        "DROP TABLE history_2",
    ) + THIRD else emptyList())
}

/** How to write in each kind of app, as on the desktop: "formal", "casual" or "very_casual", and the user's own wishes. */
data class Style(val category: String, val style: String, val note: String = "") {
    val plain get() = note.isEmpty() && style == default(category)

    companion object {
        /** "notes" has only wishes, for the notes of a recording. The phone doesn't write any, but passes them on. */
        val defaults = linkedMapOf("chat" to "casual", "work" to "casual", "email" to "formal", "prompts" to "casual", "other" to "formal")
        fun default(category: String) = defaults[category].orEmpty()
    }
}

private val KINDS = listOf(
    // Terminals, code and AI chats: there, "engine x" is nginx. Anywhere else it may be an engine.
    "prompts" to Regex("termux|connectbot|juicessh|termius|openai|anthropic|claude|chatgpt|bard|gemini|copilot|perplexity|deepseek|mistral|github|gitlab|acode|\\.spck"),
    "work" to Regex("slack|\\.teams|mattermost|zoom|linear|dynamite|\\.atlassian|basecamp|asana"),
    "email" to Regex("\\.gm$|outlook|mail|k9|thunderbird|\\.spark|superhuman|tutao|\\.tutanota"),
    "chat" to Regex("whatsapp|telegram|securesms|signal|discord|vector\\.app|element|facebook\\.orca|messag|\\.mms|beeper|threema|viber|\\.line\\.|tencent\\.mm|snapchat|kakao|simplex"),
)

/** What kind of app this is, by its application ID: chat, work, email, prompts or other. After `categorize` in sotto/text.py. */
fun kindOf(app: String): String = KINDS.firstOrNull { it.second.containsMatchIn(app.lowercase()) }?.first ?: "other"
