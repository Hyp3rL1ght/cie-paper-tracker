package org.ciepapertracker.dev;

import com.google.gson.*;
import com.sun.net.httpserver.*;
import java.io.*;
import java.net.InetSocketAddress;
import java.nio.file.*;
import java.security.KeyStore;
import java.util.concurrent.*;
import javax.net.ssl.*;
import org.ciepapertracker.store.*;

public final class Phase8TlsHarness {
    private static final String TOKEN = "synthetic-token";

    public static void main(String[] args) throws Exception {
        Path fixture = Path.of(args[0]);
        System.setProperty("javax.net.ssl.trustStore", fixture.resolve("loopback.p12").toString());
        System.setProperty("javax.net.ssl.trustStorePassword", "phase8fixture");
        if (args.length > 1) {
            replica(fixture, args[1]);
            return;
        }
        KeyStore keys = KeyStore.getInstance("PKCS12");
        try (InputStream stream = Files.newInputStream(fixture.resolve("loopback.p12"))) {
            keys.load(stream, "phase8fixture".toCharArray());
        }
        KeyManagerFactory factory = KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm());
        factory.init(keys, "phase8fixture".toCharArray());
        SSLContext serverTls = SSLContext.getInstance("TLS");
        serverTls.init(factory.getKeyManagers(), null, null);
        HttpsServer server = HttpsServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.setHttpsConfigurator(new HttpsConfigurator(serverTls));
        System.setProperty("phase8.fixture.endpoint", "https://localhost:" + server.getAddress().getPort());
        try (ExecutorService handlers = Executors.newCachedThreadPool();
             ExecutorService client = Executors.newSingleThreadExecutor();
             Tracker tracker = new Tracker(fixture.toFile())) {
            server.setExecutor(handlers);
            CountDownLatch headers = new CountDownLatch(1), upload = new CountDownLatch(1);
            CountDownLatch release = new CountDownLatch(1);
            java.util.concurrent.atomic.AtomicInteger requests = new java.util.concurrent.atomic.AtomicInteger();
            server.createContext("/api/sync/v1/status", exchange -> {
                try (exchange) {
                    if (!("Bearer " + TOKEN).equals(exchange.getRequestHeaders().getFirst("Authorization")))
                        throw new AssertionError("Missing test credential");
                    switch (requests.incrementAndGet()) {
                        case 1, 3 -> {
                            byte[] ok = "{}".getBytes(java.nio.charset.StandardCharsets.UTF_8);
                            exchange.sendResponseHeaders(200, ok.length);
                            exchange.getResponseBody().write(ok);
                        }
                        case 2 -> {
                            headers.countDown();
                            waitFor(release);
                        }
                        default -> {
                            exchange.sendResponseHeaders(200, 0);
                            while (release.getCount() != 0) {
                                exchange.getResponseBody().write(' ');
                                exchange.getResponseBody().flush();
                                try { Thread.sleep(250); }
                                catch (InterruptedException stopped) { Thread.currentThread().interrupt(); return; }
                            }
                        }
                    }
                }
            });
            server.createContext("/api/sync/v1/push", exchange -> {
                try (exchange) {
                    upload.countDown();
                    waitFor(release); // Intentionally do not drain the request.
                }
            });
            server.start();
            try {
                String activation = Bootstrap.state(tracker).activation();
                status(tracker, activation);
                cancel(tracker, activation, client, headers, "status", null);
                JsonObject body = new JsonObject();
                body.addProperty("document", "x".repeat(10 * 1024 * 1024));
                cancel(tracker, activation, client, upload, "push", body);
                status(tracker, activation);
                long start = System.nanoTime();
                try (SyncRunner run = SyncRunner.acquire(tracker, activation)) {
                    Future<JsonObject> result = client.submit(() -> Transport.incremental(run, "status", null, TOKEN));
                    Exception failure = failed(result, 70);
                    long seconds = TimeUnit.NANOSECONDS.toSeconds(System.nanoTime() - start);
                    if (!failure.getMessage().contains("deadline") || seconds < 55 || seconds > 69)
                        throw new AssertionError("Unexpected trickle failure after " + seconds + " seconds", failure);
                    System.out.println("PASS live TLS response, stalled headers, stalled upload, immediate retry, trickle deadline " + seconds + "s");
                }
                try (SyncRunner next = SyncRunner.acquire(tracker, activation)) { next.requireOwner(); }
            } finally {
                release.countDown();
                server.stop(0);
            }
        }
    }

    private static void replica(Path fixture, String phase) throws Exception {
        Path phone = Files.createDirectories(fixture.resolve("phone"));
        try (Tracker tracker = new Tracker(phone.toFile())) {
            Bootstrap.State state = Bootstrap.state(tracker);
            if (phase.equals("identity")) {
                System.out.println(state.device());
                return;
            }
            JsonObject auth = JsonParser.parseString(Files.readString(fixture.resolve("fixture-auth.json")))
                .getAsJsonObject();
            JsonObject scope = auth.getAsJsonObject("scope");
            String token = auth.get("token").getAsString(), registration = auth.get("registration").getAsString();
            System.setProperty("phase8.fixture.endpoint", scope.get("endpoint").getAsString());
            if (phase.equals("bootstrap")) {
                JsonObject page = Transport.send("snapshot", null, token, null);
                JsonObject header = page.getAsJsonObject("header");
                JsonArray rows = JsonParser.parseString(page.get("data").getAsString()).getAsJsonArray();
                if (!page.get("next").isJsonNull()) throw new AssertionError("Fixture should fit one page");
                Bootstrap.activate(tracker, state, scope, header.get("cursor").getAsLong(), rows);
                state = Bootstrap.state(tracker);
                JsonObject request = new JsonObject(), document = new JsonObject();
                document.addProperty("id", "6c27cb2d-6d39-49dc-81a3-4cb36d51af2d");
                document.addProperty("code", "7699");
                document.addProperty("name", "Offline phone subject");
                request.addProperty("activation", state.activation());
                request.addProperty("action", "save");
                request.addProperty("table", "subjects");
                request.add("id", document.get("id"));
                request.add("item", document);
                request.addProperty("revision", 0);
                request.add("previous", JsonNull.INSTANCE);
                tracker.execute(request, null);
                return;
            }
            if (phase.equals("phone-conflict")) {
                JsonObject load = new JsonObject();
                load.addProperty("action", "load");
                JsonObject result = tracker.execute(load, null);
                JsonObject original = result.getAsJsonObject("tables").getAsJsonArray("subjects").asList().stream()
                    .map(JsonElement::getAsJsonObject)
                    .filter(d -> d.get("name").getAsString().equals("Independent laptop subject")).findFirst().orElseThrow();
                JsonElement id = original.get("id");
                JsonObject current = result.getAsJsonArray("versions").asList().stream()
                    .map(JsonElement::getAsJsonObject).filter(d -> d.get("id").equals(id)).findFirst().orElseThrow();
                JsonObject next = original.deepCopy();
                next.addProperty("name", "Unreviewed phone edit");
                JsonObject request = new JsonObject();
                request.addProperty("activation", state.activation());
                request.addProperty("action", "save");
                request.addProperty("table", "subjects");
                request.add("id", id);
                request.add("item", next);
                request.add("previous", original);
                request.add("revision", current.get("revision"));
                tracker.execute(request, null);
                return;
            }
            try (SyncRunner run = SyncRunner.acquire(tracker, state.activation())) {
                JsonObject result = run.exchange(tracker, scope, state.device(), registration,
                    (path, body) -> Transport.incremental(run, path, body, token));
                boolean locked = phase.equals("verify-conflict");
                if (result.get("complete").getAsBoolean() == locked
                    || result.get("conflicts").getAsInt() != (locked ? 1 : 0))
                    throw new AssertionError("Unexpected exchange result: " + result);
                JsonObject load = new JsonObject();
                load.addProperty("action", "load");
                JsonArray subjects = tracker.execute(load, null).getAsJsonObject("tables").getAsJsonArray("subjects");
                String expected = switch (phase) {
                    case "verify-conflict" -> "Unreviewed phone edit";
                    case "verify-resolution" -> "Reviewed laptop edit";
                    default -> "Independent laptop subject";
                };
                int phoneCount = 0, laptopCount = 0;
                for (JsonElement item : subjects) {
                    String name = item.getAsJsonObject().get("name").getAsString();
                    if (name.equals("Offline phone subject")) phoneCount++;
                    if (name.equals(expected)) laptopCount++;
                }
                if (phoneCount != 1 || laptopCount != 1) throw new AssertionError("Replicas did not converge");
            }
        }
    }

    private static void waitFor(CountDownLatch latch) {
        try { latch.await(); }
        catch (InterruptedException stopped) { Thread.currentThread().interrupt(); }
    }

    private static void status(Tracker tracker, String activation) throws Exception {
        try (SyncRunner run = SyncRunner.acquire(tracker, activation)) {
            if (!Transport.incremental(run, "status", null, TOKEN).isEmpty())
                throw new AssertionError("Unexpected response");
        }
    }

    private static void cancel(Tracker tracker, String activation, ExecutorService client, CountDownLatch entered,
            String path, JsonObject body) throws Exception {
        try (SyncRunner run = SyncRunner.acquire(tracker, activation)) {
            Future<JsonObject> result = client.submit(() -> Transport.incremental(run, path, body, TOKEN));
            if (!entered.await(8, TimeUnit.SECONDS)) throw new AssertionError("TLS stall never began: " + path);
            run.close();
            if (!failed(result, 3).getMessage().contains("cancelled")) throw new AssertionError("Cancellation not reported");
        }
        try (SyncRunner next = SyncRunner.acquire(tracker, activation)) { next.requireOwner(); }
    }

    private static Exception failed(Future<JsonObject> future, long seconds) throws Exception {
        try { future.get(seconds, TimeUnit.SECONDS); }
        catch (ExecutionException failure) { return (Exception) failure.getCause(); }
        throw new AssertionError("Expected bounded failure");
    }
}
