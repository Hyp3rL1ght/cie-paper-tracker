package org.ciepapertracker.store;
import static org.ciepapertracker.store.Domain.*;

import com.google.gson.*;
import java.io.*;
import java.util.*;

public final class Bootstrap {
    private Bootstrap() {}
    public record State(
        String activation, long generation, String device, JsonObject scope, boolean fresh, long cursor) {}
    public static State state(Tracker tracker) {
        synchronized (tracker) {
            Store s = tracker.s;
            String scope = s.one("SELECT scope FROM sync_baseline");
            boolean fresh = false;
            if (scope == null && "1".equals(s.one("SELECT seeded FROM sync_state"))
                && s.one("SELECT 1 FROM sync_outbox") == null) {
                try (Store initial = new Store(":memory:")) {
                    String query = "SELECT doc FROM sync_records ORDER BY kind,id";
                    fresh = s.tables().equals(initial.tables()) && s.rows(query).equals(initial.rows(query));
                }
            }
            return new State(s.activation(), s.generation(), s.one("SELECT device FROM sync_state"),
                scope == null ? null : parse(scope), fresh,
                Long.parseLong(s.one("SELECT applied_cursor FROM sync_state")));
        }
    }
    public static boolean ownsHistory(Tracker tracker) {
        synchronized (tracker) {
            return tracker.s.one("SELECT 1 FROM sync_state WHERE device=history_source") != null;
        }
    }

    static void install(Store s, JsonObject scope, long cursor, JsonArray rows) {
        uuid(string(scope, "dataset"));
        uuid(string(scope, "epoch"));
        fields(scope, "environment deployment endpoint dataset epoch protocol");
        check("dev".equals(string(scope, "environment")) && scope.get("protocol").getAsInt() == 1
                && cursor >= 0 && cursor <= SyncContract.SAFE,
            "Invalid scope");
        Set<Long> seen = new HashSet<>();
        long high = 0;
        for (JsonElement item : rows) {
            JsonObject row = item.getAsJsonObject();
            fields(row, "table id revision deleted parent sequence document");
            String t = string(row, "table"), id = uuid(string(row, "id"));
            if (!t.equals("attachments"))
                kind(t);
            long revision = SyncContract.counter(row.get("revision"));
            check(revision <= Integer.MAX_VALUE, "Invalid baseline revision");
            int rev = (int)revision;
            long seq = SyncContract.counter(row.get("sequence"));
            bool(row, "deleted", true);
            boolean deleted = row.get("deleted").getAsBoolean();
            check(seq > 0 && seq <= cursor && seen.add(seq) && rev > 0 && s.meta(t, id) == null,
                "Invalid baseline");
            high = Math.max(high, seq);
            JsonElement value = row.get("document");
            check(value.isJsonNull() == deleted, "Invalid deletion");
            if (parent(t) != null)
                uuid(string(row, "parent"));
            else
                check(missing(row, "parent"), "Unexpected parent");
            if (!deleted) {
                JsonObject d = value.getAsJsonObject();
                check(id.equals(string(d, "id"))
                        && (parent(t) == null || string(d, key(t)).equals(string(row, "parent"))),
                    "Identity mismatch");
                if (t.equals("attachments")) {
                    fields(d, "id paper name role digest");
                    text(d, "name");
                    check(string(d, "role").matches("Question paper|Mark scheme|Completed work")
                            && string(d, "digest").matches("[0-9a-f]{64}"),
                        "Invalid attachment");
                } else
                    Domain.validate(t, d);
                s.links(t, id, null, d, new HashSet<>());
                s.sql("INSERT INTO " + t + "(id,doc) VALUES(?,?)", id, JSON.toJson(d));
            }
            s.record(t, id, rev, deleted, null);
            JsonObject r = s.meta(t, id);
            r.addProperty("baseRevision", rev);
            r.add("base", value);
            s.sql("UPDATE sync_records SET doc=? WHERE kind=? AND id=?", JSON.toJson(r), t, id);
        }
        check(high == cursor, "Incomplete baseline");
        s.sql("INSERT INTO sync_baseline VALUES(1,?,?,?)", JSON.toJson(scope), Long.toString(cursor),
            JSON.toJson(rows));
        Delivery.anchor(s, rows, Long.toString(cursor));
        s.verify();
    }
    public static void validate(File file, JsonObject scope, long cursor, JsonArray rows) {
        try (Store stage = new Store(file.getAbsolutePath())) {
            stage.clear(false, uid());
            install(stage, scope, cursor, rows);
        } finally {
            file.delete();
        }
    }
    public static String activate(
        Tracker tracker, State expected, JsonObject scope, long cursor, JsonArray rows) throws IOException {
        synchronized (tracker) {
            SyncRunner.GATE.lock();
            try {
                SyncRunner.idle();
                return activateLocked(tracker, expected, scope, cursor, rows);
            } finally {
                SyncRunner.GATE.unlock();
            }
        }
    }

    private static String activateLocked(
        Tracker tracker, State expected, JsonObject scope, long cursor, JsonArray rows) throws IOException {
        Store s = tracker.s;
        s.sql("BEGIN IMMEDIATE");
        try {
            check(expected.fresh() && expected.equals(state(tracker)), "Workspace changed");
            tracker.protect();
            s.clear(false, uid());
            install(s, scope, cursor, rows);
            s.sql("UPDATE sync_state SET generation=generation+1");
            String activation = s.activation();
            s.sql("COMMIT");
            tracker.discard();
            return activation;
        } catch (IOException | RuntimeException | Error e) {
            s.sql("ROLLBACK");
            throw e;
        }
    }
}
