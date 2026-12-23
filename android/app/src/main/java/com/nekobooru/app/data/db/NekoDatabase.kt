package com.nekobooru.app.data.db

import android.content.Context
import androidx.room.Database
import androidx.room.Room
import androidx.room.RoomDatabase
import androidx.room.migration.Migration
import androidx.sqlite.db.SupportSQLiteDatabase

/**
 * What this device keeps. The queue of changes the server has not heard of yet
 * exists nowhere else, so a new format never starts empty: raise ``version``, add
 * the step from the last one to [MIGRATIONS] and commit the schema file that the
 * build writes. A version is settled once an app with it was released; the first
 * one was 4, in app 3.29.0.
 */
@Database(
    entities = [PostEntity::class, PoolEntity::class, SyncStateEntity::class, PendingChangeEntity::class],
    version = 5,
    exportSchema = true,
)
abstract class NekoDatabase : RoomDatabase() {
    abstract fun postDao(): PostDao
    abstract fun poolDao(): PoolDao
    abstract fun syncStateDao(): SyncStateDao
    abstract fun outboxDao(): OutboxDao

    companion object {
        @Volatile
        private var instance: NekoDatabase? = null

        fun get(context: Context): NekoDatabase =
            instance ?: synchronized(this) {
                instance ?: open(context, "nekobooru.db").also { instance = it }
            }

        fun open(context: Context, name: String): NekoDatabase =
            Room.databaseBuilder(context.applicationContext, NekoDatabase::class.java, name)
                .addMigrations(*MIGRATIONS)
                .build()
    }
}

private val MIGRATIONS = arrayOf(
    object : Migration(4, 5) {
        override fun migrate(db: SupportSQLiteDatabase) {
            db.execSQL("ALTER TABLE posts ADD COLUMN md5 TEXT")
            db.execSQL("ALTER TABLE posts ADD COLUMN originalName TEXT")
            db.execSQL("ALTER TABLE pending_changes ADD COLUMN uploadId TEXT")
            db.execSQL("ALTER TABLE pending_changes ADD COLUMN jobId TEXT")
            db.execSQL("ALTER TABLE pending_changes ADD COLUMN problem TEXT")
            db.execSQL("ALTER TABLE pending_changes ADD COLUMN stopped INTEGER NOT NULL DEFAULT 0")
            db.execSQL("ALTER TABLE posts ADD COLUMN inServerLibrary INTEGER NOT NULL DEFAULT 0")
            db.execSQL("ALTER TABLE pending_changes ADD COLUMN library TEXT")
            db.execSQL("UPDATE pending_changes SET library = 'mine' WHERE localMediaPath IS NOT NULL")
            // Have the server tell everything again, for these two.
            db.execSQL("ALTER TABLE sync_state ADD COLUMN startedOverAt INTEGER NOT NULL DEFAULT 0")
            db.execSQL("UPDATE sync_state SET cursor = 0")
            for (column in listOf("server TEXT", "serverKey TEXT", "accountId INTEGER", "accountName TEXT", "serverLibrary TEXT")) {
                db.execSQL("ALTER TABLE sync_state ADD COLUMN $column")
            }
        }
    },
)
