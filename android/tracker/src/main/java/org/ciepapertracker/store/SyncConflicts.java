package org.ciepapertracker.store;

import com.google.gson.*;
import java.util.*;

import static org.ciepapertracker.store.Domain.*;

/** Preserves the working side of a rejected projection before committing remote progress. */
final class SyncConflicts {
    private SyncConflicts() {}

    private record RecordId(String table, String id) {}

    static boolean locked(Store s, String table, String id) {
        return s.one("SELECT 1 FROM sync_conflicts c,json_each(c.doc,'$.overlayRecords') r"
            + " WHERE json_extract(c.doc,'$.reconciled') IS NOT 1"
            + " AND json_extract(r.value,'$.table')=? AND json_extract(r.value,'$.id')=? LIMIT 1", table, id) != null
            || s.one("SELECT 1 FROM sync_conflicts c,json_each(c.doc,'$.evidence.records') r"
            + " WHERE json_extract(c.doc,'$.reconciled') IS NOT 1"
            + " AND json_extract(r.value,'$.table')=? AND json_extract(r.value,'$.id')=? LIMIT 1", table, id) != null;
    }

    static void requireEditable(Store s, String table, String id) {
        check(!locked(s, table, id), "Record needs sync conflict review.");
    }

    static String collision(Store s, String table, String id, JsonObject doc, boolean remote) {
        String keys = Store.uniqueFields(table);
        if (keys.isEmpty()) return null;
        String path = remote ? "$.document." : "$.";
        StringBuilder where = new StringBuilder(remote
            ? "SELECT id FROM sync_remote_records WHERE kind=? AND json_extract(doc,'$.deleted')=0 AND id<>?"
            : "SELECT id FROM " + table + " WHERE id<>?");
        List<String> args = new ArrayList<>();
        if (remote) args.add(table);
        args.add(id);
        for (String key : keys.split(" ")) {
            where.append(" AND json_extract(doc,'").append(path).append(key).append("') COLLATE NOCASE=json_extract(?,'$')");
            args.add(JSON.toJson(doc.get(key)));
        }
        return s.one(where + " LIMIT 1", args.toArray(String[]::new));
    }

    static void preserve(Store s, JsonObject scope, String source, JsonObject group) {
        JsonObject evidence = new JsonObject();
        evidence.add("incoming", group);
        preserve(s, scope, source, uid(), "Incoming group overlaps local work", group.getAsJsonArray("entries"),
            evidence, false);
    }

    static void outgoing(Store s, JsonObject scope, String source, String id, JsonObject payload,
            JsonObject outcome, boolean normalized) {
        JsonObject evidence = new JsonObject();
        evidence.add("proposal", payload);
        evidence.add("outcome", outcome);
        preserve(s, scope, source, id, normalized ? "Laptop normalized a local proposal" : "Laptop reported a conflict",
            payload.getAsJsonArray("operations"), evidence, true);
    }

    static void successors(Store s, JsonObject scope, String source, JsonArray entries, JsonObject decision) {
        JsonObject evidence = new JsonObject();
        evidence.add("reviewedDecision", decision);
        preserve(s, scope, source, uid(), "Local changes outside the reviewed decision", entries, evidence, false);
    }

    private static void preserve(Store s, JsonObject scope, String source, String conflictId, String reason,
            JsonArray entries, JsonObject evidence, boolean frozenProposal) {
        Set<RecordId> affected = new LinkedHashSet<>();
        Set<RecordId> descendantsVisited = new HashSet<>();
        for (JsonElement item : entries) {
            JsonObject e = item.getAsJsonObject();
            String t = string(e, "table"), id = uuid(string(e, "id"));
            check(Arrays.asList(TABLES).contains(t), "Invalid conflict identity");
            affected.add(new RecordId(t, id));
            if (!missing(e, "document")) {
                JsonObject proposed = e.getAsJsonObject("document");
                if (parent(t) != null)
                    addLocked(s, affected, parent(t), string(proposed, key(t)));
                if (t.equals("attempts"))
                    for (JsonElement row : proposed.getAsJsonArray("rows"))
                        if (!missing(row.getAsJsonObject(), "topic"))
                            addLocked(s, affected, "topics", string(row.getAsJsonObject(), "topic"));
                String other = collision(s, t, id, e.getAsJsonObject("document"), false);
                if (other != null) affected.add(new RecordId(t, other));
            }
            JsonObject current = s.doc(t, id);
            if (current != null && changesLinks(t, current, e.get("document")))
                children(s, new RecordId(t, id), affected, descendantsVisited);
        }

        // Index outstanding work once. Follow both atomic membership and dependency edges.
        Map<String, JsonObject> pending = new LinkedHashMap<>();
        Map<RecordId, List<String>> byRecord = new HashMap<>();
        Map<String, List<String>> byGroup = new HashMap<>(), successors = new HashMap<>();
        for (JsonElement item : s.rows("SELECT o.doc FROM sync_outbox o JOIN sync_delivery d USING(operation)"
                 + " WHERE d.state NOT IN ('acknowledged','resolved') ORDER BY o.rowid")) {
            JsonObject op = item.getAsJsonObject();
            String key = string(op, "operation");
            pending.put(key, op);
            add(byRecord, new RecordId(string(op, "table"), string(op, "id")), key);
            add(byGroup, string(op, "transaction"), key);
            if (!missing(op, "predecessor")) add(successors, string(op, "predecessor"), key);
            for (JsonElement dependency : op.getAsJsonArray("dependencies"))
                add(successors, dependency.getAsString(), key);
        }
        Set<String> covered = new HashSet<>(), groups = new HashSet<>();
        Deque<RecordId> records = new ArrayDeque<>(affected);
        Deque<String> ops = new ArrayDeque<>();
        while (!records.isEmpty() || !ops.isEmpty()) {
            while (!records.isEmpty())
                ops.addAll(byRecord.getOrDefault(records.removeFirst(), List.of()));
            if (ops.isEmpty()) break;
            String key = ops.removeFirst();
            if (!covered.add(key)) continue;
            JsonObject op = pending.get(key);
            String tx = string(op, "transaction");
            if (groups.add(tx)) ops.addAll(byGroup.get(tx));
            ops.addAll(successors.getOrDefault(key, List.of()));
            RecordId identity = new RecordId(string(op, "table"), string(op, "id"));
            if (affected.add(identity)) records.add(identity);
        }
        JsonArray identities = new JsonArray(), operationIds = new JsonArray(), history = new JsonArray();
        for (RecordId identity : affected) {
            String t = identity.table(), id = identity.id();
            JsonObject row = new JsonObject();
            row.addProperty("table", t);
            row.addProperty("id", id);
            row.add("working", s.doc(t, id));
            row.add("meta", s.meta(t, id));
            String previous = s.one("SELECT doc FROM sync_remote_records WHERE kind=? AND id=?", t, id);
            row.add("prior", previous == null ? JsonNull.INSTANCE : parse(previous));
            identities.add(row);
        }
        if (!frozenProposal && evidence.has("incoming") && extend(s, affected, covered, identities, evidence))
            return;
        check(!covered.isEmpty(), "Conflict needs local operation evidence");
        for (var entry : pending.entrySet()) {
            String id = entry.getKey();
            if (!covered.contains(id)) continue;
            if ("frozen".equals(s.one("SELECT state FROM sync_delivery WHERE operation=?", id))) {
                check(frozenProposal && string(entry.getValue(), "transaction").equals(
                    string(evidence.getAsJsonObject("proposal"), "transaction")),
                    "Recover frozen replies before preserving incoming changes");
            }
            // A server-declared conflict names only the submitted operations. Keep
            // local successors in the evidence and fenced through their dependencies.
            if (frozenProposal && "conflict".equals(string(evidence.getAsJsonObject("outcome"), "status"))
                && !string(entry.getValue(), "transaction").equals(
                    string(evidence.getAsJsonObject("proposal"), "transaction"))) {
                s.sql("UPDATE sync_delivery SET state='blocked' WHERE operation=? AND state='pending'", id);
                continue;
            }
            s.sql("UPDATE sync_delivery SET state='conflicted' WHERE operation=?", id);
            operationIds.add(id);
            history.add(entry.getValue());
        }
        evidence.add("records", identities);
        evidence.add("history", history);
        JsonObject conflict = new JsonObject();
        conflict.addProperty("id", conflictId);
        conflict.addProperty("version", 1);
        conflict.addProperty("reason", reason);
        if (frozenProposal && "conflict".equals(string(evidence.getAsJsonObject("outcome"), "status")))
            conflict.addProperty("reported", 1);
        conflict.addProperty("source", source);
        conflict.add("scope", scope);
        conflict.add("operations", operationIds);
        conflict.add("evidence", evidence);
        s.sql("INSERT INTO sync_conflicts VALUES(?,?)", conflictId, JSON.toJson(conflict));
    }

    private static boolean extend(Store s, Set<RecordId> affected, Set<String> covered,
            JsonArray records, JsonObject evidence) {
        for (JsonElement item : s.rows("SELECT doc FROM sync_conflicts"
                 + " WHERE json_extract(doc,'$.reconciled') IS NOT 1 ORDER BY rowid")) {
            JsonObject conflict = item.getAsJsonObject();
            JsonArray original = conflict.getAsJsonObject("evidence").getAsJsonArray("records");
            if (original == null) continue;
            Set<RecordId> current = new HashSet<>();
            for (JsonElement record : original) current.add(recordId(record));
            JsonArray overlay = conflict.getAsJsonArray("overlayRecords");
            if (overlay == null) overlay = new JsonArray();
            for (JsonElement record : overlay) current.add(recordId(record));
            if (Collections.disjoint(current, affected)) continue;
            Set<String> known = new HashSet<>();
            for (JsonElement id : conflict.getAsJsonArray("operations")) known.add(id.getAsString());
            if (!known.containsAll(covered)) continue;
            for (JsonElement row : records)
                if (current.add(recordId(row))) overlay.add(row);
            JsonArray groups = conflict.getAsJsonArray("overlayGroups");
            if (groups == null) groups = new JsonArray();
            groups.add(evidence.get("incoming"));
            conflict.add("overlayRecords", overlay);
            conflict.add("overlayGroups", groups);
            s.sql("UPDATE sync_conflicts SET doc=? WHERE id=?", JSON.toJson(conflict), string(conflict, "id"));
            return true;
        }
        return false;
    }

    private static RecordId recordId(JsonElement item) {
        JsonObject record = item.getAsJsonObject();
        return new RecordId(string(record, "table"), string(record, "id"));
    }

    private static void addLocked(Store s, Set<RecordId> affected, String table, String id) {
        if (locked(s, table, id)) affected.add(new RecordId(table, id));
    }

    private static <K> void add(Map<K, List<String>> index, K key, String value) {
        index.computeIfAbsent(key, ignored -> new ArrayList<>()).add(value);
    }

    private static boolean changesLinks(String table, JsonObject current, JsonElement incoming) {
        if (incoming.isJsonNull()) return true;
        String keyFields = identity(table);
        if (keyFields.isEmpty()) return false;
        for (String key : keyFields.split(" "))
            if (!current.get(key).equals(incoming.getAsJsonObject().get(key))) return true;
        return false;
    }

    private static void children(Store s, RecordId root, Set<RecordId> affected, Set<RecordId> visited) {
        // Separate from affected because an incoming child can already be listed.
        Deque<RecordId> queue = new ArrayDeque<>();
        queue.add(root);
        while (!queue.isEmpty()) {
            RecordId id = queue.removeFirst();
            if (!visited.add(id)) continue;
            affected.add(id);
            for (String child : TABLES)
                if (id.table().equals(parent(child)))
                    for (JsonElement row : s.rows("SELECT doc FROM " + child + " WHERE parent=?", id.id()))
                        queue.add(new RecordId(child, string(row.getAsJsonObject(), "id")));
            if (id.table().equals("topics"))
                for (JsonElement row : s.rows("SELECT DISTINCT a.doc FROM attempts a,json_each(a.doc,'$.rows') q"
                         + " WHERE json_extract(q.value,'$.topic')=?", id.id()))
                    queue.add(new RecordId("attempts", string(row.getAsJsonObject(), "id")));
        }
    }

    static void verifyEvidence(Store s, JsonObject conflict) {
        JsonObject evidence = conflict.getAsJsonObject("evidence");
        if (!evidence.has("records")) return; // Earlier v3 evidence.
        JsonObject incoming = evidence.getAsJsonObject("incoming");
        long cursor = Long.parseLong(s.one("SELECT applied_cursor FROM sync_state"));
        long after = incoming == null ? cursor : SyncContract.counter(incoming.get("after"));
        long next = incoming == null ? cursor : SyncContract.counter(incoming.get("next"));
        check(incoming == null || next > after && next <= cursor, "Invalid conflict cursor");
        Set<RecordId> records = new HashSet<>();
        verifyRecords(evidence.getAsJsonArray("records"), records, after);
        if (incoming != null) verifyGroup(incoming, records, after, next);
        if (conflict.has("overlayRecords") || conflict.has("overlayGroups")) {
            verifyRecords(conflict.getAsJsonArray("overlayRecords"), records, cursor);
            long previous = incoming == null ? 0 : next;
            for (JsonElement item : conflict.getAsJsonArray("overlayGroups")) {
                JsonObject overlay = item.getAsJsonObject();
                long begin = SyncContract.counter(overlay.get("after")), end = SyncContract.counter(overlay.get("next"));
                check(begin >= previous && end > begin && end <= cursor, "Invalid deferred conflict range");
                verifyGroup(overlay, records, begin, end);
                previous = end;
            }
        }
        if (evidence.has("proposal")) {
            JsonObject proposal = evidence.getAsJsonObject("proposal"), outcome = evidence.getAsJsonObject("outcome");
            String fingerprint = SyncContract.fingerprint(SyncContract.logical("push",
                conflict.getAsJsonObject("scope"), string(conflict, "source"), proposal));
            check(fingerprint.equals(string(outcome, "fingerprint"))
                && string(proposal, "transaction").equals(string(outcome, "transaction")),
                "Archived proposal fingerprint mismatch");
        }
        JsonArray history = evidence.getAsJsonArray("history"), covered = conflict.getAsJsonArray("operations");
        check(history.size() == covered.size(), "Incomplete conflict proposal");
        for (int i = 0; i < covered.size(); i++) {
            String operation = uuid(covered.get(i).getAsString());
            String raw = s.one("SELECT doc FROM sync_outbox WHERE operation=?", operation);
            JsonObject preserved = history.get(i).getAsJsonObject();
            check(raw != null && parse(raw).equals(preserved)
                && records.contains(new RecordId(string(preserved, "table"), string(preserved, "id"))),
                "Conflict proposal disagrees with operation history");
        }
    }

    private static void verifyRecords(JsonArray versions, Set<RecordId> records, long boundary) {
        for (JsonElement item : versions) {
            JsonObject record = item.getAsJsonObject();
            String t = string(record, "table"), id = uuid(string(record, "id"));
            check(Arrays.asList(TABLES).contains(t) && records.add(new RecordId(t, id)), "Invalid conflict identity");
            Delivery.document(t, id, record.get("working"));
            if (!missing(record, "meta")) {
                JsonObject meta = record.getAsJsonObject("meta");
                check(t.equals(string(meta, "table")) && id.equals(string(meta, "id"))
                    && SyncContract.counter(meta.get("revision")) > 0
                    && meta.get("deleted").getAsBoolean() == record.get("working").isJsonNull(),
                    "Invalid conflict working version");
                Delivery.document(t, id, meta.get("base"));
            }
            if (!missing(record, "prior")) {
                JsonObject prior = record.getAsJsonObject("prior");
                check(t.equals(string(prior, "table")) && id.equals(string(prior, "id"))
                    && SyncContract.counter(prior.get("sequence")) <= boundary
                    && SyncContract.counter(prior.get("revision")) > 0
                    && prior.get("deleted").getAsBoolean() == prior.get("document").isJsonNull(),
                    "Invalid prior server version");
                Delivery.document(t, id, prior.get("document"));
            }
        }
    }

    private static void verifyGroup(JsonObject incoming, Set<RecordId> records, long after, long next) {
        long sequence = after;
        Set<String> operationIds = new HashSet<>();
        for (JsonElement item : incoming.getAsJsonArray("entries")) {
            JsonObject entry = item.getAsJsonObject();
            String table = string(entry, "table"), id = string(entry, "id");
            long current = SyncContract.counter(entry.get("sequence"));
            check(records.contains(new RecordId(table, id)) && current > sequence && current <= next
                && operationIds.add(uuid(string(entry, "operation"))), "Invalid preserved group");
            Delivery.document(table, id, entry.get("document"));
            sequence = current;
        }
        check(sequence == next, "Incomplete preserved group");
    }

    static boolean provesBase(Store s, String table, String id, long revision, JsonElement document) {
        for (JsonElement row : s.rows("SELECT r.value FROM sync_conflicts c,json_each(c.doc,'$.evidence.records') r"
                 + " WHERE json_extract(r.value,'$.table')=? AND json_extract(r.value,'$.id')=?"
                 + " UNION ALL SELECT r.value FROM sync_conflicts c,json_each(c.doc,'$.overlayRecords') r"
                 + " WHERE json_extract(r.value,'$.table')=? AND json_extract(r.value,'$.id')=?", table, id, table, id)) {
            JsonObject evidence = row.getAsJsonObject();
            if (missing(evidence, "prior")) continue;
            JsonObject prior = evidence.getAsJsonObject("prior");
            if (SyncContract.counter(prior.get("revision")) == revision && prior.get("document").equals(document))
                return true;
        }
        return false;
    }
}
