package org.ciepapertracker.dev;
import android.app.AlertDialog;
import android.text.InputType;
import android.widget.*;
import com.getcapacitor.*;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.google.gson.*;
import java.io.*;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicInteger;
import org.ciepapertracker.store.*;

@CapacitorPlugin(name = "Pairing")
public final class PairingPlugin extends Plugin {
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final AtomicInteger session = new AtomicInteger();
    private JsonObject approval, header;
    private JsonArray rows;
    private Bootstrap.State original;
    private long previewTicket;
    private static final class Job {
        final String activation;
        boolean cancelled;
        SyncRunner run;
        Job(String activation) { this.activation = activation; }
    }
    private Job job;
    private volatile boolean destroyed;

    private void stop(String activation) {
        SyncRunner run;
        synchronized (this) {
            if (job == null || activation != null && !activation.equals(job.activation)) return;
            job.cancelled = true;
            run = job.run;
        }
        if (run != null) run.close();
    }

    private void start(PluginCall call) {
        Job submitted;
        synchronized (this) {
            String activation = call.getString("activation");
            if (activation == null || job != null || destroyed) {
                call.reject("An exchange is already active or the workspace changed.");
                return;
            }
            submitted = new Job(activation);
            job = submitted;
        }
        TrackerPlugin.afterSaves(() -> {
            try {
                worker.execute(() -> sync(call, submitted));
            } catch (RejectedExecutionException closed) {
                synchronized (this) { if (job == submitted) job = null; }
            }
        });
    }

    private void sync(PluginCall call, Job submitted) {
        File root = getContext().getNoBackupFilesDir();
        try (Tracker tracker = new Tracker(root)) {
            Bootstrap.State state = Bootstrap.state(tracker);
            require(submitted.activation.equals(state.activation()) && state.scope() != null);
            SyncRunner run = SyncRunner.acquire(tracker, submitted.activation);
            try (run) {
                synchronized (this) {
                    require(!submitted.cancelled && !destroyed);
                    submitted.run = run;
                }
                JsonObject auth = new Vault(root).read(submitted.activation);
                checkScope(auth.getAsJsonObject("scope"), state);
                require(state.device().equals(text(auth, "device")));
                JsonObject summary = run.exchange(tracker, state.scope(), state.device(), text(auth, "registration"),
                    (path, body) -> Transport.incremental(run, path, body, text(auth, "token")));
                summary.addProperty("message", summary.get("complete").getAsBoolean()
                    ? "Sync complete."
                    : "Sync saved. Pending: " + summary.get("pending") + ", conflicts: " + summary.get("conflicts") + ".");
                call.resolve(new JSObject(summary.toString()));
            }
        } catch (Transport.Failure failure) {
            call.reject(failure.getMessage());
        } catch (Exception failure) {
            call.reject("Sync stopped. Local work is preserved. Check the connection or reauthenticate and retry.");
        } finally {
            synchronized (this) { if (job == submitted) job = null; }
            if (!destroyed) getBridge().triggerWindowJSEvent("trackerResume");
        }
    }
    private static String text(JsonObject obj, String key) {
        return obj.get(key).getAsString();
    }
    private static void require(boolean condition) throws Transport.Failure {
        if (!condition)
            throw new Transport.Failure("Workspace or device mismatch. Local data preserved.");
    }
    @Override
    public Boolean shouldOverrideLoad(android.net.Uri uri) {
        return "https".equals(uri.getScheme()) && "localhost".equals(uri.getAuthority()) ? null
                                                                                           : Boolean.TRUE;
    }
    private void clear() {
        approval = null;
        rows = null;
        header = null;
        original = null;
        previewTicket = -1;
    }
    @Override
    protected void handleOnDestroy() {
        destroyed = true;
        stop(null);
        session.incrementAndGet();
        worker.shutdownNow();
    }
    @PluginMethod
    public void run(PluginCall call) {
        String action = call.getString("action", "");
        if (action.equals("sync")) {
            start(call);
            return;
        }
        if (action.equals("cancel-sync")) {
            stop(call.getString("activation", ""));
            call.resolve();
            return;
        }
        if (action.equals("unpair") || action.equals("begin"))
            stop(call.getString("activation", ""));
        if (action.equals("cancel") || action.equals("unpair"))
            session.incrementAndGet();
        int id = session.get();
        if (action.equals("begin")) {
            getActivity().runOnUiThread(() -> {
                LinearLayout box = new LinearLayout(getActivity());
                box.setOrientation(LinearLayout.VERTICAL);
                EditText url = new EditText(getActivity()), code = new EditText(getActivity());
                url.setText(BuildConfig.ENDPOINT);
                code.setHint("Eight-character pairing code");
                code.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
                code.setSaveEnabled(false);
                box.addView(url);
                box.addView(code);
                AlertDialog dialog =
                    new AlertDialog.Builder(getActivity())
                        .setTitle("Pair with DEV laptop")
                        .setView(box)
                        .setPositiveButton("Compare",
                            (d, w) -> {
                                if (!BuildConfig.ENDPOINT.equals(url.getText().toString())) {
                                    call.reject("Unapproved endpoint");
                                    return;
                                }
                                String entered = code.getText().toString().replace("-", "").trim();
                                code.setText("");
                                if (!entered.matches("[A-Za-z0-9]{8}")) {
                                    call.reject("Enter the eight-character code shown on the laptop.");
                                    return;
                                }
                                String secret = entered.toUpperCase(Locale.ROOT)
                                    .replace('O', '0').replace('I', '1').replace('L', '1');
                                worker.execute(() -> execute(call, action, id, secret));
                            })
                        .setNegativeButton("Cancel", (d, w) -> call.reject("Cancelled"))
                        .setOnCancelListener(d -> call.reject("Cancelled"))
                        .create();
                dialog.getWindow().addFlags(android.view.WindowManager.LayoutParams.FLAG_SECURE);
                dialog.show();
            });
        } else
            worker.execute(() -> execute(call, action, id, null));
    }
    private JsonObject scope() {
        JsonObject s = new JsonObject();
        s.addProperty("endpoint", BuildConfig.ENDPOINT);
        s.addProperty("environment", "dev");
        s.addProperty("protocol", 1);
        s.addProperty("deployment", BuildConfig.DEPLOYMENT);
        return s;
    }
    private void checkScope(JsonObject actual, Bootstrap.State state) throws Exception {
        JsonObject expected = scope();
        for (String k : new String[] {"dataset", "epoch"})
            expected.addProperty(k, UUID.fromString(text(actual, k)).toString());
        require(expected.equals(actual) && (state.scope() == null || state.scope().equals(actual)));
    }
    private void verify(JsonObject result, JsonObject auth, Bootstrap.State state) throws Exception {
        checkScope(result.getAsJsonObject("scope"), state);
        require(result.get("scope").equals(auth.get("scope")) && state.device().equals(text(result, "device"))
            && result.get("registration").equals(auth.get("registration"))
            && result.get("cursor").getAsLong() >= state.cursor());
    }
    private void execute(PluginCall call, String action, int id, String code) {
        File root = getContext().getNoBackupFilesDir();
        Vault vault = new Vault(root);
        JSObject out = new JSObject();
        try (Tracker tracker = new Tracker(root)) {
            Bootstrap.State state = Bootstrap.state(tracker);
            require(session.get() == id && state.activation().equals(call.getString("activation")));
            out.put("endpoint", BuildConfig.ENDPOINT);
            out.put("device", state.device());
            if (state.scope() != null)
                out.put("dataset", text(state.scope(), "dataset"));
            switch (action) {
                case "inspect" -> {
                    clear();
                    boolean eligible = Bootstrap.ownsHistory(tracker) && (state.scope() != null || state.fresh());
                    out.put("eligible", eligible);
                    String message = eligible
                        ? "Disconnected"
                        : "Existing study history protected. Export full Android recovery for review.";
                    if (vault.file.getBaseFile().exists()) {
                        try {
                            JsonObject auth = vault.read(state.activation());
                            out.put("registered", true);
                            out.put("dataset", text(auth.getAsJsonObject("scope"), "dataset"));
                            out.put("bootstrap", state.scope() == null && state.fresh());
                            message = state.scope() == null ? "Registered · bootstrap incomplete"
                                                            : "Paired · connection unchecked";
                        } catch (Exception lost) {
                            message = "Credential unavailable. Unpair locally and revoke on laptop.";
                        }
                    }
                    out.put("message", message);
                }
                case "cancel" -> clear();
                case "unpair" -> {
                    clear();
                    long ticket = SyncRunner.pickerTicket();
                    SyncRunner.credentialWrite(ticket, () -> {
                        require(state.activation().equals(Bootstrap.state(tracker).activation()) && !destroyed);
                        vault.erase();
                    });
                }
                case "begin" -> {
                    clear();
                    require(Bootstrap.ownsHistory(tracker) && (state.fresh() || state.scope() != null));
                    require(code.matches("[0-9A-HJKMNP-TV-Z]{8}"));
                    JsonObject body = new JsonObject();
                    String nonce = UUID.randomUUID().toString();
                    body.addProperty("action", "begin");
                    body.addProperty("code", code);
                    body.addProperty("device", state.device());
                    body.addProperty("nonce", nonce);
                    body.add("scope", state.scope() == null ? scope() : state.scope());
                    JsonObject result = Transport.send("pair", body, null, null);
                    JsonObject s = result.getAsJsonObject("scope");
                    checkScope(s, state);
                    String handle = text(result, "handle");
                    String hash = Transport.hash(code + "|" + state.device() + "|" + nonce + "|" + handle
                        + "|" + text(s, "dataset") + "|" + text(s, "epoch") + "|" + BuildConfig.DEPLOYMENT);
                    String match = String.format(
                        Locale.ROOT, "%08d", Long.parseLong(hash.substring(0, 12), 16) % 100000000);
                    original = state;
                    approval = new JsonObject();
                    approval.addProperty("action", "confirm");
                    approval.addProperty("device", state.device());
                    approval.addProperty("handle", handle);
                    approval.addProperty("match", match);
                    approval.add("scope", s);
                    out.put("dataset", text(s, "dataset"));
                    out.put("match", match);
                }
                case "confirm" -> {
                    require(state.equals(original) && approval != null
                        && text(approval, "match").equals(call.getString("match")));
                    long ticket = SyncRunner.pickerTicket();
                    JsonObject auth = Transport.send("pair", approval, null, null);
                    require(session.get() == id && auth.get("scope").equals(approval.get("scope"))
                        && state.device().equals(text(auth, "device")));
                    require(state.equals(Bootstrap.state(tracker)));
                    SyncRunner.credentialWrite(ticket, () -> {
                        require(session.get() == id && !destroyed && state.equals(Bootstrap.state(tracker)));
                        vault.save(state.activation(), auth);
                    });
                    clear();
                    try {
                        verify(Transport.send("status", null, text(auth, "token"), null), auth, state);
                    } catch (IOException offline) {
                        out.put("message", "Registration saved. Check the connection before continuing.");
                    }
                }
                case "check", "preview", "activate" -> {
                    long ticket = SyncRunner.pickerTicket();
                    JsonObject auth = vault.read(state.activation());
                    String token = text(auth, "token");
                    JsonObject status = Transport.send("status", null, token, null);
                    verify(status, auth, state);
                    if (action.equals("preview")) {
                        clear();
                        require(state.fresh());
                        original = state;
                        previewTicket = ticket;
                        download(root, state, auth, id, out);
                    } else if (action.equals("activate")) {
                        require(
                            state.equals(original) && header != null && rows != null && session.get() == id);
                        verify(header, auth, state);
                        require(header.get("cursor").getAsLong() <= status.get("cursor").getAsLong());
                        SyncRunner.credentialWrite(previewTicket, () -> {
                            require(session.get() == id && !destroyed);
                            String activation = Bootstrap.activate(
                                tracker, state, stateScope(header), header.get("cursor").getAsLong(), rows);
                            try {
                                vault.save(activation, auth);
                            } catch (Exception lost) {
                                out.put("credentialLost", true);
                            }
                        });
                        clear();
                        out.put("replaced", true);
                    }
                }
                default -> throw new IOException();
            }
            call.resolve(out);
        } catch (Transport.Failure e) {
            call.reject(e.getMessage());
        } catch (Exception e) {
            call.reject("Check private connection, credential and available storage. Retry from Settings.");
        }
    }
    private JsonObject stateScope(JsonObject h) {
        return h.getAsJsonObject("scope");
    }
    private void download(File root, Bootstrap.State state, JsonObject auth, int id, JSObject out)
        throws Exception {
        String page = null;
        StringBuilder hashes = new StringBuilder();
        JsonArray all = new JsonArray();
        int index = 0, size = 0;
        do {
            require(id == session.get());
            JsonObject result = Transport.send("snapshot", null, text(auth, "token"), page);
            JsonObject h = result.getAsJsonObject("header");
            verify(h, auth, state);
            if (index == 0)
                header = h;
            require(header.equals(h) && result.get("index").getAsInt() == index++);
            String data = text(result, "data");
            size += data.length();
            require(size <= 64 * 1024 * 1024 && index <= 1024);
            hashes.append(Transport.hash(data));
            all.addAll(
                new GsonBuilder().setStrictness(Strictness.STRICT).create().fromJson(data, JsonArray.class));
            page = result.get("next").isJsonNull() ? null : text(result, "next");
        } while (page != null);
        require(all.size() == header.get("records").getAsInt() && index == header.get("count").getAsInt()
            && text(header, "digest").equals(Transport.hash(hashes.toString())));
        Bootstrap.validate(File.createTempFile("bootstrap-", ".sqlite", root), stateScope(header),
            header.get("cursor").getAsLong(), all);
        int deleted = 0, drafts = 0, attachments = 0;
        for (JsonElement item : all) {
            JsonObject row = item.getAsJsonObject();
            if (row.get("deleted").getAsBoolean())
                deleted++;
            else if (text(row, "table").equals("attachments"))
                attachments++;
            else if (text(row, "table").equals("attempts")
                && text(row.getAsJsonObject("document"), "status").equals("Draft"))
                drafts++;
        }
        require(id == session.get());
        rows = all;
        out.put("preview",
            (all.size() - deleted) + " records including " + drafts + " drafts and " + attachments
                + " attachment references · " + deleted + " deletions · no PDF files");
    }
}
