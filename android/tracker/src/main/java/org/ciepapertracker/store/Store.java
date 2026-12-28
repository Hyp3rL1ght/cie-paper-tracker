package org.ciepapertracker.store;

import static org.ciepapertracker.store.Domain.*;

import androidx.sqlite.SQLiteConnection;
import androidx.sqlite.SQLiteStatement;
import androidx.sqlite.driver.bundled.BundledSQLiteDriver;
import com.google.gson.*;
import java.util.*;

final class Store implements AutoCloseable {
    final SQLiteConnection db;
    final Set<String> touched = new LinkedHashSet<>();
    Runnable checkpoint = () -> {};
    Store(String path) {
        db = new BundledSQLiteDriver().open(path);
        try {
            sql("PRAGMA foreign_keys=ON");
            sql("PRAGMA recursive_triggers=ON");
            sql("PRAGMA synchronous=FULL");
            sql("PRAGMA busy_timeout=5000");
            sql("BEGIN IMMEDIATE");
            if ("0".equals(one("PRAGMA user_version"))) {
                check("0".equals(one("SELECT count(*) FROM sqlite_master")), "Unexpected database");
                create();
                initialize(true, uid());
                sql("PRAGMA user_version=1");
            }
            if ("1".equals(one("PRAGMA user_version"))) {
                verify();
                sql("CREATE TABLE sync_baseline(singleton INTEGER PRIMARY KEY CHECK(singleton=1),scope TEXT NOT NULL,cursor INTEGER NOT NULL,records TEXT NOT NULL)");
                sql("PRAGMA user_version=2");
            }
            if ("2".equals(one("PRAGMA user_version"))) {
                verify();
                Delivery.migrate(this);
                sql("PRAGMA user_version=3");
            }
            check("3".equals(one("PRAGMA user_version")), "Unsupported Android database version");
            verify();
            Delivery.verify(this);
            sql("COMMIT");
        } catch (RuntimeException e) {
            close();
            throw e;
        }
    }
    public void close() {
        db.close();
    }
    SQLiteStatement stmt(String query, String... args) {
        SQLiteStatement s = db.prepare(query);
        for (int i = 0; i < args.length; i++) s.bindText(i + 1, args[i]);
        return s;
    }
    void sql(String query, String... args) {
        try (SQLiteStatement s = stmt(query, args)) {
            while (s.step()) {
            }
        }
    }
    String one(String query, String... args) {
        try (SQLiteStatement s = stmt(query, args)) {
            return s.step() ? s.getText(0) : null;
        }
    }
    JsonArray rows(String query, String... args) {
        JsonArray result = new JsonArray();
        try (SQLiteStatement s = stmt(query, args)) {
            while (s.step()) result.add(parse(s.getText(0)));
        }
        return result;
    }
    void create() {
        for (String t : TABLES) {
            String p = parent(t);
            sql("CREATE TABLE " + t
                + ("(id TEXT PRIMARY KEY NOT NULL,doc TEXT NOT NULL CHECK(json_valid(doc) AND "
                   + "id=json_extract(doc,'$.id'))")
                + (p == null ? ""
                             : ",parent TEXT GENERATED ALWAYS AS (json_extract(doc,'$." + key(t)
                            + "')) STORED NOT NULL REFERENCES " + p + "(id)")
                + ")");
            String keys = uniqueFields(t);
            if (!keys.isEmpty()) {
                StringBuilder index = new StringBuilder();
                for (String k : keys.split(" ")) {
                    if (index.length() > 0)
                        index.append(",");
                    index.append("json_extract(doc,'$.").append(k).append("') COLLATE NOCASE");
                }
                sql("CREATE UNIQUE INDEX unique_" + t + " ON " + t + "(" + index + ")");
            }
        }
        sql("CREATE TABLE sync_state(singleton INTEGER PRIMARY KEY CHECK(singleton=1),device TEXT,workspace "
            + "TEXT,activation TEXT,generation INTEGER,seeded INTEGER)");
        sql("INSERT INTO sync_state VALUES(1,?,?,?,0,0)", uid(), uid(), uid());
        sql("CREATE TABLE sync_records(kind TEXT,id TEXT,doc TEXT NOT NULL,PRIMARY KEY(kind,id))");
        sql("CREATE TABLE sync_outbox(operation TEXT PRIMARY KEY NOT NULL,doc TEXT NOT NULL)");
        sql("CREATE TABLE device_settings(name TEXT PRIMARY KEY,value TEXT)");
        for (String action : new String[] {"UPDATE", "DELETE"})
            sql("CREATE TRIGGER protect_" + action + " BEFORE " + action
                + (" ON sync_outbox WHEN (SELECT activation FROM sync_state)<>'' BEGIN SELECT "
                   + "RAISE(ABORT,'Immutable operation'); END"));
    }
    void initialize(boolean seeded, String workspace) {
        sql("UPDATE sync_state SET workspace=?,activation=?,seeded=?", workspace, uid(), seeded ? "1" : "0");
        if (seeded)
            for (int i = 0; i < CODES.length; i++) {
                JsonObject d = new JsonObject();
                d.addProperty("id", SEEDS[i]);
                d.addProperty("name", NAMES[i]);
                d.addProperty("code", CODES[i]);
                sql("INSERT INTO subjects VALUES(?,?)", SEEDS[i], JSON.toJson(d));
                record
                ("subjects", SEEDS[i], 1, false, null);
            }
    }
    void clear(boolean seeded, String workspace) {
        for (int i = TABLES.length - 1; i >= 0; i--) sql("DELETE FROM " + TABLES[i]);
        sql("UPDATE sync_state SET activation=''");
        Delivery.clear(this);
        sql("DELETE FROM sync_outbox");
        sql("DELETE FROM sync_records");
        sql("DELETE FROM sync_baseline");
        initialize(seeded, workspace);
    }
    void verify() {
        check("ok".equals(one("PRAGMA integrity_check")) && one("PRAGMA foreign_key_check") == null,
            "SQLite integrity failure");
        uuid(activation());
        check(
            one("SELECT 1 FROM sync_records r LEFT JOIN sync_outbox o ON "
                + "o.operation=json_extract(r.doc,'$.last') WHERE json_extract(r.doc,'$.last') IS NOT NULL "
                + "AND (o.doc IS NULL OR json_extract(o.doc,'$.revision')<>json_extract(r.doc,'$.revision') "
                + "OR json_extract(o.doc,'$.table')<>r.kind OR json_extract(o.doc,'$.id')<>r.id)")
                == null,
            "Inconsistent pending history");
        for (String t : TABLES)
            check(one("SELECT 1 FROM " + t
                          + (" d LEFT JOIN sync_records r ON r.kind=? AND d.id=r.id WHERE r.doc IS NULL OR "
                             + "json_extract(r.doc,'$.deleted')"),
                      t)
                    == null,
                "Missing record revision");
    }
    String activation() {
        return one("SELECT activation FROM sync_state");
    }
    long generation() {
        return Long.parseLong(one("SELECT generation FROM sync_state"));
    }
    JsonObject tables() {
        JsonObject o = new JsonObject();
        for (String t : TABLES) o.add(t, rows("SELECT doc FROM " + t + " ORDER BY rowid"));
        return o;
    }
    JsonObject doc(String t, String id) {
        if (!t.equals("attachments")) kind(t);
        String raw = one("SELECT doc FROM " + t + " WHERE id=?", id);
        return raw == null ? null : parse(raw);
    }
    JsonObject meta(String t, String id) {
        String raw = one("SELECT doc FROM sync_records WHERE kind=? AND id=?", t, id);
        return raw == null ? null : parse(raw);
    }
    int revision(String t, String id) {
        JsonObject r = meta(t, id);
        return r == null ? 0 : r.get("revision").getAsInt();
    }
    void record(String t, String id, int revision, boolean deleted, String operation) {
        JsonObject r = new JsonObject();
        r.addProperty("table", t);
        r.addProperty("id", id);
        r.addProperty("revision", revision);
        r.addProperty("deleted", deleted);
        r.addProperty("last", operation);
        JsonObject prior = meta(t,id);
        r.add("baseRevision", prior == null ? new JsonPrimitive(0) : prior.get("baseRevision"));
        r.add("base", prior == null ? JsonNull.INSTANCE : prior.get("base"));
        sql("INSERT OR REPLACE INTO sync_records VALUES(?,?,?)", t, id, JSON.toJson(r));
    }
    static String uniqueFields(String table) {
        return switch (table) {
            case "topics" -> "subject version name";
            case "thresholds" -> "paper";
            default -> identity(table);
        };
    }

    void dependency(Set<String> deps, String t, String id) {
        SyncConflicts.requireEditable(this, t, id);
        JsonObject r = meta(t, id);
        check(r != null && !r.get("deleted").getAsBoolean(), "Missing " + t + " parent");
        if (!missing(r, "last"))
            deps.add(string(r, "last"));
    }
    void links(String t, String id, JsonObject old, JsonObject next, Set<String> deps) {
        boolean changing = next == null;
        if (old != null && next != null && !identity(t).isEmpty())
            for (String k : identity(t).split(" ")) changing |= !old.get(k).equals(next.get(k));
        if (changing) {
            if (t.equals("topics"))
                check(one("SELECT 1 FROM attempts,json_each(doc,'$.rows') q WHERE "
                          + "json_extract(q.value,'$.topic')=?",
                          id)
                        == null,
                    "Topic has linked questions");
            for (String child : TABLES)
                if (t.equals(parent(child)))
                    check(one("SELECT 1 FROM " + child + " WHERE parent=?", id) == null,
                        "Record has linked children");
        }
        if (next == null)
            return;
        if (parent(t) != null)
            dependency(deps, parent(t), string(next, key(t)));
        if (t.equals("attempts")) {
            String subject =
                one("SELECT c.parent FROM papers p JOIN components c ON p.parent=c.id WHERE p.id=?",
                    string(next, "paper"));
            for (JsonElement e : next.getAsJsonArray("rows")) {
                JsonObject r = e.getAsJsonObject();
                if (missing(r, "topic"))
                    continue;
                String topic = string(r, "topic");
                check(subject != null && subject.equals(one("SELECT parent FROM topics WHERE id=?", topic)),
                    "Topic must match paper subject");
                dependency(deps, "topics", topic);
            }
        }
    }
    // Caller owns the transaction. The ordered pending log also serves as local history.
    boolean change(String t, String id, JsonObject next, String group, String op) {
        return change(t, id, next, group, op, false);
    }
    boolean change(String t, String id, JsonObject next, String group, String op, boolean pdfReviewed) {
        check(!pdfReviewed || t.equals("attachments") && next == null, "Invalid PDF review");
        SyncConflicts.requireEditable(this, t, id);
        JsonObject old = doc(t, uuid(id)), prior = meta(t, id);
        if (next != null) {
            validate(t, next);
            check(id.equals(string(next, "id")), "Record ID mismatch");
            check(old != null || prior == null, "Deleted identity " + id);
            if (next.equals(old))
                return false;
        } else
            check(old != null, "Record no longer exists");
        Set<String> deps = new LinkedHashSet<>();
        links(t, id, old, next, deps);
        touched.add(id);
        int revision = revision(t, id) + 1;
        if (next == null)
            sql("DELETE FROM " + t + " WHERE id=?", id);
        else
            sql("INSERT INTO " + t + "(id,doc) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET doc=excluded.doc",
                id, JSON.toJson(next));
        checkpoint.run();
        record
        (t, id, revision, next == null, op);
        checkpoint.run();
        JsonObject entry = new JsonObject();
        entry.addProperty("operation", uuid(op));
        entry.addProperty("transaction", uuid(group));
        entry.addProperty("table", t);
        entry.addProperty("id", id);
        entry.addProperty("revision", revision);
        entry.addProperty("action", next == null ? "delete" : old == null ? "create" : "update");
        entry.add("baseRevision", meta(t,id).get("baseRevision"));
        entry.add("base", meta(t,id).get("base"));
        entry.add("document", next);
        entry.add("predecessor", prior == null ? JsonNull.INSTANCE : prior.get("last"));
        entry.add("dependencies", JSON.toJsonTree(deps));
        entry.addProperty("state", "pending");
        entry.addProperty("retries", 0);
        if (pdfReviewed) entry.addProperty("pdfReviewed", true);
        sql("INSERT INTO sync_outbox VALUES(?,?)", op, JSON.toJson(entry));
        Delivery.pending(this, op, entry.get("baseRevision").getAsString());
        checkpoint.run();
        return true;
    }
    JsonObject impact(String id, String group) {
        return impact(id, group, false);
    }
    JsonObject impact(String id, String group, boolean pdfReviewed) {
        check(doc("papers", id) != null, "Paper missing");
        JsonObject impact = new JsonObject();
        StringBuilder token = new StringBuilder(activation()).append(id).append(revision("papers", id));
        int drafts = 0, done = 0, questions = 0, mistakes = 0;
        for (String t : new String[] {"attempts", "thresholds", "attachments"}) {
            JsonArray children = rows("SELECT doc FROM " + t + " WHERE parent=? ORDER BY id", id);
            if (!t.equals("attempts"))
                impact.addProperty(t, children.size());
            for (JsonElement e : children) {
                JsonObject d = e.getAsJsonObject();
                String child = string(d, "id");
                token.append(t).append(child).append(revision(t, child));
                if (t.equals("attempts")) {
                    if (string(d, "status").equals("Draft"))
                        drafts++;
                    else
                        done++;
                    for (JsonElement row : d.getAsJsonArray("rows")) {
                        questions++;
                        JsonObject r = row.getAsJsonObject();
                        if (!missing(r, "category") || !string(r, "note").isEmpty())
                            mistakes++;
                    }
                }
                if (group != null)
                    change(t, child, null, group, uid(), pdfReviewed && t.equals("attachments"));
            }
        }
        impact.addProperty("completed", done);
        impact.addProperty("drafts", drafts);
        impact.addProperty("questions", questions);
        impact.addProperty("mistakes", mistakes);
        impact.addProperty("revision", Transfer.hash(token.toString()));
        return impact;
    }
}
