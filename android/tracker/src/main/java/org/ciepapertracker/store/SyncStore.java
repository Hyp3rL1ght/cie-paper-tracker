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

    private static void changed(Store s) {
        s.sql("UPDATE sync_state SET generation=generation+1");
        s.checkpoint.run();
    }
}
