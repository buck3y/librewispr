package sotto.core.sync

import sotto.core.Schema
import java.io.File
import java.sql.DriverManager
import java.sql.PreparedStatement
import java.sql.ResultSet
import java.sql.SQLException

/** The phone's database on a computer. Every thread shares one connection, so one at a time. */
class JdbcDb(file: File?) : Db, AutoCloseable {
    private val c = DriverManager.getConnection("jdbc:sqlite:${file?.path ?: ":memory:"}")
    private var deep = 0

    init {
        c.createStatement().use { it.execute("PRAGMA busy_timeout=20000") }
        if (all("SELECT 1 FROM sqlite_master LIMIT 1") {}.isEmpty()) Schema.create.forEach { run(it) }
    }

    private fun <T> with(sql: String, args: Array<out Any?>, job: (PreparedStatement) -> T): T = synchronized(this) {
        try {
            c.prepareStatement(sql).use { s ->
                args.forEachIndexed { i, a -> s.setObject(i + 1, a) }
                job(s)
            }
        } catch (e: SQLException) {
            if ("CONSTRAINT" in e.message.orEmpty()) throw Db.Refused(e)
            throw e
        }
    }

    private class At(private val r: ResultSet) : Db.Row {
        override fun text(i: Int): String = r.getString(i + 1)
        override fun whole(i: Int) = r.getLong(i + 1)
        override fun real(i: Int) = r.getDouble(i + 1)
        override fun empty(i: Int) = r.getObject(i + 1) == null
    }

    override fun <T> all(sql: String, vararg args: Any?, row: (Db.Row) -> T): List<T> = with(sql, args) { s ->
        s.executeQuery().use { r ->
            val at = At(r)
            buildList { while (r.next()) add(row(at)) }
        }
    }
    override fun run(sql: String, vararg args: Any?): Int = with(sql, args) { if (it.execute()) 0 else it.updateCount.coerceAtLeast(0) }
    override fun insert(sql: String, vararg args: Any?): Long = with(sql, args) {
        it.executeUpdate()
        all("SELECT last_insert_rowid()") { r -> r.whole(0) }.single()
    }
    override fun <T> together(job: () -> T): T = synchronized(this) {
        if (deep++ == 0) run("BEGIN IMMEDIATE")
        try {
            job().also { if (deep == 1) run("COMMIT") }
        } catch (e: Throwable) {
            if (deep == 1) run("ROLLBACK")
            throw e
        } finally {
            deep--
        }
    }
    override fun close() = c.close()
}

/** Keys in an ordinary file, for tests. */
class FileVault(private val file: File) : Vault {
    override fun read() = file.takeIf(File::exists)?.readBytes()
    override fun write(secret: ByteArray) = file.writeBytes(secret)
    override fun delete() {
        file.delete()
    }
}
