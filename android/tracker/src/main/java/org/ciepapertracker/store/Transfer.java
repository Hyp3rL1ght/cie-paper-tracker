package org.ciepapertracker.store;

import static org.ciepapertracker.store.Domain.*;

import com.google.gson.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.*;

final class Transfer {
    static final String FULL_V3 = "cie-android-recovery-v3";
    static final String PORTABLE = "cie-backup-v1", FULL = "cie-android-recovery-v1";
    static final String HEADER = "table,id,record_json";
    static final String THRESHOLDS =
        "syllabus,year,session,component,variant,source,provenance,verified,A,B,C,D,E";
    static String hash(String raw) {
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256").digest(raw.getBytes(StandardCharsets.UTF_8));
            return new java.math.BigInteger(1, digest).toString(16);
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }
    static JsonObject portable(Store s) {
        JsonObject b = new JsonObject();
        b.addProperty("format", PORTABLE);
        JsonObject tables=s.tables();
        tables.add("attachments",new JsonArray());
        b.add("tables",tables);
        b.add("files", new JsonObject());
        return b;
    }
    static void restore(Store s, JsonObject b) {
        check(PORTABLE.equals(string(b, "format")), "Choose the matching backup format");
        JsonObject tables = b.getAsJsonObject("tables");
        check(tables.keySet().equals(new HashSet<>(Arrays.asList(TABLES))), "Missing or unknown tables");
        check(tables.getAsJsonArray("attachments").size() == 0
                && (!b.has("files") || b.getAsJsonObject("files").size() == 0),
            "Backups with PDFs are unsupported on Android");

        fields(b, "format tables files");
        s.clear(false, uid());
        String group = uid();
        for (String t : TABLES)
            for (JsonElement item : tables.getAsJsonArray(t)) {
                JsonObject d = item.getAsJsonObject();
                String id = string(d, "id");
                check(s.meta(t, id) == null, "Duplicate record");
                s.change(t, id, d, group, uid());
            }
        s.verify();
    }
    static String csv(Store s) {
        StringBuilder out = new StringBuilder(HEADER + "\r\n");
        for (String t : TABLES)
            if (!t.equals("attachments"))
                for (JsonElement e : s.rows("SELECT doc FROM " + t + " ORDER BY rowid")) {
                    out.append(t)
                        .append(',')
                        .append(string(e.getAsJsonObject(), "id"))
                        .append(",\"")
                        .append(JSON.toJson(e).replace("\"", "\"\""))
                        .append("\"\r\n");
                }
        return out.toString();
    }
    // Strict quoted CSV, including doubled quotes and embedded line breaks.
    static List<List<String>> read(String raw, int width) {
        List<List<String>> rows = new ArrayList<>();
        List<String> row = new ArrayList<>();
        StringBuilder value = new StringBuilder();
        boolean quoted = false, end = false;
        for (int i = raw.startsWith("\ufeff") ? 1 : 0; i <= raw.length(); i++) {
            char c = i == raw.length() ? '\n' : raw.charAt(i);
            if (quoted) {
                if (c != '"')
                    value.append(c);
                else if (i + 1 < raw.length() && raw.charAt(i + 1) == '"') {
                    value.append(c);
                    i++;
                } else {
                    quoted = false;
                    end = true;
                }
            } else if (c == ',' || c == '\n' || c == '\r') {
                if (c != ',' && row.isEmpty() && value.length() == 0 && !end)
                    continue;
                row.add(value.toString());
                value.setLength(0);
                end = false;
                check(row.size() <= width, "Extra CSV column");
                if (c != ',') {
                    check(row.size() == width, "Missing CSV column");
                    rows.add(row);
                    row = new ArrayList<>();
                    check(rows.size() <= 50000, "Too many CSV rows");
                }
            } else {
                check(!end, "Unexpected text after quoted field");
                if (c == '"') {
                    check(value.length() == 0, "Invalid CSV quote");
                    quoted = true;
                } else
                    value.append(c);
            }
        }
        check(!quoted && !rows.isEmpty(), "Incomplete CSV");
        return rows;
    }
    static JsonObject threshold(Store s, List<String> row, Map<String, String> ids) {
        for (int i = 0; i < row.size(); i++) row.set(i, row.get(i).trim());
        String paper = s.one(
            "SELECT p.id FROM papers p JOIN components c ON p.parent=c.id JOIN subjects s ON c.parent=s.id "
                + "WHERE json_extract(s.doc,'$.code')=? AND json_extract(p.doc,'$.year')=CAST(? AS INTEGER) "
                  + "AND json_extract(p.doc,'$.session')=? "
                + "AND json_extract(c.doc,'$.name')=? AND json_extract(c.doc,'$.variant')=?",
            row.get(0), Integer.toString(Integer.parseInt(row.get(1))), row.get(2), row.get(3), row.get(4));
        check(paper != null && row.get(7).matches("(?i)true|false"),
            "Expected exact paper and true/false verification");
        String id = s.one("SELECT id FROM thresholds WHERE parent=?", paper);
        if (id == null)
            id = ids.computeIfAbsent(paper, k -> uid());
        JsonObject d = new JsonObject(), bounds = new JsonObject();
        d.addProperty("id", id);
        d.addProperty("paper", paper);
        d.addProperty("source", row.get(5));
        d.addProperty("provenance", row.get(6));
        d.addProperty("verified", Boolean.parseBoolean(row.get(7)));
        for (int i = 8; i < 13; i++)
            if (!row.get(i).isEmpty())
                bounds.addProperty("ABCDE".substring(i - 8, i - 7), new java.math.BigDecimal(row.get(i)));
        d.add("bounds", bounds);
        return d;
    }
    static JsonObject merge(Store s, String raw, boolean thresholds) {
        List<List<String>> rows = read(raw, thresholds ? 13 : 3);
        check(rows.remove(0).equals(Arrays.asList((thresholds ? THRESHOLDS : HEADER).split(","))),
            "Incorrect CSV header");
        Map<String, List<JsonObject>> items = new HashMap<>();
        Map<String, String> ids = new HashMap<>();
        StringBuilder deleted = new StringBuilder();
        int line = 1, added = 0, skipped = 0;
        for (List<String> row : rows) {
            line++;
            String t = thresholds ? "thresholds" : row.get(0);
            kind(t);
            JsonObject d = thresholds ? threshold(s, row, ids) : parse(row.get(2));
            String id = string(d, "id");
            check(thresholds || id.equals(row.get(1)), "ID mismatch on row " + line);
            JsonObject meta = s.meta(t, id);
            if (meta != null && meta.get("deleted").getAsBoolean())
                deleted.append("\nRow ").append(line).append(" · ").append(t).append(" · ").append(id);
            items.computeIfAbsent(t, k -> new ArrayList<>()).add(d);
        }
        check(deleted.length() == 0,
            "Import blocked. Previously deleted identities cannot be imported. No rows added." + deleted);
        String group = uid();
        for (String t : TABLES)
            for (JsonObject d : items.getOrDefault(t, Collections.emptyList())) {
                String id = string(d, "id");
                JsonObject old = s.doc(t, id);
                if (old != null) {
                    check(old.equals(validate(t, d)), "Conflicting " + t + " record " + id);
                    skipped++;
                } else {
                    s.change(t, id, d, group, uid());
                    added++;
                }
            }
        JsonObject result = new JsonObject();
        result.addProperty("added", added);
        result.addProperty("skipped", skipped);
        return result;
    }
}
