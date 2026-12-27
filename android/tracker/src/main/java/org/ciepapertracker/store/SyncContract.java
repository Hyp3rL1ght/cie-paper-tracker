package org.ciepapertracker.store;

import com.google.gson.*;
import com.google.gson.stream.*;
import java.io.*;
import java.math.*;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.util.*;

import static org.ciepapertracker.store.Domain.*;

public final class SyncContract {
    static final long SAFE = 9007199254740991L;

    static long counter(JsonElement value) {
        check(value != null && value.isJsonPrimitive() && value.getAsJsonPrimitive().isNumber(),
            "Invalid sync counter");
        long n = value.getAsBigDecimal().longValueExact();
        check(n >= 0 && n <= SAFE, "Invalid sync counter");
        return n;
    }

    public static byte[] canonical(JsonElement value) {
        StringBuilder out = new StringBuilder();
        encode(value, out);
        String text = out.toString();
        check(StandardCharsets.UTF_8.newEncoder().canEncode(text), "Invalid Unicode");
        return text.getBytes(StandardCharsets.UTF_8);
    }

    private static void quote(String value, StringBuilder out) {
        out.append('"');
        for (int i = 0; i < value.length(); i++) {
            char c = value.charAt(i);
            switch (c) {
                case '"' -> out.append("\\\"");
                case '\\' -> out.append("\\\\");
                case '\b' -> out.append("\\b");
                case '\f' -> out.append("\\f");
                case '\n' -> out.append("\\n");
                case '\r' -> out.append("\\r");
                case '\t' -> out.append("\\t");
                default -> {
                    if (c < 32) out.append(String.format(Locale.ROOT, "\\u%04x", (int)c));
                    else out.append(c);
                }
            }
        }
        out.append('"');
    }

    private static void encode(JsonElement value, StringBuilder out) {
        if (value.isJsonObject()) {
            List<String> keys = new ArrayList<>(value.getAsJsonObject().keySet());
            Collections.sort(keys);
            out.append('{');
            boolean first = true;
            for (String key : keys) {
                if (!first) out.append(',');
                first = false;
                quote(key, out);
                out.append(':');
                encode(value.getAsJsonObject().get(key), out);
            }
            out.append('}');
        } else if (value.isJsonArray()) {
            out.append('[');
            boolean first = true;
            for (JsonElement item : value.getAsJsonArray()) {
                if (!first) out.append(',');
                first = false;
                encode(item, out);
            }
            out.append(']');
        } else if (value.isJsonNull()) out.append("null");
        else if (value.getAsJsonPrimitive().isBoolean()) out.append(value.getAsBoolean());
        else if (value.getAsJsonPrimitive().isString()) quote(value.getAsString(), out);
        else out.append(number(value.getAsDouble()));
    }

    private static String number(double n) {
        check(Double.isFinite(n), "Non-finite JSON number");
        if (n == 0) return "0";
        BigDecimal exact = new BigDecimal(n);
        BigDecimal shortest = exact;
        // Java's default formatting differs from ECMAScript at some binary64 boundaries.
        // Test the nearest decimal and both neighbours at each precision.
        for (int precision = 1; precision <= 17; precision++) {
            BigDecimal nearest = exact.round(new MathContext(precision, RoundingMode.HALF_EVEN));
            if (nearest.doubleValue() == n) {
                shortest = nearest;
                break;
            }
            BigDecimal lower = exact.round(new MathContext(precision, RoundingMode.FLOOR));
            BigDecimal upper = exact.round(new MathContext(precision, RoundingMode.CEILING));
            if (lower.doubleValue() == n || upper.doubleValue() == n) {
                shortest = lower.doubleValue() == n ? lower : upper;
                break;
            }
        }
        shortest = shortest.stripTrailingZeros();
        if (Math.abs(n) >= 1e-6 && Math.abs(n) < 1e21) return shortest.toPlainString();
        int exponent = shortest.precision() - shortest.scale() - 1;
        return shortest.movePointLeft(exponent).toPlainString() + "e"
            + (exponent >= 0 ? "+" : "") + exponent;
    }

    static JsonElement parse(byte[] raw) throws IOException {
        JsonElement value = parseStrict(raw);
        check(Arrays.equals(canonical(value), raw), "Expected canonical UTF-8 JSON");
        return value;
    }

    /** Responses use strict JSON with the server's serialization, independent of JCS requests. */
    public static JsonObject response(byte[] raw) throws IOException {
        JsonElement value = parseStrict(raw);
        check(value.isJsonObject(), "Expected a JSON response object");
        return value.getAsJsonObject();
    }

    private static JsonElement parseStrict(byte[] raw) throws IOException {
        String text = StandardCharsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(raw)).toString();
        try (JsonReader in = new JsonReader(new StringReader(text))) {
            in.setStrictness(Strictness.STRICT);
            JsonElement value = read(in, 0);
            check(in.peek() == JsonToken.END_DOCUMENT, "Invalid JSON");
            return value;
        }
    }

    private static String unicode(String value) {
        for (int i = 0; i < value.length(); i++) {
            char c = value.charAt(i);
            if (Character.isHighSurrogate(c)) {
                check(i + 1 < value.length() && Character.isLowSurrogate(value.charAt(++i)), "Invalid Unicode");
            } else {
                check(!Character.isLowSurrogate(c), "Invalid Unicode");
            }
        }
        return value;
    }

    private static JsonElement read(JsonReader in, int depth) throws IOException {
        check(depth <= 100, "JSON nesting exceeds sync limit");
        return switch (in.peek()) {
            case BEGIN_OBJECT -> {
                JsonObject object = new JsonObject();
                in.beginObject();
                while (in.hasNext()) {
                    String key = unicode(in.nextName());
                    check(!object.has(key), "Duplicate JSON member");
                    object.add(key, read(in, depth + 1));
                }
                in.endObject();
                yield object;
            }
            case BEGIN_ARRAY -> {
                JsonArray array = new JsonArray();
                in.beginArray();
                while (in.hasNext()) array.add(read(in, depth + 1));
                in.endArray();
                yield array;
            }
            case STRING -> new JsonPrimitive(unicode(in.nextString()));
            case NUMBER -> {
                BigDecimal number = new BigDecimal(in.nextString());
                check(Double.isFinite(number.doubleValue()), "Invalid JSON number");
                yield new JsonPrimitive(number);
            }
            case BOOLEAN -> new JsonPrimitive(in.nextBoolean());
            case NULL -> {
                in.nextNull();
                yield JsonNull.INSTANCE;
            }
            default -> throw new IllegalArgumentException("Expected JSON value");
        };
    }

    static byte[] logical(String type, JsonObject scope, String source, JsonObject payload) {
        check(Set.of("push", "conflict-report", "resolve").contains(type), "Unknown request type");
        fields(scope, "protocol environment deployment endpoint dataset epoch");
        check(counter(scope.get("protocol")) == 1, "Unsupported protocol");
        uuid(string(scope, "dataset"));
        uuid(string(scope, "epoch"));
        for (String key : List.of("environment", "deployment", "endpoint"))
            check(!string(scope, key).isEmpty(), "Invalid scope");
        if (!source.equals("laptop")) uuid(source);
        JsonObject envelope = new JsonObject();
        envelope.addProperty("version", 1);
        envelope.addProperty("type", type);
        envelope.add("scope", scope);
        envelope.addProperty("source", source);
        envelope.add("payload", payload);
        return canonical(envelope);
    }

    static String fingerprint(byte[] raw) {
        return String.format(Locale.ROOT, "%064x", new BigInteger(1, Recovery.digest().digest(raw)));
    }
}
