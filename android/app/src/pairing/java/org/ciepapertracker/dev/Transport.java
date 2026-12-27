package org.ciepapertracker.dev;
import com.google.gson.*;
import java.io.*;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Locale;
import javax.net.ssl.HttpsURLConnection;
import org.ciepapertracker.store.SyncContract;
import org.ciepapertracker.store.SyncRunner;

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
        if (!path.matches("pair|status|snapshot"))
            throw new Failure("Endpoint unavailable");
        int limit = path.equals("snapshot") ? 64 * 1024 * 1024 : 8192;
        byte[] request = body == null ? null : body.toString().getBytes(StandardCharsets.UTF_8);
        return new Exchange().send(path, request, token, page, limit, false);
    }

    static JsonObject incremental(SyncRunner run, String path, JsonObject body, String token) throws Exception {
        boolean post = path.equals("push") || path.equals("ack");
        if (!(post || path.equals("status")
                || path.matches("changes\\?after=(0|[1-9][0-9]{0,15})&through=(0|[1-9][0-9]{0,15})"))
            || post != (body != null) || token == null)
            throw new Failure("Invalid sync request");
        Exchange connection = new Exchange();
        int limit = path.equals("status") ? 8192 : 16 * 1024 * 1024;
        return run.request(() -> {
            byte[] payload = post ? SyncContract.canonical(body) : null;
            if (post && payload.length > (path.equals("ack") ? 1024 * 1024 : limit))
                throw new Failure("Sync request exceeds the transfer limit.");
            return connection.send(path, payload, token, null, limit, true);
        }, connection::abort);
    }

    private static final class Exchange {
        private HttpsURLConnection active;
        private boolean aborted;

        void abort() {
            HttpsURLConnection connection;
            synchronized (this) {
                aborted = true;
                connection = active;
            }
            if (connection != null)
                connection.disconnect();
        }

        JsonObject send(String path, byte[] body, String token, String page, int limit, boolean strict)
                throws Exception {
            if (BuildConfig.DEPLOYMENT.equals("disabled"))
                throw new Failure("Endpoint unavailable");
            HttpsURLConnection c =
                (HttpsURLConnection) new URL(BuildConfig.ENDPOINT + "/api/sync/v1/" + path).openConnection();
            try {
                synchronized (this) {
                    if (aborted || Thread.currentThread().isInterrupted())
                        throw new Failure("Sync cancelled.");
                    active = c;
                }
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
                    c.setFixedLengthStreamingMode(body.length);
                    try (OutputStream out = c.getOutputStream()) {
                        out.write(body);
                    }
                }
                int code = c.getResponseCode();
                if (code != 200)
                    throw new Failure(switch (code) {
                        case 409 -> "Check laptop approval and dataset identity.";
                        case 401 -> "Code expired, invalid or credential revoked.";
                        case 410 -> "Snapshot expired. Retry download.";
                        case 413 -> "Atomic transfer exceeds the limit. Export recovery if retry cannot proceed.";
                        case 429 -> "Too many attempts. Wait a minute.";
                        default -> "Private endpoint rejected the request.";
                    });
                try (InputStream in = c.getInputStream();
                    ByteArrayOutputStream out = new ByteArrayOutputStream()) {
                    byte[] chunk = new byte[8192];
                    int n;
                    while ((n = in.read(chunk)) != -1) {
                        if (out.size() + n > limit)
                            throw new IOException();
                        out.write(chunk, 0, n);
                    }
                    if (strict)
                        return SyncContract.response(out.toByteArray());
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
}
