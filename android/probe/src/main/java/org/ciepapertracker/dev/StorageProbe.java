package org.ciepapertracker.dev;

import androidx.sqlite.SQLiteConnection;
import androidx.sqlite.SQLiteStatement;
import androidx.sqlite.driver.bundled.BundledSQLiteDriver;
import java.util.UUID;

/** Disposable Phase 3 schema. No tracker data, Android context or WebView dependency. */
public final class StorageProbe {
    private StorageProbe() {}

    public record Result(String version, String marker, long count) {}

    // Serialize callers in this process. SQLite also guards the write across connections.
    public static synchronized Result check(String path) {
        BundledSQLiteDriver driver = new BundledSQLiteDriver();
        String marker;
        long count;
        try (SQLiteConnection db = driver.open(path)) {
            exec(db, "PRAGMA foreign_keys=ON");
            require(number(db, "PRAGMA foreign_keys") == 1, "Foreign keys disabled");
            exec(db, "BEGIN IMMEDIATE");
            try {
                if (number(db, "PRAGMA user_version") == 0) {
                    createSchema(db);
                }
                require(number(db, "PRAGMA user_version") == 1, "Unknown probe schema");
                marker = text(db, "SELECT marker FROM store");
                count = number(db, "SELECT runs FROM sample") + 1;
                exec(db, "UPDATE sample SET runs = runs + 1");
                require(marker.equals(text(db, "SELECT parent FROM sample")), "Generated parent");
                require(number(db, "SELECT json_extract(doc,'$.score') FROM sample") == 7, "JSON");
                expectConstraint(db, "UPDATE sample SET doc=json_set(doc,'$.store','missing')",
                    "FOREIGN KEY");
                expectConstraint(db, "INSERT INTO sample(doc) SELECT json_set(doc,'$.name','DEV') FROM sample",
                    "UNIQUE");
                require(number(db, "SELECT count(*) FROM sample") == 1, "Unexpected sample rows");
                exec(db, "COMMIT");
            } catch (RuntimeException error) {
                exec(db, "ROLLBACK");
                throw error;
            }

            // Roll back both schema and data, then verify using a fresh connection.
            exec(db, "BEGIN IMMEDIATE");
            exec(db, "UPDATE sample SET runs = -1");
            exec(db, "CREATE TABLE rolled_back(id INTEGER)");
            exec(db, "ROLLBACK");
        }
        try (SQLiteConnection db = driver.open(path)) {
            require(number(db, "SELECT count(*) FROM sqlite_master WHERE name='rolled_back'") == 0,
                "DDL rollback");
            require(number(db, "SELECT runs FROM sample") == count, "Commit or rollback");
            require(text(db, "SELECT parent FROM sample").equals(marker), "Reopened identity");
            require("ok".equals(text(db, "PRAGMA integrity_check")), "Integrity check");
            return new Result(text(db, "SELECT sqlite_version()"), marker, count);
        }
    }

    private static void createSchema(SQLiteConnection db) {
        exec(db, "CREATE TABLE store(marker TEXT PRIMARY KEY)");
        exec(db, "CREATE TABLE sample(doc TEXT NOT NULL CHECK(json_valid(doc)), " +
            "parent TEXT GENERATED ALWAYS AS (json_extract(doc,'$.store')) STORED " +
            "REFERENCES store(marker), runs INTEGER NOT NULL DEFAULT 0)");
        exec(db, "CREATE UNIQUE INDEX sample_name ON sample(json_extract(doc,'$.name') COLLATE NOCASE)");
        try (SQLiteStatement insert = db.prepare("INSERT INTO store VALUES (?)")) {
            insert.bindText(1, UUID.randomUUID().toString());
            insert.step();
        }
        exec(db, "INSERT INTO sample(doc) SELECT json_object('store',marker,'name','dev','score',7) FROM store");
        exec(db, "PRAGMA user_version=1");
    }

    private static void expectConstraint(SQLiteConnection db, String sql, String constraint) {
        try {
            exec(db, sql);
        } catch (RuntimeException error) {
            if (String.valueOf(error.getMessage()).contains(constraint + " constraint failed")) return;
            throw error;
        }
        throw new IllegalStateException("Missing " + constraint + " constraint");
    }

    private static void exec(SQLiteConnection db, String sql) {
        try (SQLiteStatement statement = db.prepare(sql)) {
            statement.step();
        }
    }

    private static long number(SQLiteConnection db, String sql) {
        try (SQLiteStatement statement = db.prepare(sql)) {
            require(statement.step(), "Missing number");
            return statement.getLong(0);
        }
    }

    private static String text(SQLiteConnection db, String sql) {
        try (SQLiteStatement statement = db.prepare(sql)) {
            require(statement.step(), "Missing text");
            return statement.getText(0);
        }
    }

    private static void require(boolean ok, String message) {
        if (!ok) throw new IllegalStateException(message);
    }
}
