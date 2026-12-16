package org.ciepapertracker.store;

import com.google.gson.*;
import java.text.*;
import java.util.*;

final class Domain {
    static final String[] TABLES = {
        "subjects", "components", "topics", "exams", "papers", "thresholds", "attempts", "attachments"};
    static final String[] CODES = {"9709", "9702", "9701", "9231", "9618"};
    static final String[] NAMES = {
        "Mathematics", "Physics", "Chemistry", "Further Mathematics", "Computer Science"};
    static final String[] SEEDS = {"63cb8d86-ffd0-5ca6-8cf2-9c4c64a62484",
        "e6614f32-9a70-54b0-bf83-a79a46283e0f", "1e63deec-707c-5722-aedc-a98b7fd68d49",
        "6a1a30c4-0023-53f6-a242-a8f274629efa", "1d467d4b-9171-5525-a457-c60080a79ffc"};
    static final Gson JSON =
        new GsonBuilder().setStrictness(Strictness.STRICT).serializeNulls().disableHtmlEscaping().create();

    static JsonObject parse(String raw) {
        return Objects.requireNonNull(JSON.fromJson(raw, JsonObject.class), "Expected a JSON object");
    }
    static void check(boolean ok, String message) {
        if (!ok)
            throw new IllegalArgumentException(message);
    }
    static String uid() {
        return UUID.randomUUID().toString();
    }
    static String uuid(String value) {
        check(UUID.fromString(value).toString().equals(value), "Invalid UUID");
        return value;
    }
    static void kind(String table) {
        check(
            Arrays.asList(TABLES).contains(table) && !"attachments".equals(table), "Unsupported record type");
    }
    static String parent(String table) {
        return switch (table) {
            case "components", "topics", "exams" -> "subjects";
            case "papers" -> "components";
            case "thresholds", "attempts", "attachments" -> "papers";
            default -> null;
        };
    }
    static String key(String table) {
        String p = parent(table);
        return p == null ? null : p.substring(0, p.length() - 1);
    }
    static String identity(String table) {
        return switch (table) {
            case "subjects" -> "code";
            case "components" -> "subject name variant";
            case "topics" -> "subject";
            case "papers" -> "component year session";
            default -> "";
        };
    }
    static void fields(JsonObject d, String allowed) {
        check(Arrays.asList(allowed.split(" ")).containsAll(d.keySet()), "Unexpected fields");
    }
    static boolean missing(JsonObject d, String k) {
        return !d.has(k) || d.get(k).isJsonNull();
    }
    static String string(JsonObject d, String k) {
        check(d.has(k) && d.get(k).isJsonPrimitive() && d.getAsJsonPrimitive(k).isString(),
            "Expected text for " + k);
        return d.get(k).getAsString();
    }
    static String text(JsonObject d, String k) {
        String v = string(d, k).trim();
        check(!v.isEmpty() && v.codePointCount(0, v.length()) <= (k.equals("source") ? 2048 : 120),
            "Invalid " + k);
        d.addProperty(k, v);
        return v;
    }
    static void note(JsonObject d, String k) {
        if (!d.has(k))
            d.addProperty(k, "");
        String s = string(d, k);
        check(s.codePointCount(0, s.length()) <= 4000, "Note too long");
    }
    static void bool(JsonObject d, String k, boolean required) {
        if (!required && !d.has(k))
            d.addProperty(k, false);
        check(d.has(k) && d.get(k).isJsonPrimitive() && d.getAsJsonPrimitive(k).isBoolean(),
            "Expected boolean " + k);
    }
    static void day(JsonObject d) {
        String s = string(d, "day");
        SimpleDateFormat f = new SimpleDateFormat("yyyy-MM-dd", Locale.US);
        f.setLenient(false);
        check(s.matches("[0-9]{4}-[0-9]{2}-[0-9]{2}") && f.parse(s, new ParsePosition(0)) != null,
            "Invalid date");
    }
    static double number(JsonObject d, String k) {
        check(d.has(k) && d.get(k).isJsonPrimitive() && d.getAsJsonPrimitive(k).isNumber(),
            "Expected number for " + k);
        double n = d.get(k).getAsDouble();
        check(n >= 0 && n <= 100000, "Invalid " + k);
        return n;
    }
    static double optional(JsonObject d, String k) {
        if (!missing(d, k))
            return number(d, k);
        d.add(k, JsonNull.INSTANCE);
        return -1;
    }
    static double[] pair(JsonObject d, boolean required) {
        double e = optional(d, "earned"), m = optional(d, "maximum");
        check(m < 0 || e <= m, "Earned marks exceed available marks");
        check(!required || (e >= 0 && m > 0), "Enter earned marks and a positive maximum");
        return new double[] {e, m};
    }
    static void attempt(JsonObject d) {
        fields(d, "id paper kind status day day_override mode earned maximum rows duration notes");
        day(d);
        bool(d, "day_override", false);
        note(d, "notes");
        double duration = optional(d, "duration");
        check(duration <= 10080 && duration == (int) duration, "Invalid duration");
        if (!d.has("kind"))
            d.addProperty("kind", "Full paper");
        if (!d.has("status"))
            d.addProperty("status", "Draft");
        if (!d.has("mode"))
            d.addProperty("mode", "Quick");
        check(string(d, "kind").matches("Full paper|Topical practice")
                && string(d, "status").matches("Draft|Completed"),
            "Invalid attempt");
        boolean done = string(d, "status").equals("Completed");
        String mode = string(d, "mode");
        check(mode.matches("Quick|Detailed|Partial"), "Invalid marking mode");
        double[] overall = pair(d, done && !mode.equals("Detailed"));
        if (!d.has("rows"))
            d.add("rows", new JsonArray());
        JsonArray rows = d.getAsJsonArray("rows");
        boolean required = done && !mode.equals("Quick");
        check(rows.size() <= 1000 && (!required || rows.size() > 0), "Check question count");
        double earned = 0, max = 0;
        for (JsonElement item : rows) {
            JsonObject r = item.getAsJsonObject();
            fields(r, "label earned maximum topic category note resolved");
            text(r, "label");
            note(r, "note");
            bool(r, "resolved", false);
            if (missing(r, "category"))
                r.add("category", JsonNull.INSTANCE);
            else
                text(r, "category");
            if (missing(r, "topic"))
                r.add("topic", JsonNull.INSTANCE);
            else
                uuid(string(r, "topic"));
            double[] marks = pair(r, required);
            earned += marks[0];
            max += marks[1];
        }
        if (done && mode.equals("Partial"))
            check(earned <= overall[0] && max - earned <= overall[1] - overall[0],
                "Question marks must fit overall earned and lost marks");
    }
    static JsonObject validate(String table, JsonObject d) {
        kind(table);
        uuid(string(d, "id"));
        if (parent(table) != null)
            uuid(string(d, key(table)));
        switch (table) {
            case "subjects" -> {
                fields(d, "id code name");
                text(d, "code");
                text(d, "name");
            }
            case "components" -> {
                fields(d, "id subject name variant stage");
                text(d, "name");
                text(d, "variant");
                check(string(d, "stage").matches("AS|A2"), "Invalid stage");
            }
            case "topics" -> {
                fields(d, "id subject name version");
                text(d, "version");
                text(d, "name");
            }
            case "exams" -> {
                fields(d, "id subject name day");
                text(d, "name");
                day(d);
            }
            case "papers" -> {
                fields(d, "id component year session");
                double y = number(d, "year");
                check(y == (int) y && y >= 1950 && y <= 2200
                        && string(d, "session").matches("Feb/Mar|May/Jun|Oct/Nov"),
                    "Invalid paper");
            }
            case "thresholds" -> {
                fields(d, "id paper source provenance verified bounds maximum");
                text(d, "source");
                text(d, "provenance");
                bool(d, "verified", true);
                JsonObject bounds = d.getAsJsonObject("bounds");
                check(bounds != null && bounds.size() > 0, "Enter boundaries");
                fields(bounds, "A B C D E");
                double last = optional(d, "maximum");
                check(last != 0, "Invalid raw maximum");
                for (String g : Arrays.asList("A", "B", "C", "D", "E"))
                    if (bounds.has(g)) {
                        double n = number(bounds, g);
                        check(last < 0 || n <= last, "Check descending boundaries and raw maximum");
                        last = n;
                    }
            }
            case "attempts" -> attempt(d);
        }
        return d;
    }
}
