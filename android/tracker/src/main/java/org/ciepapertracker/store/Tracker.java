package org.ciepapertracker.store;

import static org.ciepapertracker.store.Domain.*;

import com.google.gson.*;
import java.io.*;
import java.nio.*;
import java.nio.charset.StandardCharsets;
import java.util.*;

public final class Tracker implements AutoCloseable {
    final Store s;
    final File root;
    private Review review;
    private File selected;
    void discard() {
        if (review != null && review.file != null && review.file.getName().endsWith(".part"))
            review.file.delete();
        review = null;
    }
    private record
        Review(String format, String raw, File file, String digest, String token, long generation) {}
    private static final int LIMIT = 8 * 1024 * 1024;
    public Tracker(File directory) {
        root = directory;
        s = new Store(new File(root, "tracker.sqlite3").getAbsolutePath());
    }
    public synchronized void close() {
        discard();
        s.close();
    }
    public static String read(InputStream input) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] chunk = new byte[16384];
        int size;
        while ((size = input.read(chunk)) != -1) {
            check(out.size() + size <= LIMIT, "Import exceeds 8 MiB");
            out.write(chunk, 0, size);
        }
        return StandardCharsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(out.toByteArray())).toString();
    }
    private void active(String activation) {
        check(s.activation().equals(activation), "Workspace replaced. Reload before editing.");
    }
    public synchronized void export(String activation, String format, OutputStream out) throws IOException {
        s.sql("BEGIN");
        try {
            active(activation);
            exportSnapshot(format, out);
        } finally {
            s.sql("ROLLBACK");
        }
    }
    private void exportSnapshot(String format, OutputStream out) throws IOException {
        check(format.matches("csv|json|recovery"), "Unknown export");
        if (format.equals("recovery")) {
            Recovery.write(s, out);
            return;
        }
        byte[] data = (format.equals("csv") ? Transfer.csv(s) : JSON.toJson(Transfer.portable(s)))
                          .getBytes(StandardCharsets.UTF_8);
        check(data.length <= LIMIT, "Export exceeds 8 MiB. Use full recovery.");
        out.write(data);
    }
    private File point(String name) {
        check(name.matches("pre-restore-[0-9]+-[a-f0-9-]{36}\\.json"), "Invalid recovery point");
        return new File(root, name);
    }
    public synchronized JsonObject select(JsonObject request, InputStream stream) throws IOException {
        return select(request, stream, SyncRunner.pickerTicket());
    }
    public synchronized JsonObject select(JsonObject request, InputStream stream, long ticket) throws IOException {
        // Provider IO must not hold the process-wide gate. Check again when admitting the preview.
        return selectFile(request, stream, ticket);
    }
    private JsonObject selectFile(JsonObject request, InputStream stream, long ticket) throws IOException {
        if (!"recovery".equals(string(request, "format")))
            return execute(request, read(stream), ticket);
        selected = File.createTempFile("import-", ".part", root);
        try {
            try (OutputStream out = new FileOutputStream(selected)) {
                copy(stream, out);
            }
            return execute(request, null, ticket);
        } finally {
            if (review == null || review.file != selected)
                selected.delete();
            selected = null;
        }
    }
    private String copy(InputStream in, OutputStream out) throws IOException {
        java.security.MessageDigest hash = Recovery.digest();
        byte[] chunk = new byte[16384];
        int size;
        while ((size = in.read(chunk)) != -1) {
            if (out != null) {
                check(root.getUsableSpace() > 2L * LIMIT, "Insufficient space for staging");
                out.write(chunk, 0, size);
            }
            hash.update(chunk, 0, size);
        }
        return Recovery.finish(hash);
    }
    private String digest(String raw, File file) throws IOException {
        if (file == null)
            return Transfer.hash(raw);
        try (InputStream in = new FileInputStream(file)) {
            return copy(in, null);
        }
    }
    private static void restore(Store target, String format, String raw, File file) throws IOException {
        if (format.equals("json"))
            Transfer.restore(target, parse(raw));
        else
            try (InputStream in = file == null
                    ? new ByteArrayInputStream(raw.getBytes(StandardCharsets.UTF_8))
                    : new FileInputStream(file)) {
                Recovery.restore(target, in);
            }
    }
    Runnable beforeBackup = () -> {};
    void protect() throws IOException {
        beforeBackup.run();
        long bytes =
            Long.parseLong(s.one("SELECT page_count*page_size FROM pragma_page_count,pragma_page_size"));
        check(root.getUsableSpace() > bytes * 2L, "Insufficient space for recovery");
        File stage = File.createTempFile("recovery-", ".part", root);
        try {
            try (FileOutputStream out = new FileOutputStream(stage)) {
                Recovery.write(s, out);
                out.getFD().sync();
            }
            try (Store copy = new Store(":memory:"); InputStream in = new FileInputStream(stage)) {
                Recovery.restore(copy, in);
                check(Recovery.header(copy).equals(Recovery.header(s)), "Recovery write failed");
            }
            check(stage.renameTo(
                      new File(root, "pre-restore-" + System.currentTimeMillis() + "-" + uid() + ".json")),
                "Could not publish recovery point");
        } finally {
            if (stage.exists())
                stage.delete();
        }
    }
    private JsonObject preview(String format, String raw, File file) throws IOException {
        discard();
        check(format.matches("json|recovery|thresholds|csv"), "Unknown import format");
        JsonObject result;
        if (format.equals("json") || format.equals("recovery")) {
            try (Store stage = new Store(":memory:")) {
                restore(stage, format, raw, file);
                result = new JsonObject();
                result.addProperty("records",
                    stage.one("SELECT count(*) FROM sync_records WHERE json_extract(doc,'$.deleted')=0"));
                result.addProperty("pending", Delivery.outstanding(stage));
                result.addProperty("replacing",
                    s.one("SELECT count(*) FROM sync_records WHERE json_extract(doc,'$.deleted')=0"));
                result.addProperty("replacingPending", Delivery.outstanding(s));
            }
        } else {
            s.sql("SAVEPOINT review");
            try {
                result = Transfer.merge(s, raw, format.equals("thresholds"));
            } finally {
                s.sql("ROLLBACK TO review");
                s.sql("RELEASE review");
            }
        }
        review = new Review(format, raw, file, digest(raw, file), uid(), s.generation());
        result.addProperty("token", review.token);
        return result;
    }
    private boolean apply(String token) throws IOException {
        Review r = review;
        check(r != null && r.token.equals(token) && r.generation == s.generation()
                && r.digest.equals(digest(r.raw, r.file)),
            "Preview again before continuing");
        if (r.format.equals("csv") || r.format.equals("thresholds"))
            return Transfer.merge(s, r.raw, r.format.equals("thresholds")).get("added").getAsInt() > 0;
        protect();
        restore(s, r.format, r.raw, r.file);
        s.sql("UPDATE sync_state SET generation=max(generation,CAST(? AS INTEGER))",
            Long.toString(r.generation));
        return true;
    }
    public synchronized JsonObject execute(JsonObject request, String input) throws IOException {
        return execute(request, input, null);
    }
    public synchronized JsonObject execute(JsonObject request, String input, Long ticket) throws IOException {
        return execute(request, input, ticket, false);
    }
    public synchronized JsonObject reviewedCascade(JsonObject request, long ticket) throws IOException {
        check(string(request, "action").equals("cascade"), "Expected reviewed cascade");
        return execute(request, null, ticket, true);
    }
    private JsonObject execute(JsonObject request, String input, Long ticket, boolean pdfReviewed) throws IOException {
        SyncRunner.GATE.lock();
        try {
            String action = string(request, "action");
            if (ticket != null)
                SyncRunner.checkPicker(ticket);
            if (!Set.of("load", "points", "cancel", "impact").contains(action))
                SyncRunner.idle();
            return transact(request, input, pdfReviewed);
        } finally {
            SyncRunner.GATE.unlock();
        }
    }
    private JsonObject transact(JsonObject request, String input, boolean pdfReviewed) throws IOException {
        s.touched.clear();
        s.sql("BEGIN IMMEDIATE");
        try {
            JsonObject result = new JsonObject();
            boolean changed = false;
            String action = string(request, "action");
            if (!action.equals("load"))
                active(string(request, "activation"));
            switch (action) {
                case "load" -> {
                    result.add("tables", s.tables());
                    result.add("versions",
                        s.rows("SELECT doc FROM sync_records WHERE json_extract(doc,'$.deleted')=0"));
                }
                case "cancel" -> discard();
                case "points" -> {
                    String[] files =
                        root.list((dir, name) -> name.startsWith("pre-restore-") && name.endsWith(".json"));
                    check(files != null, "Cannot list recovery points");
                    Arrays.sort(files, Collections.reverseOrder());
                    result.add("points", JSON.toJsonTree(files));
                }
                case "preview" -> result = preview(string(request, "format"), input, selected);
                case "point" -> result = preview("recovery", null, point(string(request, "name")));
                case "apply" -> {
                    try {
                        changed = apply(string(request, "token"));
                    } finally {
                        discard();
                    }
                }
                case "impact" -> result.add("impact", s.impact(uuid(string(request, "id")), null));
                case "cascade" -> {
                    String id = uuid(string(request, "id")), group = uid();
                    check(string(s.impact(id, null), "revision").equals(string(request, "revision")),
                        "Paper changed. Refresh counts.");
                    s.impact(id, group, pdfReviewed);
                    changed = s.change("papers", id, null, group, uid());
                }
                case "save", "delete" -> {
                    String t = string(request, "table"), id = uuid(string(request, "id"));
                    kind(t);
                    check(!t.equals("papers") || action.equals("save"), "Review paper deletion first");
                    JsonObject old = s.doc(t, id);
                    JsonObject prior = missing(request, "previous")
                        ? null
                        : validate(t, request.getAsJsonObject("previous"));
                    check(
                        Objects.equals(old, prior) && request.get("revision").getAsInt() == s.revision(t, id),
                        "Record changed or deleted. Review before saving.");
                    JsonObject next = action.equals("save") ? request.getAsJsonObject("item") : null;
                    if (action.equals("save"))
                        check(next != null, "Missing document");
                    String group = uid();
                    if (request.has("component")) {
                        check(next != null && t.equals("papers"), "Expected a paper");
                        String component = string(next, "component");
                        check(s.meta("components", component) == null, "Component identity is already used");
                        s.change("components", component, request.getAsJsonObject("component"), group, uid());
                    }
                    changed = s.change(t, id, next, group, uid());
                    result.addProperty("revision", s.revision(t, id));
                    result.add("item", next);
                    result.addProperty("id", id);
                    result.addProperty("table", t);
                }
                default -> throw new IllegalArgumentException("Unknown tracker action");
            }
            if (changed) {
                s.sql("UPDATE sync_state SET generation=generation+1");
                result.add("ids", JSON.toJsonTree(s.touched));
                s.checkpoint.run();
                discard();
            }
            result.addProperty("changed", changed);
            result.addProperty("activation", s.activation());
            result.addProperty("generation", s.generation());
            s.sql("COMMIT");
            return result;
        } catch (IOException | RuntimeException | Error failure) {
            try {
                s.sql("ROLLBACK");
            } catch (RuntimeException alreadyRolledBack) {
                failure.addSuppressed(alreadyRolledBack);
            }
            throw failure;
        }
    }
}
