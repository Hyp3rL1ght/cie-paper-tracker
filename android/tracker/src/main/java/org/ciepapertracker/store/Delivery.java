package org.ciepapertracker.store;

import com.google.gson.*;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.*;

import static org.ciepapertracker.store.Domain.*;

final class Delivery {
    private Delivery() {}

    static void migrate(Store s) {
        s.sql("ALTER TABLE sync_state ADD COLUMN applied_cursor INTEGER NOT NULL DEFAULT 0 CHECK(applied_cursor>=0)");
        s.sql("ALTER TABLE sync_state ADD COLUMN last_success TEXT");
        s.sql("ALTER TABLE sync_state ADD COLUMN history_source TEXT");
        s.sql("UPDATE sync_state SET history_source=device");
        s.sql("CREATE TABLE sync_remote_records(kind TEXT,id TEXT,doc TEXT NOT NULL CHECK(json_valid(doc)),"
            + "PRIMARY KEY(kind,id))");
        s.sql("CREATE TABLE sync_delivery(operation TEXT PRIMARY KEY NOT NULL REFERENCES sync_outbox(operation),"
            + "state TEXT NOT NULL CHECK(state IN ('pending','blocked','frozen','acknowledged','conflicted','resolved')),"
            + "effective_base INTEGER NOT NULL CHECK(effective_base>=0),"
            + "error TEXT,receipt TEXT CHECK(receipt IS NULL OR json_valid(receipt)))");
        s.sql("CREATE TABLE sync_frozen(tx TEXT PRIMARY KEY NOT NULL,logical TEXT NOT NULL,fingerprint TEXT NOT NULL)");
        s.sql("CREATE TABLE sync_conflicts(id TEXT PRIMARY KEY NOT NULL,doc TEXT NOT NULL CHECK(json_valid(doc)))");
        s.sql("CREATE TRIGGER no_replace_outbox BEFORE INSERT ON sync_outbox "
            + "WHEN EXISTS(SELECT 1 FROM sync_outbox WHERE operation=NEW.operation) "
            + "BEGIN SELECT RAISE(ABORT,'Immutable operation'); END");
        s.sql("INSERT INTO sync_delivery(operation,state,effective_base) "
            + "SELECT operation,'pending',json_extract(doc,'$.baseRevision') FROM sync_outbox");
        String baseline = s.one("SELECT records FROM sync_baseline");
        if (baseline != null)
            anchor(s, JSON.fromJson(baseline, JsonArray.class), s.one("SELECT cursor FROM sync_baseline"));
    }

    static void anchor(Store s, JsonArray rows, String cursor) {
        for (JsonElement item : rows) remote(s, item.getAsJsonObject());
        s.sql("UPDATE sync_state SET applied_cursor=?", cursor);
    }

    static void remote(Store s, JsonObject row) {
        s.sql("INSERT INTO sync_remote_records VALUES(?,?,?)",
            string(row, "table"), string(row, "id"), JSON.toJson(row));
    }

    static void clear(Store s) {
        for (String table : List.of("sync_delivery", "sync_remote_records", "sync_frozen", "sync_conflicts"))
            s.sql("DELETE FROM " + table);
        s.sql("UPDATE sync_state SET applied_cursor=0,last_success=NULL,history_source=device");
    }

    static void pending(Store s, String operation, String base) {
        s.sql("INSERT INTO sync_delivery(operation,state,effective_base) VALUES(?,'pending',?)", operation, base);
    }

    static long outstanding(Store s) {
        return Long.parseLong(s.one("SELECT count(*) FROM sync_delivery WHERE state NOT IN ('acknowledged','resolved')"));
    }

    static JsonObject exportState(Store s) {
        JsonObject state = new JsonObject();
        state.addProperty("source", s.one("SELECT history_source FROM sync_state"));
        state.addProperty("appliedCursor", Long.parseLong(s.one("SELECT applied_cursor FROM sync_state")));
        state.addProperty("lastSuccess", s.one("SELECT last_success FROM sync_state WHERE last_success IS NOT NULL"));
        state.addProperty("outstanding", outstanding(s));
        state.add("remote", s.rows("SELECT doc FROM sync_remote_records ORDER BY kind,id"));
        state.add("delivery", s.rows("SELECT json_object('operation',operation,'state',state,"
            + "'effectiveBase',effective_base,'error',error,'receipt',json(receipt)) FROM sync_delivery ORDER BY operation"));
        state.add("frozen", s.rows("SELECT json_object('transaction',tx,'logical',logical,'fingerprint',fingerprint)"
            + " FROM sync_frozen ORDER BY tx"));
        state.add("conflicts", s.rows("SELECT doc FROM sync_conflicts ORDER BY id"));
        return state;
    }

    static void restoreState(Store s, JsonObject state) {
        s.sql("UPDATE sync_state SET history_source=?", uuid(string(state, "source")));
        s.sql("DELETE FROM sync_remote_records");
        anchor(s, state.getAsJsonArray("remote"), Long.toString(SyncContract.counter(state.get("appliedCursor"))));
        if (!missing(state, "lastSuccess"))
            s.sql("UPDATE sync_state SET last_success=?", string(state, "lastSuccess"));
        s.sql("DELETE FROM sync_delivery");
        for (JsonElement item : state.getAsJsonArray("delivery")) {
            JsonObject d = item.getAsJsonObject();
            s.sql("INSERT INTO sync_delivery VALUES(?,?,?,json_extract(?,'$.error'),json(?))",
                uuid(string(d, "operation")), string(d, "state"),
                Long.toString(SyncContract.counter(d.get("effectiveBase"))), JSON.toJson(d), JSON.toJson(d.get("receipt")));
            // SQL NULL is distinct from a JSON null receipt.
            s.sql("UPDATE sync_delivery SET receipt=NULL WHERE operation=? AND receipt='null'", string(d, "operation"));
        }
        for (JsonElement item : state.getAsJsonArray("frozen")) {
            JsonObject f = item.getAsJsonObject();
            s.sql("INSERT INTO sync_frozen VALUES(?,?,?)", uuid(string(f, "transaction")), string(f, "logical"),
                string(f, "fingerprint"));
        }
        for (JsonElement item : state.getAsJsonArray("conflicts")) {
            JsonObject c = item.getAsJsonObject();
            s.sql("INSERT INTO sync_conflicts VALUES(?,?)", uuid(string(c, "id")), JSON.toJson(c));
        }
        check(outstanding(s) == SyncContract.counter(state.get("outstanding")), "Outstanding count mismatch");
    }

    static void verify(Store s) {
        String historySource = uuid(s.one("SELECT history_source FROM sync_state"));
        check(s.one("SELECT 1 FROM sync_outbox LEFT JOIN sync_delivery USING(operation)"
            + " WHERE sync_delivery.operation IS NULL") == null, "Missing delivery record");
        check(s.one("SELECT 1 FROM sync_delivery WHERE state='acknowledged' AND receipt IS NULL") == null,
            "Missing acknowledgement receipt");
        long cursor = Long.parseLong(s.one("SELECT applied_cursor FROM sync_state"));
        long baseline = Long.parseLong(s.one("SELECT coalesce(max(cursor),0) FROM sync_baseline"));
        check(cursor >= baseline && cursor <= SyncContract.SAFE, "Invalid applied cursor");
        String scope = s.one("SELECT scope FROM sync_baseline");
        if (scope == null)
            check(cursor == 0 && s.one("SELECT 1 FROM sync_remote_records") == null
                && s.one("SELECT 1 FROM sync_frozen") == null && s.one("SELECT 1 FROM sync_conflicts") == null,
                "Sync evidence requires a baseline");
        check(s.one("SELECT 1 FROM sync_delivery d JOIN sync_outbox o USING(operation)"
            + " LEFT JOIN sync_frozen f ON f.tx=json_extract(o.doc,'$.transaction')"
            + " WHERE d.state='frozen' AND f.tx IS NULL") == null, "Missing frozen group");
        for (JsonElement item : s.rows("SELECT json_object('transaction',tx,'logical',logical,'fingerprint',"
                 + " fingerprint) FROM sync_frozen")) {
            JsonObject frozen = item.getAsJsonObject();
            byte[] raw = string(frozen, "logical").getBytes(StandardCharsets.UTF_8);
            JsonObject e;
            try {
                e = SyncContract.parse(raw).getAsJsonObject();
            } catch (IOException invalid) {
                throw new IllegalArgumentException("Invalid frozen request", invalid);
            }
            JsonObject group = e.getAsJsonObject("payload");
            String source = uuid(string(e, "source")), transaction = string(frozen, "transaction");
            check(historySource.equals(source) && parse(scope).equals(e.get("scope")) && transaction.equals(string(group, "transaction"))
                && Arrays.equals(raw, SyncContract.logical("push", e.getAsJsonObject("scope"), source, group))
                && SyncContract.fingerprint(raw).equals(string(frozen, "fingerprint")), "Invalid frozen provenance");
            JsonArray expected = s.rows("SELECT json_set(json_remove(o.doc,'$.transaction','$.revision','$.base',"
                + "'$.state','$.retries','$.pdfReviewed'),'$.baseRevision',d.effective_base) FROM sync_outbox o"
                + " JOIN sync_delivery d USING(operation)"
                + " WHERE json_extract(o.doc,'$.transaction')=? ORDER BY o.rowid", transaction);
            check(s.one("SELECT 1 FROM sync_delivery d JOIN sync_outbox o USING(operation)"
                + " WHERE json_extract(o.doc,'$.transaction')=? AND d.state!='frozen'", transaction) == null,
                "Split frozen group");
            fields(group, "transaction operations review");
            check(group.has("review") && !expected.isEmpty() && expected.equals(group.get("operations")),
                "Incomplete or altered frozen group");
        }
        verifyRemote(s, cursor, baseline);
        verifyEvidence(s, scope, historySource);
    }

    private static void verifyRemote(Store s, long cursor, long baseline) {
        check(s.one("SELECT 1 FROM sync_remote_records WHERE json_extract(doc,'$.sequence')>?+0",
                Long.toString(cursor)) == null, "Remote version beyond cursor");
        check(s.one("SELECT 1 FROM sync_baseline,json_each(records) b LEFT JOIN sync_remote_records r"
            + " ON r.kind=json_extract(b.value,'$.table') AND r.id=json_extract(b.value,'$.id')"
            + " WHERE r.doc IS NULL OR json_extract(r.doc,'$.revision')<json_extract(b.value,'$.revision')"
            + " OR (json_extract(r.doc,'$.revision')=json_extract(b.value,'$.revision')"
            + " AND json(r.doc)!=json(b.value))"
            + " OR (json_extract(r.doc,'$.revision')>json_extract(b.value,'$.revision')"
            + " AND json_extract(r.doc,'$.sequence')<=sync_baseline.cursor)") == null,
            "Remote version disagrees with baseline");
        if (cursor == baseline)
            check(s.one("SELECT count(*) FROM sync_remote_records").equals(
                s.one("SELECT coalesce(max(json_array_length(records)),0) FROM sync_baseline")),
                "Unexpected remote record at baseline cursor");
    }

    static void document(String t, String id, JsonElement value) {
        check(value != null, "Missing document field");
        if (value.isJsonNull()) return;
        JsonObject d = value.getAsJsonObject();
        check(id.equals(string(d, "id")), "Record identity mismatch");
        if (t.equals("attachments")) {
            fields(d, "id paper name role digest");
            uuid(string(d, "paper"));
            text(d, "name");
            check(string(d, "role").matches("Question paper|Mark scheme|Completed work")
                && string(d, "digest").matches("[0-9a-f]{64}"), "Invalid attachment");
        } else Domain.validate(t, d);
    }

    static void verifyProjection(Store s) {
        // Validate the remote snapshot independently of visible working relationships.
        String rawScope = s.one("SELECT scope FROM sync_baseline");
        if (rawScope != null) {
            long cursor = Long.parseLong(s.one("SELECT applied_cursor FROM sync_state"));
            JsonArray rows = new JsonArray();
            for (String t : TABLES)
                for (JsonElement row : s.rows("SELECT doc FROM sync_remote_records WHERE kind=? ORDER BY rowid", t))
                    rows.add(row);
            try (Store remote = new Store(":memory:")) {
                remote.clear(false, uid());
                Bootstrap.install(remote, parse(rawScope), cursor, rows);
            }
        }
        check(s.one("SELECT 1 FROM sync_remote_records r LEFT JOIN sync_records m USING(kind,id)"
            + " WHERE m.doc IS NULL") == null, "Missing remote record metadata");
        for (JsonElement item : s.rows("SELECT doc FROM sync_records")) {
            JsonObject meta = item.getAsJsonObject();
            String t = string(meta, "table"), id = string(meta, "id");
            String remoteRaw = s.one("SELECT doc FROM sync_remote_records WHERE kind=? AND id=?", t, id);
            JsonObject remote = remoteRaw == null ? null : parse(remoteRaw);
            long base = SyncContract.counter(meta.get("baseRevision"));
            JsonElement baseDoc = meta.get("base");
            boolean observedBase = base == 0 && baseDoc.isJsonNull()
                || remote != null && remote.get("revision").getAsLong() == base && remote.get("document").equals(baseDoc);
            if (!observedBase)
                observedBase = s.one("SELECT 1 FROM sync_delivery WHERE json_extract(receipt,'$.table')=?"
                    + " AND json_extract(receipt,'$.id')=? AND json_extract(receipt,'$.revision')=?+0"
                    + " AND receipt -> '$.document'=json(?)", t, id, Long.toString(base), JSON.toJson(baseDoc)) != null;
            if (!observedBase) {
                for (JsonElement row : s.rows("SELECT value FROM sync_baseline,json_each(records)"
                         + " WHERE json_extract(value,'$.table')=? AND json_extract(value,'$.id')=?", t, id)) {
                    JsonObject anchor = row.getAsJsonObject();
                    observedBase = anchor.get("revision").getAsLong() == base && anchor.get("document").equals(baseDoc);
                }
            }
            check(observedBase || SyncConflicts.provesBase(s, t, id, base, baseDoc),
                "Unproven acknowledged base");
            String pending = s.one("SELECT o.doc FROM sync_outbox o JOIN sync_delivery d USING(operation)"
                + " WHERE json_extract(o.doc,'$.table')=? AND json_extract(o.doc,'$.id')=?"
                + " AND d.state NOT IN ('acknowledged','resolved') ORDER BY o.rowid DESC LIMIT 1", t, id);
            JsonElement expected = pending == null ? baseDoc : parse(pending).get("document");
            JsonObject working = s.doc(t, id);
            check(meta.get("deleted").getAsBoolean() == (working == null)
                && expected.equals(working == null ? JsonNull.INSTANCE : working), "Unproven working record");
        }
    }

    private static void verifyEvidence(Store s, String scope, String source) {
        Set<String> coveredOperations = new HashSet<>();
        for (JsonElement item : s.rows("SELECT doc FROM sync_conflicts")) {
            JsonObject c = item.getAsJsonObject();
            uuid(string(c, "id"));
            check(source.equals(string(c, "source")) && parse(scope).equals(c.get("scope")) && SyncContract.counter(c.get("version")) > 0,
                "Invalid conflict provenance");
            string(c, "reason");
            JsonArray covered = c.getAsJsonArray("operations");
            check(!covered.isEmpty() && c.has("evidence") && c.get("evidence").isJsonObject(),
                "Missing conflict evidence");
            SyncConflicts.verifyEvidence(s, c);
            for (JsonElement op : covered) {
                coveredOperations.add(op.getAsString());
                check(s.one("SELECT 1 FROM sync_delivery WHERE operation=? AND state IN ('conflicted','resolved')",
                          uuid(op.getAsString())) != null, "Unknown covered operation");
            }
        }
        for (JsonElement operation : s.rows("SELECT json_object('operation',operation) FROM sync_delivery WHERE state='conflicted'")) {
            check(coveredOperations.contains(string(operation.getAsJsonObject(), "operation")), "Missing conflict evidence");
        }
        check(s.one("SELECT 1 FROM sync_delivery d JOIN sync_outbox o USING(operation)"
            + " GROUP BY json_extract(o.doc,'$.transaction') HAVING count(d.receipt)>0 AND"
            + " (count(d.receipt)!=count(*) OR count(DISTINCT json_extract(d.receipt,'$.fingerprint'))!=1)") == null,
            "Incomplete or contradictory group receipts");
        for (JsonElement item : s.rows("SELECT json_object('op',json(o.doc),'receipt',json(d.receipt))"
                 + " FROM sync_delivery d JOIN sync_outbox o USING(operation) WHERE d.receipt IS NOT NULL")) {
            JsonObject pair = item.getAsJsonObject(), op = pair.getAsJsonObject("op");
            JsonObject receipt = pair.getAsJsonObject("receipt");
            verifyReceipt(source, op, receipt);
        }
    }

    static void verifyReceipt(String source, JsonObject op, JsonObject receipt) {
        for (String field : List.of("operation", "transaction", "table", "id"))
            check(op.get(field).equals(receipt.get(field)), "Receipt identity mismatch");
        check(source.equals(string(receipt, "source"))
            && SyncContract.counter(receipt.get("revision")) > 0 && receipt.has("document")
            && receipt.has("seq") && string(receipt, "fingerprint").matches("[0-9a-f]{64}"), "Invalid receipt");
        document(string(op, "table"), string(op, "id"), receipt.get("document"));
        if (!missing(receipt, "seq")) check(SyncContract.counter(receipt.get("seq")) > 0, "Invalid receipt sequence");
    }
}
