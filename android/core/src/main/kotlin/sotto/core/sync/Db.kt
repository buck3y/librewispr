package sotto.core.sync

/** An SQLite database: the phone's own, or the one that the tests use on a computer. Arguments are String, Long, Int, Double or null. */
interface Db {
    interface Row {
        fun text(i: Int): String
        fun whole(i: Int): Long
        fun real(i: Int): Double
        fun empty(i: Int): Boolean
    }

    /** The database refused, because something is there twice or belongs to nothing. */
    class Refused(cause: Exception) : RuntimeException(cause)

    fun <T> all(sql: String, vararg args: Any?, row: (Row) -> T): List<T>
    /** How many rows it changed. */
    fun run(sql: String, vararg args: Any?): Int
    /** The number of the new row. */
    fun insert(sql: String, vararg args: Any?): Long
    /** All of it happens, or nothing, and nobody else writes meanwhile. */
    fun <T> together(job: () -> T): T
}

internal fun <T> Db.one(sql: String, vararg args: Any?, row: (Db.Row) -> T): T? = all(sql, *args, row = row).firstOrNull()
internal fun Db.has(sql: String, vararg args: Any?) = all(sql, *args) {}.isNotEmpty()
