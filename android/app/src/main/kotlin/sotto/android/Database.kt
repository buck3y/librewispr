package sotto.android

import android.content.Context
import android.database.Cursor
import android.database.sqlite.SQLiteConstraintException
import android.database.sqlite.SQLiteCursor
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import android.database.sqlite.SQLiteProgram
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.setValue
import sotto.core.Schema
import sotto.core.Store
import sotto.core.sync.Db
import java.io.File

/** The phone's database. The tables are in [Schema]. Null as a name: only in memory, for tests. */
class Database(context: Context, name: String? = "sotto.db") : SQLiteOpenHelper(context, name, null, Schema.VERSION), Db {
    init {
        setWriteAheadLoggingEnabled(true)
    }

    override fun onCreate(db: SQLiteDatabase) = Schema.create.forEach(db::execSQL)
    override fun onUpgrade(db: SQLiteDatabase, old: Int, new: Int) = Schema.upgrade(old).forEach(db::execSQL)

    private class At(private val c: Cursor) : Db.Row {
        override fun text(i: Int): String = c.getString(i)
        override fun whole(i: Int) = c.getLong(i)
        override fun real(i: Int) = c.getDouble(i)
        override fun empty(i: Int) = c.isNull(i)
    }

    /** As what they are. Android's own ways turn numbers into text, and the time of a dictation would no longer be found. */
    private fun SQLiteProgram.bind(args: Array<out Any?>) = args.forEachIndexed { i, a ->
        when (a) {
            null -> bindNull(i + 1)
            is Double -> bindDouble(i + 1, a)
            is Number -> bindLong(i + 1, a.toLong())
            else -> bindString(i + 1, a.toString())
        }
    }

    private fun <T> refusing(job: () -> T): T = try {
        job()
    } catch (e: SQLiteConstraintException) {
        throw Db.Refused(e)
    }

    override fun <T> all(sql: String, vararg args: Any?, row: (Db.Row) -> T): List<T> =
        writableDatabase.rawQueryWithFactory({ _, driver, table, query ->
            query.bind(args)
            SQLiteCursor(driver, table, query)
        }, sql, null, "").use { c ->
            val at = At(c)
            buildList { while (c.moveToNext()) add(row(at)) }
        }

    override fun run(sql: String, vararg args: Any?): Int = refusing {
        if (args.isEmpty() && !sql.startsWith("UPDATE") && !sql.startsWith("DELETE")) {
            writableDatabase.execSQL(sql)
            0
        } else {
            writableDatabase.compileStatement(sql).use {
                it.bind(args)
                it.executeUpdateDelete()
            }
        }
    }

    override fun insert(sql: String, vararg args: Any?): Long = refusing {
        writableDatabase.compileStatement(sql).use {
            it.bind(args)
            it.executeInsert()
        }
    }

    override fun <T> together(job: () -> T): T {
        val db = writableDatabase
        db.beginTransactionNonExclusive()
        try {
            return job().also { db.setTransactionSuccessful() }
        } finally {
            db.endTransaction()
        }
    }
}

/** The store, for screens as well. [onChange] is called on whatever thread changed something. */
class PhoneStore(db: Database, sounds: File, private val onChange: () -> Unit = {}) : Store(db, sounds) {
    /** Goes up with every change, so that screens know to look again. */
    var version by mutableIntStateOf(0)
        private set

    override fun changed() {
        version++
        onChange()
    }
}
