package org.ciepapertracker.store;

import static org.ciepapertracker.store.Domain.*;

import androidx.sqlite.SQLiteStatement;
import com.google.gson.*;
import com.google.gson.stream.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.*;

// Stream the unbounded history separately from the current snapshot. Recovery
// has a fixed field order so replay never needs to buffer the operation list.
final class Recovery {
    static MessageDigest digest() {
        try {
            return MessageDigest.getInstance("SHA-256");
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }
    static String finish(MessageDigest d) {
        return new java.math.BigInteger(1, d.digest()).toString(16);
    }
    static JsonObject header(Store s) {
        JsonObject b = legacyHeader(s);
        b.addProperty("format", Transfer.FULL_V3);
        b.add("sync", Delivery.exportState(s));
        return b;
    }

    static JsonObject legacyHeader(Store s) {
        JsonObject b = Transfer.portable(s);
        b.addProperty("format", Transfer.FULL);
        String scope=s.one("SELECT scope FROM sync_baseline");
        if(scope!=null){
            b.addProperty("format","cie-android-recovery-v2");
            b.add("tables",s.tables());
            b.add("scope",parse(scope));
            b.addProperty("cursor",Long.parseLong(s.one("SELECT cursor FROM sync_baseline")));
            b.add("baseline",JSON.fromJson(s.one("SELECT records FROM sync_baseline"),JsonArray.class));
        }
        b.addProperty("workspace", s.one("SELECT workspace FROM sync_state"));
        b.addProperty("generation", s.generation());
        b.addProperty("seeded", "1".equals(s.one("SELECT seeded FROM sync_state")));
        b.add("records", s.rows("SELECT doc FROM sync_records ORDER BY kind,id"));
        b.add("settings",
            s.rows("SELECT json_object('name',name,'value',value) FROM device_settings ORDER BY name"));
        return b;
    }
    static void write(Store s, OutputStream out) throws IOException {
        MessageDigest digest = digest();
        Writer writer = new BufferedWriter(new OutputStreamWriter(out, StandardCharsets.UTF_8));
        String head = JSON.toJson(header(s));
        digest.update(head.getBytes(StandardCharsets.UTF_8));
        writer.write(head, 0, head.length() - 1);
        writer.write(",\"operations\":[");
        try (SQLiteStatement query = s.stmt("SELECT doc FROM sync_outbox ORDER BY rowid")) {
            boolean first = true;
            while (query.step()) {
                String op = query.getText(0);
                if (!first)
                    writer.write(',');
                first = false;
                writer.write(op);
                digest.update(op.getBytes(StandardCharsets.UTF_8));
            }
        }
        writer.write("],\"checksum\":\"" + finish(digest) + "\"}");
        writer.flush();
    }
    static void restore(Store s, InputStream stream) throws IOException {
        JsonReader input = new JsonReader(
            new BufferedReader(new InputStreamReader(stream, StandardCharsets.UTF_8.newDecoder())));
        input.setStrictness(Strictness.STRICT);
        input.beginObject();
        JsonObject head = new JsonObject();
        while (input.hasNext()) {
            String name = input.nextName();
            if (name.equals("operations"))
                break;
            check(!head.has(name), "Duplicate recovery field");
            head.add(name, JSON.fromJson(input, JsonElement.class));
        }
        String format = string(head, "format");
        boolean v3 = Transfer.FULL_V3.equals(format);
        boolean paired = "cie-android-recovery-v2".equals(format) || (v3 && head.has("scope"));
        check(v3 || paired || Transfer.FULL.equals(format), "Choose a full Android recovery file");
        long gen = SyncContract.counter(head.get("generation"));
        check(gen < SyncContract.SAFE, "Invalid generation");
        JsonObject state = v3 ? head.getAsJsonObject("sync") : null;
        boolean advanced = v3 && advanced(state, paired ? head.get("cursor").getAsLong() : 0);

        s.clear(head.get("seeded").getAsBoolean(), uuid(string(head, "workspace")));
        if (paired) Bootstrap.install(s, head.getAsJsonObject("scope"), SyncContract.counter(head.get("cursor")),
            head.getAsJsonArray("baseline"));
        if (advanced) snapshot(s, head);
        s.sql("UPDATE sync_state SET generation=?", Long.toString(gen));
        s.sql("DELETE FROM device_settings");
        for (JsonElement item : head.getAsJsonArray("settings")) {
            JsonObject pref = item.getAsJsonObject();
            s.sql("INSERT INTO device_settings VALUES(?,?)", string(pref, "name"), string(pref, "value"));
        }
        MessageDigest digest = digest();
        digest.update(JSON.toJson(head).getBytes(StandardCharsets.UTF_8));
        Set<String> groups = new HashSet<>();
        String previous = null;
        input.beginArray();
        while (input.hasNext()) {
            JsonObject op = JSON.fromJson(input, JsonObject.class);
            String group = uuid(string(op, "transaction")), operation = uuid(string(op, "operation"));
            if (!group.equals(previous))
                check(groups.add(group), "Split operation group");
            previous = group;
            String raw = JSON.toJson(op);
            JsonObject d = missing(op, "document") ? null : op.getAsJsonObject("document");
            if (advanced) history(s, op, raw);
            else check(s.change(string(op, "table"), string(op, "id"), d, group, operation, pdfReviewed(op))
                    && raw.equals(s.one("SELECT doc FROM sync_outbox WHERE operation=?", operation)),
                "Invalid pending history");
            digest.update(raw.getBytes(StandardCharsets.UTF_8));
        }
        input.endArray();
        check(input.nextName().equals("checksum") && input.nextString().equals(finish(digest)),
            "Invalid recovery checksum");
        input.endObject();
        if (v3) Delivery.restoreState(s, state);
        check(input.peek() == JsonToken.END_DOCUMENT && (v3 ? header(s) : legacyHeader(s)).equals(head),
            "Recovery snapshot disagrees with history");
        s.verify();
        Delivery.verify(s);
        if (advanced) Delivery.verifyProjection(s);
    }

    private static boolean advanced(JsonObject state, long anchor) {
        if (SyncContract.counter(state.get("appliedCursor")) != anchor) return true;
        for (JsonElement row : state.getAsJsonArray("delivery")) {
            JsonObject delivery = row.getAsJsonObject();
            if (Set.of("acknowledged", "resolved").contains(string(delivery, "state")) || !missing(delivery, "receipt")) return true;
        }
        return false;
    }

    private static void snapshot(Store s, JsonObject head) {
        JsonObject tables = head.getAsJsonObject("tables");
        for (int i = TABLES.length - 1; i >= 0; i--) s.sql("DELETE FROM " + TABLES[i]);
        s.sql("DELETE FROM sync_records");
        for (JsonElement row : head.getAsJsonArray("records")) {
            JsonObject meta = row.getAsJsonObject();
            String t = string(meta, "table"), id = uuid(string(meta, "id"));
            if (!t.equals("attachments")) kind(t);
            fields(meta, "table id revision deleted last baseRevision base");
            bool(meta, "deleted", true);
            check(SyncContract.counter(meta.get("revision")) > 0, "Invalid local revision");
            Delivery.document(t, id, meta.get("base"));
            SyncContract.counter(meta.get("baseRevision"));
            s.sql("INSERT INTO sync_records VALUES(?,?,?)", t, id, JSON.toJson(meta));
        }
        for (String t : TABLES)
            for (JsonElement row : tables.getAsJsonArray(t)) {
                JsonObject document = row.getAsJsonObject();
                String id = uuid(string(document, "id"));
                Delivery.document(t, id, document);
                s.links(t, id, null, document, new HashSet<>());
                s.sql("INSERT INTO " + t + "(id,doc) VALUES(?,?)", id, JSON.toJson(document));
            }
    }

    private static boolean pdfReviewed(JsonObject op) {
        if (!op.has("pdfReviewed")) return false;
        bool(op, "pdfReviewed", true);
        check(op.get("pdfReviewed").getAsBoolean() && string(op, "table").equals("attachments")
            && string(op, "action").equals("delete"), "Invalid PDF review history");
        return true;
    }

    private static void history(Store s, JsonObject op, String raw) {
        fields(op, "operation transaction table id revision action baseRevision base document predecessor dependencies state retries pdfReviewed");
        pdfReviewed(op);
        String t = string(op, "table"), id = uuid(string(op, "id")), action = string(op, "action");
        if (!t.equals("attachments")) kind(t);
        check(Set.of("create", "update", "delete").contains(action)
            && action.equals("delete") == op.get("document").isJsonNull()
            && SyncContract.counter(op.get("revision")) > 0, "Invalid local operation");
        SyncContract.counter(op.get("baseRevision"));
        Delivery.document(t, id, op.get("base"));
        Delivery.document(t, id, op.get("document"));
        if (!missing(op, "predecessor")) {
            String previous = s.one("SELECT doc FROM sync_outbox WHERE operation=?",
                uuid(string(op, "predecessor")));
            check(previous != null, "Missing predecessor");
            JsonObject p = parse(previous);
            check(string(p, "table").equals(t) && string(p, "id").equals(id)
                && SyncContract.counter(p.get("revision")) < SyncContract.counter(op.get("revision")),
                "Invalid predecessor");
        }
        Set<String> dependencies = new HashSet<>();
        for (JsonElement dep : op.getAsJsonArray("dependencies"))
            check(dependencies.add(uuid(dep.getAsString()))
                && s.one("SELECT 1 FROM sync_outbox WHERE operation=?", dep.getAsString()) != null,
                "Invalid dependency");
        s.sql("INSERT INTO sync_outbox VALUES(?,?)", string(op, "operation"), raw);
    }
}
