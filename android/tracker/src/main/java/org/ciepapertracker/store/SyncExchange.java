package org.ciepapertracker.store;

import com.google.gson.*;
import java.io.IOException;
import java.util.*;

import static org.ciepapertracker.store.Domain.*;

/** One explicit exchange. This internal entry point takes an authenticated, bounded channel. */
final class SyncExchange {
    @FunctionalInterface
    interface Channel {
        JsonObject request(String path, JsonObject body) throws Exception;
    }

    record Result(long cursor, long remaining, int unresolved, boolean decisionNeedsReconciliation,
                  int deferred) {}

    private final JsonObject identity = new JsonObject();
    private final SyncStore store;
    private final SyncRunner run;
    private final Channel channel;
    private int deferred;

    SyncExchange(Tracker tracker, SyncRunner run, JsonObject scope, String device, String registration,
            Channel channel) {
        this.run = run;
        this.channel = channel;
        store = new SyncStore(tracker, run, scope, device);
        identity.add("scope", scope.deepCopy());
        identity.addProperty("device", uuid(device));
        identity.addProperty("registration", uuid(registration));
    }

    Result exchange() throws Exception {
        try (run) {
            long through = status(store.cursor());
            for (SyncStore.Frozen frozen : store.frozen())
                sendReady(frozen);
            pull(through);

            for (String id : store.conflictIds(true)) {
                JsonObject report = store.report(id);
                try {
                    store.reported(report, submission(null, report));
                } catch (SyncStore.TransferLimit oversized) {
                    deferred++;
                }
            }
            for (String tx : store.readyCandidates()) {
                try {
                    SyncStore.Frozen frozen = store.freeze(tx);
                    if (frozen != null) sendReady(frozen);
                } catch (SyncStore.TransferLimit oversized) {
                    deferred++;
                }
            }

            pull(status(store.cursor()));
            long cursor = store.cursor();
            List<String> conflicts = store.conflictIds(false);
            boolean decision = false;
            for (int start = 0; start < Math.max(1, conflicts.size()); start += 100) {
                List<String> batch = conflicts.subList(start, Math.min(start + 100, conflicts.size()));
                decision |= acknowledge(cursor, batch);
            }
            long remaining = store.remaining();
            int unresolved = store.conflictIds(false).size();
            if (remaining == 0 && unresolved == 0 && deferred == 0) store.finish();
            return new Result(cursor, remaining, unresolved, decision, deferred);
        }
    }

    private JsonObject request(String path, JsonObject body) throws Exception {
        run.requireOwner();
        JsonObject response = channel.request(path, body);
        run.requireOwner();
        for (String field : identity.keySet())
            check(identity.get(field).equals(response.get(field)), "Sync response identity mismatch");
        return response;
    }

    private long status(long durable) throws Exception {
        JsonObject status = request("status", null);
        bool(status, "incremental", true);
        check(status.get("incremental").getAsBoolean(), "Laptop does not support incremental sync");
        long high = SyncContract.counter(status.get("cursor"));
        check(high >= durable, "Laptop journal is behind the durable phone cursor");
        return high;
    }

    private void pull(long through) throws Exception {
        long after = store.cursor();
        while (after < through) {
            JsonObject page = request("changes?after=" + after + "&through=" + through, null);
            check(SyncContract.counter(page.get("after")) == after
                && SyncContract.counter(page.get("through")) == through, "Unexpected pull range");
            long next = SyncContract.counter(page.get("next"));
            bool(page, "hasMore", true);
            check(next > after && next <= through && page.get("hasMore").getAsBoolean() == (next < through),
                "Pull page did not advance safely");
            JsonArray groups = page.getAsJsonArray("groups");
            long previous = after;
            for (JsonElement item : groups) {
                JsonObject group = item.getAsJsonObject();
                long boundary = SyncContract.counter(group.get("next"));
                check(SyncContract.counter(group.get("after")) == previous && boundary > previous && boundary <= next,
                    "Pull page has a missing or repeated group");
                previous = boundary;
            }
            check(previous == next, "Pull page has an incomplete tail");
            for (JsonElement group : groups) store.pull(group.getAsJsonObject(), through);
            after = next;
        }
    }

    private JsonObject submission(JsonObject group, JsonObject report) throws Exception {
        JsonObject body = identity.deepCopy();
        JsonArray groups = new JsonArray(), reports = new JsonArray();
        if (group != null) groups.add(group);
        if (report != null) reports.add(report);
        body.add("groups", groups);
        body.add("reports", reports);
        if (SyncContract.canonical(body).length > SyncStore.MAX_BYTES)
            throw new SyncStore.TransferLimit();
        JsonArray outcomes = request("push", body).getAsJsonArray("outcomes");
        check(outcomes.size() == 1, "Expected one push outcome");
        return outcomes.get(0).getAsJsonObject();
    }

    private void sendReady(SyncStore.Frozen frozen) throws Exception {
        try { push(frozen); }
        catch (SyncStore.TransferLimit oversized) { deferred++; }
    }

    private void push(SyncStore.Frozen frozen) throws Exception {
        JsonObject outcome = submission(frozen.payload(), null);
        String status = string(outcome, "status");
        if (Set.of("accepted", "duplicate").contains(status)) {
            store.accept(frozen, outcome);
        } else if (Set.of("dependency_missing", "invalid", "conflict").contains(status)
            && frozen.transaction().equals(string(outcome, "transaction"))
            && (outcome.has("fingerprint") && frozen.fingerprint().equals(string(outcome, "fingerprint"))
                || !outcome.has("fingerprint") && status.equals("invalid"))) {
            // Retain the exact proposal and the latest diagnostic until review can reconcile it.
            if (status.equals("dependency_missing")) store.deferred(frozen, status);
            else store.reject(frozen, outcome);
            deferred++;
        } else {
            throw new IOException("Unexpected push outcome. Frozen recovery is retained.");
        }
    }

    private boolean acknowledge(long cursor, List<String> conflicts) throws Exception {
        JsonObject body = identity.deepCopy();
        body.addProperty("cursor", cursor);
        body.add("conflicts", JSON.toJsonTree(conflicts));
        JsonObject ack = request("ack", body);
        check(SyncContract.counter(ack.get("cursor")) == cursor, "Acknowledgement cursor mismatch");
        JsonArray outcomes = ack.getAsJsonArray("conflicts");
        check(outcomes.size() == conflicts.size(), "Incomplete conflict acknowledgement");
        boolean decision = false;
        for (int index = 0; index < outcomes.size(); index++) {
            JsonObject item = outcomes.get(index).getAsJsonObject();
            check(conflicts.get(index).equals(string(item, "id"))
                && item.has("decision") && item.has("version"), "Conflict acknowledgement identity mismatch");
            if (!missing(item, "version"))
                check(SyncContract.counter(item.get("version")) > 0, "Invalid conflict version");
            if (!missing(item, "decision")) {
                check(!missing(item, "version")
                    && SyncContract.counter(item.getAsJsonObject("decision").get("cursor")) <= SyncContract.SAFE,
                    "Invalid resolution boundary");
                decision |= !store.reconcile(item, cursor);
            }
        }
        return decision;
    }
}
