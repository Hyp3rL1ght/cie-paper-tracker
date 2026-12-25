package org.ciepapertracker.dev;
import com.google.gson.*;
import java.io.*;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Locale;
import javax.net.ssl.HttpsURLConnection;

final class Transport {
    static class Failure extends IOException {
        Failure(String message) {
            super(message);
        }
    }
    static String hash(String input) throws Exception {
        byte[] digest = MessageDigest.getInstance("SHA-256").digest(input.getBytes(StandardCharsets.UTF_8));
        return String.format(Locale.ROOT, "%064x", new java.math.BigInteger(1, digest));
    }
    static JsonObject send(String path, JsonObject body, String token, String page) throws Exception {
        if (BuildConfig.DEPLOYMENT.equals("disabled") || !path.matches("pair|status|snapshot"))
            throw new Failure("Endpoint unavailable");
        HttpsURLConnection c =
            (HttpsURLConnection) new URL(BuildConfig.ENDPOINT + "/api/sync/v1/" + path).openConnection();
        try {
            c.setConnectTimeout(7000);
            c.setReadTimeout(12000);
            c.setInstanceFollowRedirects(false);
            c.setUseCaches(false);
            c.setRequestProperty("Accept-Encoding", "identity");
            if (token != null)
                c.setRequestProperty("Authorization", "Bearer " + token);
            if (page != null)
                c.setRequestProperty("X-Page", page);
            if (body != null) {
                c.setRequestMethod("POST");
                c.setDoOutput(true);
                c.setRequestProperty("Content-Type", "application/json");
                byte[] bytes = body.toString().getBytes(StandardCharsets.UTF_8);
                c.setFixedLengthStreamingMode(bytes.length);
                try (OutputStream out = c.getOutputStream()) {
                    out.write(bytes);
                }
            }
            int code = c.getResponseCode();
            if (code != 200)
                throw new Failure(switch (code) {
                    case 409 -> "Check laptop approval and dataset identity.";
                    case 401 -> "Code expired, invalid or credential revoked.";
                    case 410 -> "Snapshot expired. Retry download.";
                    case 429 -> "Too many attempts. Wait a minute.";
                    default -> "Private endpoint rejected the request.";
                });
            int limit = path.equals("snapshot") ? 64 * 1024 * 1024 : 8192;
            try (InputStream in = c.getInputStream();
                ByteArrayOutputStream out = new ByteArrayOutputStream()) {
                byte[] chunk = new byte[8192];
                int n;
                while ((n = in.read(chunk)) != -1) {
                    if (out.size() + n > limit)
                        throw new IOException();
                    out.write(chunk, 0, n);
                }
                return new GsonBuilder()
                    .setStrictness(Strictness.STRICT)
                    .create()
                    .fromJson(out.toString("UTF-8"), JsonObject.class);
            }
        } finally {
            c.disconnect();
        }
    }
}
