package org.ciepapertracker.store;

import com.google.gson.*;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.*;

import static org.ciepapertracker.store.Domain.*;

/** Durable outgoing custody. No transaction in this class spans a network request. */
final class SyncStore {
    private static final int MAX_BYTES = 16 * 1024 * 1024;
    private static final int MAX_OPERATIONS = 50_000;
    private final Tracker tracker;
    private final SyncRunner run;
    private final JsonObject scope;
    private final String source;

    record Frozen(String transaction, String logical, String fingerprint) {
        JsonObject payload() throws IOException {
            return SyncContract.parse(logical.getBytes(StandardCharsets.UTF_8))
                .getAsJsonObject().getAsJsonObject("payload");
        }
    }

    SyncStore(Tracker tracker, SyncRunner run, JsonObject scope, String source) {
        this.tracker = tracker;
        this.run = run;
        this.scope = scope.deepCopy();
        this.source = uuid(source);
    }

    @FunctionalInterface
    private interface Transaction<T> {
        T execute(Store s) throws IOException;
    }

    private <T> T transact(Transaction<T> task) throws IOException {
        synchronized (tracker) {
            SyncRunner.GATE.lock();
            try {
                Store s = tracker.s;
                run.requireOwner(s);
                s.sql("BEGIN IMMEDIATE");
                try {
                    run.requireOwner(s);
                    String baseline = s.one("SELECT scope FROM sync_baseline");
                    check(baseline != null && scope.equals(parse(baseline))
                        && source.equals(s.one("SELECT device FROM sync_state"))
                        && source.equals(s.one("SELECT history_source FROM sync_state")),
                        "Workspace or pending identity changed. Preserve recovery before reconnecting.");
                    T result = task.execute(s);
                    s.sql("COMMIT");
                    return result;
                } catch (IOException | RuntimeException | Error error) {
                    try {
                        s.sql("ROLLBACK");
                    } catch (RuntimeException rollback) {
                        error.addSuppressed(rollback);
                    }
                    throw error;
                }
            } finally {
                SyncRunner.GATE.unlock();
            }
        }
    }

    List<Frozen> frozen() throws IOException {
        return transact(s -> {
            List<Frozen> result = new ArrayList<>();
            try (var statement = s.stmt("SELECT tx,logical,fingerprint FROM sync_frozen ORDER BY rowid")) {
                while (statement.step())
                    result.add(new Frozen(statement.getText(0), statement.getText(1), statement.getText(2)));
            }
            return List.copyOf(result);
        });
    }

    Frozen freeze(String transaction) throws IOException {
        return transact(s -> {
            uuid(transaction);
            JsonArray group = s.rows("SELECT json_object('entry',json(o.doc),'state',d.state)"
                + " FROM sync_outbox o JOIN sync_delivery d USING(operation)"
                + " WHERE json_extract(o.doc,'$.transaction')=? ORDER BY o.rowid", transaction);
            check(!group.isEmpty(), "Missing operation group");
            check(group.size() <= MAX_OPERATIONS, "Group exceeds the transfer limit.");
            JsonArray operations = new JsonArray();
            Map<String, Long> bases = new LinkedHashMap<>();
            for (JsonElement row : group) {
                JsonObject pair = row.getAsJsonObject();
                JsonObject op = pair.getAsJsonObject("entry");
                String id = string(op, "operation"), table = string(op, "table");
                if (!string(pair, "state").equals("pending"))
                    return null;
                // Reviewed cascades are admitted separately, when their review can be frozen too.
                if (table.equals("attachments") || table.equals("papers") && string(op, "action").equals("delete"))
                    return null;
                long base = SyncContract.counter(op.get("baseRevision"));
                if (!missing(op, "predecessor")) {
                    JsonObject receipt = acknowledged(s, string(op, "predecessor"));
                    if (receipt == null)
                        return null;
                    check(op.get("table").equals(receipt.get("table"))
                        && op.get("id").equals(receipt.get("id")), "Predecessor identity mismatch");
                    base = SyncContract.counter(receipt.get("revision"));
                }
                for (JsonElement dependency : op.getAsJsonArray("dependencies"))
                    if (!bases.containsKey(dependency.getAsString())
                        && acknowledged(s, dependency.getAsString()) == null)
                        return null;
                op.addProperty("baseRevision", base);
                for (String field : List.of("transaction", "revision", "base", "state", "retries"))
                    op.remove(field);
                operations.add(op);
                bases.put(id, base);
            }
            JsonObject payload = new JsonObject();
            payload.addProperty("transaction", transaction);
            payload.add("operations", operations);
            payload.add("review", JsonNull.INSTANCE);
            byte[] bytes = SyncContract.logical("push", scope, source, payload);
            check(bytes.length <= MAX_BYTES, "Group exceeds the transfer limit.");
            Frozen frozen = new Frozen(transaction, new String(bytes, StandardCharsets.UTF_8),
                SyncContract.fingerprint(bytes));
            s.sql("INSERT INTO sync_frozen VALUES(?,?,?)", transaction, frozen.logical(), frozen.fingerprint());
            for (var member : bases.entrySet())
                s.sql("UPDATE sync_delivery SET state='frozen', effective_base=?, error=NULL WHERE operation=?",
                    Long.toString(member.getValue()), member.getKey());
            changed(s);
            return frozen;
        });
    }

    long cursor() throws IOException {
        return transact(s -> Long.parseLong(s.one("SELECT applied_cursor FROM sync_state")));
    }

    List<String> readyCandidates() throws IOException {
        return transact(s -> {
            List<String> result = new ArrayList<>();
            try (var rows = s.stmt("SELECT json_extract(o.doc,'$.transaction')"
                     + " FROM sync_outbox o JOIN sync_delivery d USING(operation)"
                     + " WHERE d.state='pending' GROUP BY 1 ORDER BY min(o.rowid)")) {
                while (rows.step()) result.add(rows.getText(0));
            }
            return result;
        });
    }

    List<String> conflictIds(boolean unreported) throws IOException {
        return transact(s -> {
            List<String> ids = new ArrayList<>();
            try (var rows = s.stmt("SELECT id FROM sync_conflicts"
                     + " WHERE json_extract(doc,'$.reconciled') IS NOT 1"
                     + (unreported ? " AND json_extract(doc,'$.reported') IS NOT 1" : "")
                     + " ORDER BY rowid")) {
                while (rows.step()) ids.add(rows.getText(0));
            }
            return ids;
        });
    }

    JsonObject report(String id) throws IOException {
        return transact(s -> {
            JsonObject conflict = parse(s.one("SELECT doc FROM sync_conflicts WHERE id=?", uuid(id)));
            JsonObject report = new JsonObject();
            for (String key : List.of("id", "version", "reason", "operations", "evidence"))
                report.add(key, conflict.get(key));
            return report;
        });
    }

    void reported(JsonObject sent, JsonObject outcome) throws IOException {
        transact(s -> {
            String id = string(sent, "id");
            String fingerprint = SyncContract.fingerprint(SyncContract.logical("conflict-report", scope, source, sent));
            check(id.equals(string(outcome, "report")) && id.equals(string(outcome, "conflict"))
                && fingerprint.equals(string(outcome, "fingerprint"))
                && Set.of("reported", "duplicate").contains(string(outcome, "status"))
                && SyncContract.counter(outcome.get("version")) >= SyncContract.counter(sent.get("version")),
                "Conflict report was not acknowledged");
            s.sql("UPDATE sync_conflicts SET doc=json_set(doc,'$.reported',1) WHERE id=?", id);
            changed(s);
            return null;
        });
    }

    void deferred(Frozen frozen, String status) throws IOException {
        String message = switch (status) {
            case "dependency_missing" -> "Laptop dependency unavailable";
            case "invalid" -> "Laptop rejected the proposal";
            case "conflict" -> "Laptop reported a conflict";
            default -> throw new IllegalArgumentException("Invalid deferred status");
        };
        transact(s -> {
            check(frozen.fingerprint().equals(s.one("SELECT fingerprint FROM sync_frozen WHERE tx=?",
                frozen.transaction())), "Frozen request changed");
            s.sql("UPDATE sync_delivery SET error=? WHERE state='frozen' AND operation IN"
                + " (SELECT operation FROM sync_outbox WHERE json_extract(doc,'$.transaction')=?)",
                message, frozen.transaction());
            changed(s);
            return null;
        });
    }

    long remaining() throws IOException {
        return transact(s -> Delivery.outstanding(s));
    }

    private static JsonObject acknowledged(Store s, String operation) {
        String raw = s.one("SELECT receipt FROM sync_delivery WHERE operation=? AND state='acknowledged'",
            uuid(operation));
        return raw == null ? null : parse(raw);
    }

    void accept(Frozen frozen, JsonObject outcome) throws IOException {
        transact(s -> {
            check(frozen.logical().equals(s.one("SELECT logical FROM sync_frozen WHERE tx=?", frozen.transaction()))
                && frozen.fingerprint().equals(s.one("SELECT fingerprint FROM sync_frozen WHERE tx=?", frozen.transaction())),
                "Frozen request changed");
            check(Set.of("accepted", "duplicate").contains(string(outcome, "status"))
                && frozen.transaction().equals(string(outcome, "transaction"))
                && frozen.fingerprint().equals(string(outcome, "fingerprint")), "Incompatible receipt outcome");
            byte[] bytes = frozen.logical().getBytes(StandardCharsets.UTF_8);
            JsonObject payload = frozen.payload();
            check(frozen.fingerprint().equals(SyncContract.fingerprint(bytes))
                && Arrays.equals(bytes, SyncContract.logical("push", scope, source, payload))
                && frozen.transaction().equals(string(payload, "transaction")), "Invalid frozen provenance");
            JsonArray ops = payload.getAsJsonArray("operations"), receipts = outcome.getAsJsonArray("receipts");
            check(!ops.isEmpty() && ops.size() == receipts.size(), "Incomplete group receipt");
            long previousSequence = 0;
            for (int index = 0; index < ops.size(); index++) {
                JsonObject op = ops.get(index).getAsJsonObject();
                JsonObject receipt = receipts.get(index).getAsJsonObject();
                op.addProperty("transaction", frozen.transaction());
                Delivery.verifyReceipt(source, op, receipt);
                check(frozen.fingerprint().equals(string(receipt, "fingerprint")), "Receipt fingerprint mismatch");
                long base = SyncContract.counter(op.get("baseRevision"));
                long revision = SyncContract.counter(receipt.get("revision"));
                if (missing(receipt, "seq")) {
                    check(string(op, "action").equals("update") && revision >= base, "Invalid no-op receipt");
                } else {
                    long seq = SyncContract.counter(receipt.get("seq"));
                    check(seq > previousSequence && revision == base + 1, "Invalid receipt order or revision");
                    previousSequence = seq;
                }
                // An ambiguous normalized receipt needs explicit conflict preservation.
                // Until that path is wired, leave the entire original group frozen.
                check(op.get("document").equals(receipt.get("document")),
                    "Receipt differs from the frozen proposal. Recovery is preserved.");
                String table = string(op, "table"), id = string(op, "id"), operation = string(op, "operation");
                check("frozen".equals(s.one("SELECT state FROM sync_delivery WHERE operation=?", operation)),
                    "Missing frozen operation");
                JsonObject meta = s.meta(table, id);
                check(meta != null && SyncContract.counter(meta.get("baseRevision")) <= revision,
                    "Receipt would regress the acknowledged base");
                meta.addProperty("baseRevision", revision);
                meta.add("base", receipt.get("document"));
                s.sql("UPDATE sync_records SET doc=? WHERE kind=? AND id=?", JSON.toJson(meta), table, id);
                s.sql("UPDATE sync_delivery SET state='acknowledged', receipt=?, error=NULL WHERE operation=?",
                    JSON.toJson(receipt), operation);
                s.checkpoint.run();
            }
            s.sql("DELETE FROM sync_frozen WHERE tx=?", frozen.transaction());
            changed(s);
            return null;
        });
    }

    static final class NeedsReview extends IOException {
        NeedsReview() {
            super("Remote changes need conflict preservation before this group can advance.");
        }
    }

    void pullClean(JsonObject group, long through) throws IOException {
        transact(s -> {
            applyGroup(s, group, through, true);
            return null;
        });
    }

    /** Attempt the visible projection first. Only valid remote history can become evidence. */
    boolean pull(JsonObject group, long through) throws IOException {
        return transact(s -> {
            s.sql("SAVEPOINT project");
            try {
                applyGroup(s, group, through, true);
                s.sql("RELEASE project");
                return true;
            } catch (NeedsReview conflict) {
                s.sql("ROLLBACK TO project");
                s.sql("RELEASE project");
                SyncConflicts.preserve(s, scope, source, group);
                applyGroup(s, group, through, false);
                return false;
            }
        });
    }

    private void applyGroup(Store s, JsonObject group, long through, boolean visible) throws IOException {
        fields(group, "source transaction after next entries");
        String origin = string(group, "source"), transaction = uuid(string(group, "transaction"));
        if (!origin.equals("laptop"))
            uuid(origin);
        long cursor = Long.parseLong(s.one("SELECT applied_cursor FROM sync_state"));
        long after = SyncContract.counter(group.get("after"));
        long next = SyncContract.counter(group.get("next"));
        JsonArray entries = group.getAsJsonArray("entries");
        check(after == cursor && next > after && next <= through && through <= SyncContract.SAFE
            && !entries.isEmpty() && entries.size() <= MAX_OPERATIONS, "Invalid remote group boundary");
        if (origin.equals(source)) {
            long expected = Long.parseLong(s.one("SELECT count(*) FROM sync_delivery"
                + " WHERE state='acknowledged' AND json_extract(receipt,'$.transaction')=?"
                + " AND json_extract(receipt,'$.seq') IS NOT NULL", transaction));
            check(expected == entries.size(), "Incomplete remote echo group");
        }
        Set<String> operations = new HashSet<>();
        long sequence = after;
        for (JsonElement item : entries) {
            JsonObject entry = item.getAsJsonObject();
            long current = SyncContract.counter(entry.get("sequence"));
            check(current > sequence && current <= next
                && operations.add(uuid(string(entry, "operation"))), "Invalid remote sequence");
            pullEntry(s, entry, origin, transaction, current, visible);
            sequence = current;
        }
        check(sequence == next, "Incomplete remote group");
        s.sql("UPDATE sync_state SET applied_cursor=?", Long.toString(next));
        changed(s);
    }

    private void pullEntry(Store s, JsonObject entry, String origin, String transaction, long sequence, boolean visible)
            throws IOException {
        fields(entry, "sequence operation table id revision action document");
        String t = string(entry, "table"), id = uuid(string(entry, "id")), op = string(entry, "operation");
        if (!t.equals("attachments"))
            kind(t);
        String action = string(entry, "action");
        long revision = SyncContract.counter(entry.get("revision"));
        String raw = s.one("SELECT doc FROM sync_remote_records WHERE kind=? AND id=?", t, id);
        JsonObject remote = raw == null ? null : parse(raw);
        long previous = remote == null ? 0 : SyncContract.counter(remote.get("revision"));
        boolean deleted = remote != null && remote.get("deleted").getAsBoolean();
        check(revision == previous + 1 && switch (action) {
            case "baseline" -> remote == null && origin.equals("laptop");
            case "create" -> remote == null;
            case "recover" -> deleted && origin.equals("laptop");
            case "update", "delete" -> remote != null && !deleted;
            default -> false;
        }, "Invalid remote record history");
        JsonElement value = entry.get("document");
        Delivery.document(t, id, value);
        check(value.isJsonNull() == action.equals("delete"), "Remote document and action disagree");
        JsonObject document = value.isJsonNull() ? null : value.getAsJsonObject();
        checkRemoteLinks(s, t, id, document);
        check(document == null || SyncConflicts.collision(s, t, id, document, true) == null,
            "Duplicate key in remote history");
        JsonObject meta = s.meta(t, id);
        long base = meta == null ? 0 : SyncContract.counter(meta.get("baseRevision"));
        if (origin.equals(source)) {
            JsonObject receipt = acknowledged(s, op);
            check(receipt != null && transaction.equals(string(receipt, "transaction"))
                && t.equals(string(receipt, "table")) && id.equals(string(receipt, "id"))
                && revision == SyncContract.counter(receipt.get("revision"))
                && sequence == SyncContract.counter(receipt.get("seq"))
                && value.equals(receipt.get("document")), "Remote echo lacks an identical durable receipt");
        }
        if (base == revision)
            check(meta.get("base").equals(value), "Remote history contradicts acknowledged base");
        if (!visible && meta == null)
            s.record(t, id, 1, true, null);
        if (visible && base < revision) {
            if (s.one("SELECT 1 FROM sync_outbox o JOIN sync_delivery d USING(operation)"
                    + " WHERE json_extract(o.doc,'$.table')=? AND json_extract(o.doc,'$.id')=?"
                    + " AND d.state NOT IN ('acknowledged','resolved') LIMIT 1", t, id) != null)
                throw new NeedsReview();
            if (SyncConflicts.locked(s, t, id)
                || document != null && SyncConflicts.collision(s, t, id, document, false) != null)
                throw new NeedsReview();
            try {
                s.links(t, id, s.doc(t, id), document, new HashSet<>());
            } catch (IllegalArgumentException incompatibleWorkingLinks) {
                throw new NeedsReview();
            }
            if (document == null)
                s.sql("DELETE FROM " + t + " WHERE id=?", id);
            else
                s.sql("INSERT INTO " + t + "(id,doc) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET doc=excluded.doc",
                    id, JSON.toJson(document));
            s.record(t, id, Math.addExact(s.revision(t, id), 1), document == null, null);
            meta = s.meta(t, id);
            meta.addProperty("baseRevision", revision);
            meta.add("base", value);
            s.sql("UPDATE sync_records SET doc=? WHERE kind=? AND id=?", JSON.toJson(meta), t, id);
        }
        JsonObject version = new JsonObject();
        version.addProperty("table", t);
        version.addProperty("id", id);
        version.addProperty("sequence", sequence);
        version.addProperty("revision", revision);
        version.addProperty("deleted", document == null);
        version.add("parent", parent(t) == null ? JsonNull.INSTANCE
            : document != null ? document.get(key(t)) : remote.get("parent"));
        version.add("document", value);
        s.sql("INSERT INTO sync_remote_records VALUES(?,?,?) ON CONFLICT(kind,id) DO UPDATE SET doc=excluded.doc",
            t, id, JSON.toJson(version));
        s.checkpoint.run();
    }

    private static JsonObject remoteDocument(Store s, String table, String id) {
        String raw = s.one("SELECT doc FROM sync_remote_records WHERE kind=? AND id=?", table, id);
        JsonObject record = raw == null ? null : parse(raw);
        check(record != null && !missing(record, "document"), "Remote parent is missing");
        return record.getAsJsonObject("document");
    }

    private static void checkRemoteLinks(Store s, String table, String id, JsonObject document) {
        if (document == null) {
            for (String child : TABLES)
                if (table.equals(parent(child)))
                    check(s.one("SELECT 1 FROM sync_remote_records WHERE kind=?"
                        + " AND json_extract(doc,'$.parent')=? AND json_extract(doc,'$.deleted')=0",
                        child, id) == null, "Remote delete leaves dependent records");
            if (table.equals("topics"))
                check(s.one("SELECT 1 FROM sync_remote_records r,json_each(r.doc,'$.document.rows') q"
                    + " WHERE r.kind='attempts' AND json_extract(q.value,'$.topic')=?", id) == null,
                    "Remote topic delete leaves question references");
            return;
        }
        if (parent(table) != null)
            remoteDocument(s, parent(table), string(document, key(table)));
        if (!table.equals("attempts"))
            return;
        JsonObject paper = remoteDocument(s, "papers", string(document, "paper"));
        JsonObject component = remoteDocument(s, "components", string(paper, "component"));
        for (JsonElement member : document.getAsJsonArray("rows")) {
            JsonObject row = member.getAsJsonObject();
            if (!missing(row, "topic")) {
                JsonObject topic = remoteDocument(s, "topics", string(row, "topic"));
                check(component.get("subject").equals(topic.get("subject")), "Remote topic belongs to a different subject");
            }
        }
    }

    private static void changed(Store s) {
        s.sql("UPDATE sync_state SET generation=generation+1");
        s.checkpoint.run();
    }
}
