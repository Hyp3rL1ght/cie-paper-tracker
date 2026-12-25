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
// v1 has a fixed field order so replay never needs to buffer the operation list.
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
        boolean paired="cie-android-recovery-v2".equals(string(head,"format"));
        check(paired || Transfer.FULL.equals(string(head, "format")), "Choose a full Android recovery file");
        long gen = head.get("generation").getAsLong();
        check(gen >= 0 && gen < 9007199254740990L, "Invalid generation");
        s.clear(head.get("seeded").getAsBoolean(), uuid(string(head, "workspace")));
        if(paired) Bootstrap.install(s,head.getAsJsonObject("scope"),head.get("cursor").getAsLong(),head.getAsJsonArray("baseline"));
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
            String group = string(op, "transaction"), operation = string(op, "operation");
            if (!group.equals(previous))
                check(groups.add(group), "Split operation group");
            previous = group;
            String raw = JSON.toJson(op);
            JsonObject d = missing(op, "document") ? null : op.getAsJsonObject("document");
            check(s.change(string(op, "table"), string(op, "id"), d, group, operation)
                    && raw.equals(s.one("SELECT doc FROM sync_outbox WHERE operation=?", operation)),
                "Invalid pending history");
            digest.update(raw.getBytes(StandardCharsets.UTF_8));
        }
        input.endArray();
        check(input.nextName().equals("checksum") && input.nextString().equals(finish(digest)),
            "Invalid recovery checksum");
        input.endObject();
        check(input.peek() == JsonToken.END_DOCUMENT && header(s).equals(head),
            "Recovery snapshot disagrees with history");
        s.verify();
    }
}
