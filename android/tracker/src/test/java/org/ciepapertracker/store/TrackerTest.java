package org.ciepapertracker.store;
import static org.ciepapertracker.store.Domain.*;
import static org.junit.Assert.*;

import com.google.gson.*;
import java.io.*;
import java.nio.file.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.*;
import org.junit.*;
import org.junit.rules.TemporaryFolder;

public class TrackerTest {
    @Rule public TemporaryFolder temp = new TemporaryFolder();
    Tracker db;
    String fixture;
    @Before
    public void open() throws Exception {
        db = new Tracker(temp.getRoot());
        fixture = Files.readString(Path.of("../../tests/fixtures/standalone.json"));
    }
    @After
    public void close() {
        db.close();
    }
    JsonObject req(String action, String... args) {
        JsonObject r = new JsonObject();
        r.addProperty("action", action);
        r.addProperty("activation", db.s.activation());
        for (int i = 0; i < args.length; i += 2) r.addProperty(args[i], args[i + 1]);
        return r;
    }
    JsonObject preview(String format, String raw) throws Exception {
        return db.execute(req("preview", "format", format), raw);
    }
    void apply(JsonObject review) throws Exception {
        db.execute(req("apply", "token", string(review, "token")), null);
    }
    void seed() throws Exception {
        apply(preview("json", fixture));
    }
    JsonObject first(String table) {
        return db.s.tables().getAsJsonArray(table).get(0).getAsJsonObject();
    }
    JsonObject dump() {
        try {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            db.export(db.s.activation(), "recovery", out);
            return parse(out.toString(java.nio.charset.StandardCharsets.UTF_8));
        } catch (IOException e) {
            throw new AssertionError(e);
        }
    }
    JsonObject write(String table, JsonObject next, JsonObject old) {
        String id = string(next == null ? old : next, "id");
        JsonObject q = req(next == null ? "delete" : "save", "table", table, "id", id);
        q.add("previous", old);
        q.add("item", next);
        q.addProperty("revision", db.s.revision(table, id));
        return q;
    }
    void cascade() throws Exception {
        String p = string(first("papers"), "id");
        JsonObject impact = db.s.impact(p, null);
        assertEquals(2, impact.get("completed").getAsInt());
        assertEquals(1, impact.get("drafts").getAsInt());
        assertEquals(2, impact.get("mistakes").getAsInt());
        db.execute(req("cascade", "id", p, "revision", string(impact, "revision")), null);
    }
    void reopen() {
        db.close();
        db = new Tracker(temp.getRoot());
    }
    @Test
    public void initializesOnce() {
        assertEquals(5, db.s.tables().getAsJsonArray("subjects").size());
        JsonObject before = dump();
        reopen();
        assertEquals(before, dump());
        assertEquals(0, before.getAsJsonArray("operations").size());
        db.s.sql("PRAGMA user_version=99");
        assertThrows(IllegalArgumentException.class, () -> new Tracker(temp.getRoot()));
    }
    @Test
    public void portableAndRecovery() throws Exception {
        seed();
        assertEquals(parse(fixture), Transfer.portable(db.s));
        JsonObject attempt = first("attempts"), changed = attempt.deepCopy();
        changed.addProperty("earned", 0);
        db.execute(write("attempts", changed, attempt), null);
        JsonObject earlier = dump();
        cascade();
        JsonObject after = dump();
        assertEquals(15, after.getAsJsonArray("operations").size());
        seed();
        apply(preview("recovery", after.toString()));
        reopen();
        compare(after);
        boolean found = false;
        for (JsonElement point : db.execute(req("points"), null).getAsJsonArray("points")) {
            String name = point.getAsString();
            if (parse(Files.readString(temp.getRoot().toPath().resolve(name))).equals(after)) {
                found = true;
                apply(db.execute(req("point", "name", name), null));
                compare(after);
                break;
            }
        }
        assertTrue(found);
        apply(preview("recovery", earlier.toString()));
        compare(earlier);
    }
    void compare(JsonObject expected) {
        JsonObject actual = dump();
        for (String key : new String[] {"tables", "operations", "records", "workspace", "settings"})
            assertEquals(expected.get(key), actual.get(key));
    }
    @Test
    public void deletedCsvRowsBlockAll() throws Exception {
        seed();
        String csv = Transfer.csv(db.s);
        assertEquals(9, preview("csv", csv).get("skipped").getAsInt());
        cascade();
        reopen();
        JsonObject before = dump();
        String mixed;
        try (Store other = new Store(":memory:")) {
            mixed = csv + Transfer.csv(other).substring(Transfer.HEADER.length() + 2);
        }
        for (int i = 0; i < 2; i++) {
            Exception error = assertThrows(IllegalArgumentException.class, () -> preview("csv", mixed));
            for (String t : new String[] {"attempts", "papers", "thresholds"})
                for (JsonElement row : parse(fixture).getAsJsonObject("tables").getAsJsonArray(t))
                    assertTrue(error.getMessage().contains(string(row.getAsJsonObject(), "id")));
            assertEquals(before, dump());
        }
        JsonObject paper =
            parse(fixture).getAsJsonObject("tables").getAsJsonArray("papers").get(0).getAsJsonObject();
        assertThrows(Exception.class, () -> db.execute(write("papers", paper, null), null));
    }
    @Test
    public void staleSaveRejectedEvenAfterIdenticalRestore() throws Exception {
        seed();
        JsonObject a = first("attempts"), next = a.deepCopy();
        next.addProperty("notes", "late");
        JsonObject delayed = write("attempts", next, a);
        apply(preview("recovery", dump().toString()));
        JsonObject restored = dump();
        assertThrows(IllegalArgumentException.class, () -> db.execute(delayed, null));
        assertEquals(restored, dump());
    }
    @Test
    public void staleEditorCannotOverwriteAnotherConnection() throws Exception {
        try (Tracker other = new Tracker(temp.getRoot())) {
            JsonObject original = first("subjects");
            JsonObject competing = original.deepCopy();
            competing.addProperty("name", "Saved by the other editor");
            JsonObject late = original.deepCopy();
            late.addProperty("name", "Stale editor draft");
            JsonObject delayed = write("subjects", late, original);

            other.execute(write("subjects", competing, original), null);
            JsonObject afterSave = dump();
            IllegalArgumentException rejected = assertThrows(IllegalArgumentException.class,
                () -> db.execute(delayed, null));
            assertEquals("Record changed or deleted. Review before saving.", rejected.getMessage());
            assertEquals(afterSave, dump());
            assertEquals(competing, first("subjects"));
            assertEquals(1, afterSave.getAsJsonArray("operations").size());
        }
    }
    @Test
    public void staleReviews() throws Exception {
        seed();
        String id = string(first("papers"), "id");
        String token = string(db.s.impact(id, null), "revision");
        JsonObject review = preview("csv", Transfer.csv(db.s));
        JsonObject a = first("attempts"), next = a.deepCopy();
        next.addProperty("notes", "changed");
        JsonObject q = write("attempts", next, a);
        db.execute(q, null);
        assertThrows(Exception.class, () -> db.execute(q, null));
        assertThrows(Exception.class, () -> apply(review));
        assertThrows(Exception.class, () -> db.execute(req("cascade", "id", id, "revision", token), null));
        assertEquals(3, db.s.tables().getAsJsonArray("attempts").size());
    }
    @Test
    public void rollbackAtEveryStage() throws Exception {
        seed();
        JsonObject before = dump();
        for (int stage = 1; stage <= 16; stage++) {
            AtomicInteger remaining = new AtomicInteger(stage);
            db.s.checkpoint = () -> {
                if (remaining.decrementAndGet() == 0)
                    throw new IllegalStateException();
            };
            assertThrows(IllegalStateException.class, this::cascade);
            reopen();
            assertEquals(before, dump());
        }
    }
    @Test
    public void csvRoundtripAndThresholds() throws Exception {
        seed();
        String csv = Transfer.csv(db.s);
        String header = Transfer.THRESHOLDS + "\n";
        String line = "TEST,2025,May/Jun,1,2,test,manual,true,8,,,,4";
        assertThrows(Exception.class, () -> preview("thresholds", header + line));
        db.execute(write("thresholds", null, first("thresholds")), null);
        assertThrows(Exception.class, () -> preview("thresholds", header + line.replace(",2,", ",3,")));
        apply(preview("thresholds", header + line));
        assertEquals(1, preview("thresholds", header + line).get("skipped").getAsInt());
        db.close();
        db = new Tracker(temp.newFolder());
        apply(preview("csv", "\ufeff" + csv));
        assertEquals(3, db.s.tables().getAsJsonArray("attempts").size());
        assertEquals("draft\ntext", string(first("attempts"), "notes"));
    }
    @Test
    public void malformedBackupsAndInterruptedActivation() throws Exception {
        seed();
        JsonObject before = dump();
        for (String field : new String[] {"records", "tables", "operations", "checksum"}) {
            JsonObject bad = before.deepCopy();
            bad.remove(field);
            assertThrows(Exception.class, () -> preview("recovery", bad.toString()));
        }
        JsonObject bad = before.deepCopy();
        bad.getAsJsonArray("operations").get(2).getAsJsonObject().addProperty("revision", 99);
        assertThrows(Exception.class, () -> preview("recovery", bad.toString()));
        assertThrows(Exception.class,
            () -> preview("json", fixture.replace("\"files\": {}", "\"files\": {\"pdf\":1}")));
        JsonObject review = preview("json", fixture);
        db.s.checkpoint = () -> {
            throw new IllegalStateException();
        };
        assertThrows(Exception.class, () -> apply(review));
        reopen();
        assertEquals(before, dump());
    }
    @Test
    public void guardsAndValidation() throws Exception {
        seed();
        JsonObject before = dump();
        for (String t : new String[] {"topics", "components", "papers", "subjects"})
            assertThrows(Exception.class, () -> db.execute(write(t, null, first(t)), null));
        JsonObject d = first("attempts"), bad = d.deepCopy();
        for (double v : new double[] {-1, 11, Double.NaN}) {
            bad.addProperty("earned", v);
            assertThrows(Exception.class, () -> db.execute(write("attempts", bad, d), null));
        }
        db.execute(write("attempts", d, d), null);
        assertEquals(before, dump());
    }
    @Test
    public void simultaneousSaves() throws Exception {
        JsonObject s = first("subjects"), next = s.deepCopy();
        next.addProperty("name", "updated");
        JsonObject request = write("subjects", next, s);
        AtomicInteger wins = new AtomicInteger();
        try (ExecutorService pool = Executors.newFixedThreadPool(4)) {
            for (int i = 0; i < 12; i++)
                pool.submit(() -> {
                    try {
                        db.execute(request.deepCopy(), null);
                        wins.incrementAndGet();
                    } catch (Exception expected) {
                    }
                });
        }
        assertEquals(1, wins.get());
        reopen();
        assertEquals(1, dump().getAsJsonArray("operations").size());
    }
    @Test
    public void crudAndGroups() throws Exception {
        seed();
        for (String t :
            new String[] {"subjects", "components", "topics", "exams", "attempts", "thresholds", "papers"}) {
            JsonObject old = first(t), next = old.deepCopy();
            switch (t) {
                case "papers" -> {
                    next.addProperty("year", 2020);
                    assertThrows(Exception.class, () -> db.execute(write(t, next, old), null));
                    continue;
                }
                case "thresholds" -> next.addProperty("source", "manual");
                case "attempts" -> next.addProperty("notes", "REVIEW");
                case "components" -> next.addProperty("stage", "A2");
                default -> next.addProperty("name", "edited");
            }
            db.execute(write(t, next, old), null);
            assertEquals(2, db.s.revision(t, string(old, "id")));
        }
        cascade();
        for (String t : new String[] {"components", "topics", "exams", "subjects"})
            db.execute(write(t, null, first(t)), null);
        assertEquals(0, db.s.tables().getAsJsonArray("subjects").size());
        JsonObject empty = dump();
        apply(preview("recovery", empty.toString()));
        compare(empty);
    }
    @Test
    public void lowSpaceAndBackupFailure() throws Exception {
        seed();
        JsonObject before = dump(), a = first("attempts"), next = a.deepCopy();
        next.addProperty("notes", "x".repeat(4000));
        db.s.sql("PRAGMA max_page_count=" + db.s.one("PRAGMA page_count"));
        assertThrows(Exception.class, () -> db.execute(write("attempts", next, a), null));
        reopen();
        assertEquals(before, dump());
        JsonObject review = preview("json", fixture);
        db.beforeBackup = () -> {
            throw new IllegalStateException("Failed to write private backup");
        };
        assertThrows(Exception.class, () -> apply(review));
        reopen();
        assertEquals(before, dump());
    }
    @Test
    public void processDeath() throws Exception {
        seed();
        JsonObject before = dump();
        for (String mode : new String[] {"interrupt", "commit"}) {
            db.close();
            Process child =
                new ProcessBuilder(new File(System.getProperty("java.home"), "bin/java").getPath(), "-cp",
                    System.getProperty("tracker.classpath"), TrackerTest.class.getName(),
                    temp.getRoot().getAbsolutePath(), mode)
                    .redirectErrorStream(true)
                    .start();
            String message = new String(child.getInputStream().readAllBytes());
            assertEquals(message, 17, child.waitFor());
            db = new Tracker(temp.getRoot());
            if (mode.equals("interrupt"))
                assertEquals(before, dump());
            else {
                assertEquals(10, dump().getAsJsonArray("operations").size());
                assertEquals("persisted", string(first("attempts"), "notes"));
            }
        }
    }
    public static void main(String[] args) throws Exception {
        TrackerTest test = new TrackerTest();
        test.db = new Tracker(new File(args[0]));
        JsonObject a = test.first("attempts"), next = a.deepCopy();
        next.addProperty("notes", "persisted");
        if (args[1].equals("interrupt"))
            test.db.s.checkpoint = () -> Runtime.getRuntime().halt(17);
        test.db.execute(test.write("attempts", next, a), null);
        Runtime.getRuntime().halt(17);
    }
    @Test
    public void operationGrowth() throws Exception {
        seed();
        JsonObject a = db.s.tables().getAsJsonArray("attempts").get(2).getAsJsonObject();
        for (int i = 0; i < 100; i++) {
            JsonObject next = a.deepCopy();
            next.addProperty("notes", "draft " + i);
            db.execute(write("attempts", next, a), null);
            a = next;
        }
        System.out.println("100 draft updates. DB bytes "
            + new File(temp.getRoot(), "tracker.sqlite3").length() + " recovery bytes "
            + dump().toString().getBytes().length);
        JsonObject snapshot = dump();
        apply(preview("recovery", snapshot.toString()));
        compare(snapshot);
    }
    @Test
    public void crossPlatformFiles() throws Exception {
        String desktop = Files.readString(Path.of("../../tests/fixtures/standalone.csv"));
        apply(preview("csv", desktop));
        Path folder = Files.createDirectories(Path.of("build/interop"));
        for (String format : new String[] {"csv", "json"})
            try (OutputStream out = Files.newOutputStream(folder.resolve("study." + format))) {
                db.export(db.s.activation(), format, out);
            }
        JsonObject snapshot = dump();
        byte[] bytes = snapshot.toString().getBytes(java.nio.charset.StandardCharsets.UTF_8);
        JsonObject staged = db.select(req("preview", "format", "recovery"), new ByteArrayInputStream(bytes));
        File file = temp.getRoot().listFiles((dir, name) -> name.endsWith(".part"))[0];
        Files.writeString(file.toPath(), "tampered");
        assertThrows(Exception.class, () -> apply(staged));
        assertEquals(snapshot, dump());
        apply(db.select(req("preview", "format", "recovery"), new ByteArrayInputStream(bytes)));
        compare(snapshot);
    }
    @Test
    public void immutablePendingHistory() throws Exception {
        seed();
        for (String command : new String[] {"DELETE FROM sync_outbox", "UPDATE sync_outbox SET doc='{}'",
                 "INSERT OR REPLACE INTO sync_outbox SELECT * FROM sync_outbox"})
            assertThrows(Exception.class, () -> db.s.sql(command));
        assertEquals(9, dump().getAsJsonArray("operations").size());
    }
    @Test
    public void paperWithNewComponentIsAtomic() throws Exception {
        seed();
        JsonObject c = first("components"), p = first("papers");
        c.addProperty("id", uid());
        c.addProperty("variant", "3");
        p.addProperty("component", string(c, "id"));
        p.addProperty("id", uid());
        p.addProperty("year", 0);
        JsonObject r = write("papers", p, null);
        r.add("component", c);
        JsonObject before = dump();
        assertThrows(Exception.class, () -> db.execute(r, null));
        assertEquals(before, dump());
        p.addProperty("year", 2026);
        db.execute(r, null);
        JsonArray ops = dump().getAsJsonArray("operations");
        JsonObject first = ops.get(9).getAsJsonObject(), second = ops.get(10).getAsJsonObject();
        assertEquals(first.get("transaction"), second.get("transaction"));
        assertEquals(first.get("operation"), second.getAsJsonArray("dependencies").get(0));
    }
    JsonObject remoteScope() {
        JsonObject scope = new JsonObject();
        scope.addProperty("dataset", uid());
        scope.addProperty("epoch", uid());
        scope.addProperty("environment", "dev");
        scope.addProperty("protocol", 1);
        scope.addProperty("deployment", "a".repeat(32));
        scope.addProperty("endpoint", "https://example.test.ts.net:8443");
        return scope;
    }
    JsonArray snapshot() {
        JsonObject tables = parse(fixture).getAsJsonObject("tables");
        JsonObject attachment = new JsonObject();
        attachment.addProperty("paper", string(tables.getAsJsonArray("papers").get(0).getAsJsonObject(), "id"));
        attachment.addProperty("id", uid());
        attachment.addProperty("name", "test.pdf");
        attachment.addProperty("role", "Mark scheme");
        attachment.addProperty("digest", "a".repeat(64));
        tables.getAsJsonArray("attachments").add(attachment);
        JsonArray rows = new JsonArray();
        for (String t : TABLES) {
            for (JsonElement e : tables.getAsJsonArray(t)) {
                JsonObject d = e.getAsJsonObject(), r = new JsonObject();
                r.addProperty("table", t);
                r.addProperty("id", string(d, "id"));
                r.addProperty("sequence", rows.size() + 1);
                r.addProperty("revision", 3);
                r.addProperty("deleted", false);
                r.add("parent", parent(t) == null ? JsonNull.INSTANCE : d.get(key(t)));
                r.add("document", d);
                rows.add(r);
            }
        }
        JsonObject deleted = rows.get(0).getAsJsonObject().deepCopy();
        deleted.addProperty("id", uid());
        deleted.addProperty("sequence", rows.size() + 1);
        deleted.addProperty("deleted", true);
        deleted.add("document", JsonNull.INSTANCE);
        rows.add(deleted);
        return rows;
    }
    @Test
    public void bootstrapThenOfflineCascadeAndRecovery() throws Exception {
        JsonArray rows = snapshot();
        JsonObject scope = remoteScope();
        Bootstrap.State state = Bootstrap.state(db);
        Bootstrap.validate(temp.newFile(), scope, rows.size(), rows);
        Bootstrap.activate(db, state, scope, rows.size(), rows);
        assertNotEquals(db.s.activation(), state.activation());
        assertEquals("0", db.s.one("SELECT count(*) FROM sync_outbox"));
        assertEquals(1, db.s.tables().getAsJsonArray("attachments").size());
        assertEquals(0, Transfer.portable(db.s).getAsJsonObject("tables").getAsJsonArray("attachments").size());
        JsonObject old = first("subjects"), edited = old.deepCopy();
        edited.addProperty("name", "Offline");
        db.execute(write("subjects", edited, old), null);
        JsonObject op = dump().getAsJsonArray("operations").get(0).getAsJsonObject();
        assertEquals(3, op.get("baseRevision").getAsInt());
        assertEquals(old, op.get("base"));
        cascade();
        JsonObject exported = dump();
        assertEquals(Transfer.FULL_V3, string(exported, "format"));
        apply(preview("recovery", exported.toString()));
        reopen();
        assertEquals(exported.get("records"), dump().get("records"));
        assertEquals(exported.get("operations"), dump().get("operations"));
        assertEquals(scope, Bootstrap.state(db).scope());
        assertFalse(Bootstrap.state(db).fresh());
    }
    @Test
    public void interruptedOrStaleActivation() throws Exception {
        JsonObject before = dump();
        Bootstrap.State initial = Bootstrap.state(db);
        JsonArray rows = snapshot();
        JsonObject scope = remoteScope();
        rows.add(rows.get(0));
        assertThrows(Exception.class, () -> Bootstrap.activate(db, initial, scope, rows.size(), rows));
        reopen();
        assertEquals(before, dump());
        rows.remove(rows.size() - 1);
        seed();
        JsonObject history = dump();
        assertThrows(Exception.class, () -> Bootstrap.activate(db, initial, scope, rows.size(), rows));
        assertEquals(history, dump());
        assertFalse(Bootstrap.state(db).fresh());
    }
    @Test
    public void concurrentEditMakesReviewedActivationStale() throws Exception {
        Bootstrap.State reviewed = Bootstrap.state(db);
        JsonArray rows = snapshot();
        JsonObject scope = remoteScope();
        Bootstrap.validate(temp.newFile(), scope, rows.size(), rows);

        JsonObject original = first("subjects"), edit = original.deepCopy();
        edit.addProperty("name", "Saved during preview");
        JsonObject request = write("subjects", edit, original);
        CountDownLatch writeInProgress = new CountDownLatch(1);
        CountDownLatch activationStarted = new CountDownLatch(1);
        try (Tracker other = new Tracker(temp.getRoot());
             ExecutorService pool = Executors.newFixedThreadPool(2)) {
            other.s.checkpoint = () -> {
                writeInProgress.countDown();
                try {
                    assertTrue(activationStarted.await(3, TimeUnit.SECONDS));
                } catch (InterruptedException interrupted) {
                    Thread.currentThread().interrupt();
                    throw new AssertionError(interrupted);
                }
            };
            Future<JsonObject> saved = pool.submit(() -> other.execute(request, null));
            assertTrue(writeInProgress.await(3, TimeUnit.SECONDS));
            Future<IllegalArgumentException> rejected = pool.submit(() -> {
                activationStarted.countDown();
                return assertThrows(IllegalArgumentException.class,
                    () -> Bootstrap.activate(db, reviewed, scope, rows.size(), rows));
            });
            assertTrue(saved.get(8, TimeUnit.SECONDS).get("changed").getAsBoolean());
            assertEquals("Workspace changed", rejected.get(8, TimeUnit.SECONDS).getMessage());
        }
        JsonObject afterEdit = dump();
        reopen();
        assertEquals(afterEdit, dump());
        assertEquals(edit, first("subjects"));
        assertEquals(1, afterEdit.getAsJsonArray("operations").size());
        Bootstrap.State state = Bootstrap.state(db);
        assertEquals(reviewed.activation(), state.activation());
        assertEquals(reviewed.generation() + 1, state.generation());
        assertNull(state.scope());
        assertEquals(0, state.cursor());
    }
    @Test
    public void upgradeWithUnsentHistory() throws Exception {
        seed();
        cascade();
        JsonObject history = dump();
        downgradeV2();
        db.s.sql("DROP TABLE sync_baseline");
        db.s.sql("PRAGMA user_version=1");
        reopen();
        assertEquals(history, dump());
        assertEquals("3", db.s.one("PRAGMA user_version"));
        assertFalse(Bootstrap.state(db).fresh());
    }
    void downgradeV2() {
        for (String table : new String[] {"sync_delivery", "sync_remote_records", "sync_frozen", "sync_conflicts"})
            db.s.sql("DROP TABLE " + table);
        db.s.sql("DROP TRIGGER no_replace_outbox");
        db.s.sql("ALTER TABLE sync_state DROP COLUMN applied_cursor");
        db.s.sql("ALTER TABLE sync_state DROP COLUMN last_success");
        db.s.sql("ALTER TABLE sync_state DROP COLUMN history_source");
        db.s.sql("PRAGMA user_version=2");
    }

    @Test
    public void upgradeBaselineV2AndRestoreLegacyFile() throws Exception {
        JsonArray rows = snapshot();
        Bootstrap.activate(db, Bootstrap.state(db), remoteScope(), rows.size(), rows);
        JsonObject old = first("subjects"), edited = old.deepCopy();
        edited.addProperty("name", "Pending v2 change");
        db.execute(write("subjects", edited, old), null);
        JsonObject v3 = dump();
        JsonObject v2 = legacyDump(v3);
        downgradeV2();
        reopen();
        assertEquals(v3, dump());
        reopen();
        assertEquals(v3, dump());
        apply(preview("recovery", JSON.toJson(v2)));
        assertRecoveryContents(v3);
    }

    JsonObject legacyDump(JsonObject v3) {
        JsonObject legacy = Recovery.legacyHeader(db.s);
        var digest = Recovery.digest();
        digest.update(JSON.toJson(legacy).getBytes(java.nio.charset.StandardCharsets.UTF_8));
        for (JsonElement op : v3.getAsJsonArray("operations"))
            digest.update(JSON.toJson(op).getBytes(java.nio.charset.StandardCharsets.UTF_8));
        legacy.add("operations", v3.get("operations"));
        legacy.addProperty("checksum", Recovery.finish(digest));
        return legacy;
    }

    @Test
    public void restoreLegacyV1() throws Exception {
        seed();
        cascade();
        JsonObject before = dump(), legacy = legacyDump(before);
        assertEquals(Transfer.FULL, string(legacy, "format"));
        apply(preview("recovery", JSON.toJson(legacy)));
        reopen();
        assertRecoveryContents(before);
    }

    @Test
    public void recoverFrozenConflictedAndPending() throws Exception {
        JsonArray rows = snapshot();
        JsonObject scope = remoteScope();
        Bootstrap.activate(db, Bootstrap.state(db), scope, rows.size(), rows);
        for (int i = 0; i < 3; i++) {
            JsonObject old = first("subjects"), edit = old.deepCopy();
            edit.addProperty("name", "Local edit " + i);
            db.execute(write("subjects", edit, old), null);
        }
        JsonArray ops = dump().getAsJsonArray("operations");
        JsonObject first = ops.get(0).getAsJsonObject(), second = ops.get(1).getAsJsonObject();
        JsonObject payload = new JsonObject();
        payload.add("transaction", first.get("transaction"));
        payload.add("review", JsonNull.INSTANCE);
        JsonObject wire = first.deepCopy();
        for (String key : new String[] {"transaction", "revision", "state", "retries", "base"}) wire.remove(key);
        JsonArray members = new JsonArray();
        members.add(wire);
        payload.add("operations", members);
        String source = Bootstrap.state(db).device();
        byte[] logical = SyncContract.logical("push", scope, source, payload);
        db.s.sql("INSERT INTO sync_frozen VALUES(?,?,?)", string(first, "transaction"),
            new String(logical, java.nio.charset.StandardCharsets.UTF_8), SyncContract.fingerprint(logical));
        db.s.sql("UPDATE sync_delivery SET state='frozen' WHERE operation=?", string(first, "operation"));
        db.s.sql("UPDATE sync_delivery SET state='conflicted' WHERE operation=?", string(second, "operation"));
        JsonObject conflict = new JsonObject();
        conflict.addProperty("id", uid());
        conflict.addProperty("source", source);
        conflict.addProperty("version", 1);
        conflict.addProperty("reason", "Competing edit");
        conflict.add("scope", scope);
        JsonArray covered = new JsonArray();
        covered.add(second.get("operation"));
        conflict.add("operations", covered);
        JsonObject evidence = new JsonObject();
        evidence.add("base", second.get("base"));
        evidence.add("proposal", second.get("document"));
        evidence.add("incoming", first.get("base"));
        conflict.add("evidence", evidence);
        db.s.sql("INSERT INTO sync_conflicts VALUES(?,?)", string(conflict, "id"), JSON.toJson(conflict));
        JsonObject exported = dump();
        String activation = db.s.activation();
        apply(preview("recovery", JSON.toJson(exported)));
        reopen();
        assertRecoveryContents(exported);
        assertNotEquals(activation, db.s.activation());
        assertEquals(3, Delivery.outstanding(db.s));
    }

    void assertRecoveryContents(JsonObject before) throws Exception {
        JsonObject after = dump();
        assertEquals(before.get("generation").getAsLong() + 1, after.get("generation").getAsLong());
        JsonObject expected = before.deepCopy();
        for (String key : new String[] {"generation", "checksum"}) {
            expected.remove(key);
            after.remove(key);
        }
        for (String key : expected.keySet())
            assertTrue("Recovery field changed: " + key, expected.get(key).equals(after.get(key)));
        assertEquals(expected.keySet(), after.keySet());
    }

    @Test
    public void migrationFailureRollsBackAndRetries() throws Exception {
        JsonArray rows = snapshot();
        Bootstrap.activate(db, Bootstrap.state(db), remoteScope(), rows.size(), rows);
        JsonObject before = dump();
        downgradeV2();
        db.s.sql("UPDATE sync_baseline SET cursor=0");
        assertThrows(IllegalArgumentException.class, this::reopen);
        File path = new File(temp.getRoot(), "tracker.sqlite3");
        try (var connection = new androidx.sqlite.driver.bundled.BundledSQLiteDriver().open(path.getAbsolutePath())) {
            try (var stmt = connection.prepare("PRAGMA user_version")) {
                assertTrue(stmt.step());
                assertEquals(2, stmt.getLong(0));
            }
            try (var stmt = connection.prepare("SELECT name FROM sqlite_master WHERE name='sync_delivery'")) {
                assertFalse(stmt.step());
            }
            try (var stmt = connection.prepare("UPDATE sync_baseline SET cursor=" + rows.size())) {
                stmt.step();
            }
        }
        db = new Tracker(temp.getRoot());
        assertEquals(before, dump());
    }

    @Test
    public void receiptAheadOfCursorKeepsNewerWorkingCopy() throws Exception {
        JsonArray rows = snapshot();
        Bootstrap.activate(db, Bootstrap.state(db), remoteScope(), rows.size(), rows);
        JsonObject old = first("subjects"), accepted = old.deepCopy(), working = old.deepCopy();
        accepted.addProperty("name", "Accepted");
        working.addProperty("name", "Newer edit");
        db.execute(write("subjects", accepted, old), null);
        db.execute(write("subjects", working, accepted), null);
        JsonObject op = dump().getAsJsonArray("operations").get(0).getAsJsonObject();
        JsonObject receipt = new JsonObject();
        for (String key : new String[] {"transaction", "operation", "table", "id"})
            receipt.add(key, op.get(key));
        receipt.addProperty("source", Bootstrap.state(db).device());
        receipt.addProperty("revision", 4);
        receipt.addProperty("seq", rows.size() + 1);
        receipt.addProperty("fingerprint", "a".repeat(64));
        receipt.add("document", accepted);
        db.s.sql("UPDATE sync_delivery SET state='acknowledged',receipt=? WHERE operation=?",
            JSON.toJson(receipt), string(op, "operation"));
        db.s.sql("UPDATE sync_records SET doc=json_set(doc,'$.baseRevision',4,'$.base',json(?)) WHERE kind=? AND id=?",
            JSON.toJson(accepted), "subjects", string(old, "id"));
        JsonObject exported = dump();
        apply(preview("recovery", JSON.toJson(exported)));
        reopen();
        assertRecoveryContents(exported);
        assertEquals(working, first("subjects"));
        assertEquals(rows.size(), Bootstrap.state(db).cursor());
        assertEquals(1, Delivery.outstanding(db.s));
    }

    @Test
    public void frozenReplayKeepsSuccessorAndNeverAdvancesCursor() throws Exception {
        JsonArray rows = snapshot();
        JsonObject scope = remoteScope();
        Bootstrap.activate(db, Bootstrap.state(db), scope, rows.size(), rows);
        JsonObject original = first("subjects"), a = original.deepCopy(), b = original.deepCopy();
        a.addProperty("name", "Sent A");
        b.addProperty("name", "Offline B");
        db.execute(write("subjects", a, original), null);
        JsonObject opA = dump().getAsJsonArray("operations").get(0).getAsJsonObject();
        String source = Bootstrap.state(db).device();
        SyncStore.Frozen frozen;
        try (SyncRunner run = SyncRunner.acquire(db, db.s.activation())) {
            frozen = new SyncStore(db, run, scope, source).freeze(string(opA, "transaction"));
        }
        reopen();
        db.execute(write("subjects", b, a), null);
        JsonObject opB = dump().getAsJsonArray("operations").get(1).getAsJsonObject();
        JsonObject outcome = receipt(frozen, source, rows.size() + 1);
        try (SyncRunner run = SyncRunner.acquire(db, db.s.activation())) {
            SyncStore store = new SyncStore(db, run, scope, source);
            assertEquals(java.util.List.of(frozen), store.frozen());
            assertNull(store.freeze(string(opB, "transaction")));

            JsonObject altered = outcome.deepCopy();
            altered.getAsJsonArray("receipts").get(0).getAsJsonObject().addProperty("fingerprint", "0".repeat(64));
            assertThrows(IllegalArgumentException.class, () -> store.accept(frozen, altered));
            db.s.checkpoint = () -> { throw new IllegalStateException("Injected commit interruption"); };
            assertThrows(IllegalStateException.class, () -> store.accept(frozen, outcome));
            db.s.checkpoint = () -> {};
            assertEquals(java.util.List.of(frozen), store.frozen());
            assertEquals(2, Delivery.outstanding(db.s));
        }
        reopen();
        try (SyncRunner run = SyncRunner.acquire(db, db.s.activation())) {
            SyncStore store = new SyncStore(db, run, scope, source);
            assertEquals(java.util.List.of(frozen), store.frozen());
            store.accept(frozen, outcome);
            assertTrue(store.frozen().isEmpty());
            assertEquals(b, first("subjects"));
            assertEquals(rows.size(), Bootstrap.state(db).cursor());
            assertEquals(1, Delivery.outstanding(db.s));
            JsonObject echo = remoteGroup(rows.size(), a);
            echo.addProperty("source", source);
            echo.addProperty("transaction", frozen.transaction());
            echo.addProperty("next", rows.size() + 1);
            JsonObject event = echo.getAsJsonArray("entries").get(0).getAsJsonObject();
            event.add("operation", opA.get("operation"));
            event.addProperty("sequence", rows.size() + 1);
            store.pullClean(echo, rows.size() + 1);
            assertEquals(rows.size() + 1, Bootstrap.state(db).cursor());
            assertEquals(b, first("subjects"));
            SyncStore.Frozen successor = store.freeze(string(opB, "transaction"));
            JsonObject member = successor.payload().getAsJsonArray("operations").get(0).getAsJsonObject();
            assertEquals(opA.get("operation"), member.get("predecessor"));
            assertEquals(4, member.get("baseRevision").getAsInt());
            assertEquals(b, member.get("document"));
        }
        reopen();
        JsonObject exported = dump();
        apply(preview("recovery", JSON.toJson(exported)));
        assertRecoveryContents(exported);
    }

    private static JsonObject receipt(SyncStore.Frozen frozen, String source, long sequence) throws Exception {
        JsonObject op = frozen.payload().getAsJsonArray("operations").get(0).getAsJsonObject();
        JsonObject receipt = new JsonObject();
        for (String field : new String[] {"table", "id", "operation", "document"})
            receipt.add(field, op.get(field));
        receipt.addProperty("source", source);
        receipt.addProperty("transaction", frozen.transaction());
        receipt.addProperty("fingerprint", frozen.fingerprint());
        receipt.addProperty("revision", op.get("baseRevision").getAsLong() + 1);
        receipt.addProperty("seq", sequence);
        JsonArray receipts = new JsonArray();
        receipts.add(receipt);
        JsonObject outcome = new JsonObject();
        outcome.addProperty("status", "duplicate");
        outcome.addProperty("transaction", frozen.transaction());
        outcome.addProperty("fingerprint", frozen.fingerprint());
        outcome.add("receipts", receipts);
        return outcome;
    }

    @Test
    public void cleanPullRollsBackBadTailAndConflictingWorkingRecord() throws Exception {
        JsonArray rows = snapshot();
        JsonObject scope = remoteScope();
        Bootstrap.activate(db, Bootstrap.state(db), scope, rows.size(), rows);
        JsonObject old = first("subjects"), updated = old.deepCopy();
        updated.addProperty("name", "Laptop update");
        JsonObject group = remoteGroup(rows.size(), updated);
        String device = Bootstrap.state(db).device();
        try (SyncRunner run = SyncRunner.acquire(db, db.s.activation())) {
            SyncStore store = new SyncStore(db, run, scope, device);
            JsonObject partial = group.deepCopy();
            partial.addProperty("next", rows.size() + 5);
            assertThrows(IllegalArgumentException.class, () -> store.pullClean(partial, rows.size() + 5));
            assertEquals(old, first("subjects"));
            assertEquals(rows.size(), Bootstrap.state(db).cursor());
            store.pullClean(group, rows.size() + 4);
        }
        reopen();
        assertEquals(updated, first("subjects"));
        assertEquals(rows.size() + 4, Bootstrap.state(db).cursor());
        assertEquals(0, Delivery.outstanding(db.s));
        JsonObject changed = updated.deepCopy();
        changed.addProperty("name", "Local edit");
        db.execute(write("subjects", changed, updated), null);
        JsonObject competing = updated.deepCopy();
        competing.addProperty("name", "Competing laptop edit");
        JsonObject incoming = remoteGroup(rows.size() + 4, competing);
        incoming.getAsJsonArray("entries").get(0).getAsJsonObject().addProperty("revision", 5);
        try (SyncRunner run = SyncRunner.acquire(db, db.s.activation())) {
            SyncStore store = new SyncStore(db, run, scope, device);
            assertThrows(SyncStore.NeedsReview.class, () -> store.pullClean(incoming, rows.size() + 8));
        }
        assertEquals(rows.size() + 4, Bootstrap.state(db).cursor());
        assertEquals(changed, first("subjects"));
        JsonObject exported = dump();
        apply(preview("recovery", JSON.toJson(exported)));
        assertRecoveryContents(exported);
    }

    @Test
    public void conflictSurvivesRecoveryAndKeepsUnrelatedWorkEditable() throws Exception {
        JsonArray rows = snapshot();
        JsonObject scope = remoteScope();
        Bootstrap.activate(db, Bootstrap.state(db), scope, rows.size(), rows);
        JsonObject subject = first("subjects"), phone = subject.deepCopy(), laptop = subject.deepCopy();
        phone.addProperty("name", "Phone edit");
        laptop.addProperty("name", "Laptop edit");
        db.execute(write("subjects", phone, subject), null);
        String source = Bootstrap.state(db).device();
        JsonObject incoming = remoteGroup(rows.size(), laptop);
        try (SyncRunner run = SyncRunner.acquire(db, db.s.activation())) {
            SyncStore store = new SyncStore(db, run, scope, source);
            JsonObject incomplete = incoming.deepCopy();
            incomplete.addProperty("next", rows.size() + 5);
            assertThrows(IllegalArgumentException.class, () -> store.pull(incomplete, rows.size() + 5));
            assertNull(db.s.one("SELECT doc FROM sync_conflicts"));
            assertEquals(rows.size(), Bootstrap.state(db).cursor());
            assertFalse(store.pull(incoming, rows.size() + 4));
        }
        reopen();
        assertEquals(rows.size() + 4, Bootstrap.state(db).cursor());
        assertEquals(phone, first("subjects"));
        JsonObject conflict = parse(db.s.one("SELECT doc FROM sync_conflicts"));
        assertEquals(incoming, conflict.getAsJsonObject("evidence").get("incoming"));
        assertEquals("conflicted", db.s.one("SELECT state FROM sync_delivery"));
        assertThrows(IllegalArgumentException.class, () -> db.execute(write("subjects", laptop, phone), null));
        JsonObject independent = new JsonObject();
        independent.addProperty("id", uid());
        independent.addProperty("name", "Independent");
        independent.addProperty("code", "9999");
        db.execute(write("subjects", independent, null), null);
        JsonObject backup = dump();
        apply(preview("recovery", JSON.toJson(backup)));
        assertRecoveryContents(backup);
        assertThrows(IllegalArgumentException.class, () -> db.execute(write("subjects", laptop, phone), null));
    }

    @Test
    public void remoteCascadePreservesPendingChildAndParent() throws Exception {
        JsonArray rows = snapshot();
        JsonObject scope = remoteScope();
        Bootstrap.activate(db, Bootstrap.state(db), scope, rows.size(), rows);
        JsonObject paper = first("papers"), draft = first("attempts").deepCopy();
        draft.addProperty("id", uid());
        db.execute(write("attempts", draft, null), null);

        JsonObject incoming = remoteGroup(rows.size(), paper);
        JsonArray entries = new JsonArray();
        long seq = rows.size();
        for (String kind : new String[] {"attachments", "attempts", "thresholds", "papers"}) {
            for (JsonElement item : rows) {
                JsonObject row = item.getAsJsonObject();
                if (!kind.equals(string(row, "table"))) continue;
                JsonObject entry = new JsonObject();
                entry.addProperty("operation", uid());
                entry.add("table", row.get("table"));
                entry.add("id", row.get("id"));
                entry.addProperty("action", "delete");
                entry.addProperty("revision", 4);
                entry.addProperty("sequence", ++seq);
                entry.add("document", JsonNull.INSTANCE);
                entries.add(entry);
            }
        }
        incoming.add("entries", entries);
        incoming.addProperty("next", seq);
        try (SyncRunner run = SyncRunner.acquire(db, db.s.activation())) {
            assertFalse(new SyncStore(db, run, scope, Bootstrap.state(db).device()).pull(incoming, seq));
        }
        assertEquals(draft, db.s.doc("attempts", string(draft, "id")));
        assertEquals(paper, first("papers"));
        assertTrue(SyncConflicts.locked(db.s, "papers", string(paper, "id")));
        assertTrue(SyncConflicts.locked(db.s, "attempts", string(draft, "id")));
        JsonObject another = draft.deepCopy();
        another.addProperty("id", uid());
        assertThrows(IllegalArgumentException.class, () -> db.execute(write("attempts", another, null), null));
        JsonObject backup = dump();
        apply(preview("recovery", JSON.toJson(backup)));
        assertRecoveryContents(backup);
    }

    @Test
    public void manualExchangeRetriesLostUploadUnderRenewedRegistration() throws Exception {
        JsonArray rows = snapshot();
        JsonObject scope = remoteScope();
        Bootstrap.activate(db, Bootstrap.state(db), scope, rows.size(), rows);
        JsonObject old = first("subjects"), proposed = old.deepCopy();
        proposed.addProperty("name", "Offline work");
        db.execute(write("subjects", proposed, old), null);
        long anchor = rows.size();
        String device = Bootstrap.state(db).device(), initial = uid(), renewed = uid();
        JsonObject[] captured = new JsonObject[1];
        SyncRunner firstRun = SyncRunner.acquire(db, db.s.activation());
        SyncExchange first = new SyncExchange(db, firstRun, scope, device, initial, (path, body) -> {
            if (path.equals("status")) return status(scope, device, initial, anchor);
            assertEquals("push", path);
            captured[0] = body.getAsJsonArray("groups").get(0).getAsJsonObject().deepCopy();
            throw new IOException("response lost after commit");
        });
        assertThrows(IOException.class, first::exchange);
        reopen();

        JsonObject wire = captured[0], op = wire.getAsJsonArray("operations").get(0).getAsJsonObject();
        String tx = string(wire, "transaction");
        long high = anchor + 4;
        JsonObject echo = remoteGroup(anchor, proposed);
        echo.addProperty("source", device);
        echo.addProperty("transaction", tx);
        echo.getAsJsonArray("entries").get(0).getAsJsonObject().add("operation", op.get("operation"));
        byte[] bytes = SyncContract.logical("push", scope, device, wire);
        SyncStore.Frozen frozen = new SyncStore.Frozen(tx,
            new String(bytes, java.nio.charset.StandardCharsets.UTF_8), SyncContract.fingerprint(bytes));
        java.util.List<String> calls = new java.util.ArrayList<>();
        SyncRunner secondRun = SyncRunner.acquire(db, db.s.activation());
        SyncExchange second = new SyncExchange(db, secondRun, scope, device, renewed, (path, body) -> {
            calls.add(path);
            JsonObject response = status(scope, device, renewed, high);
            if (path.equals("status")) return response;
            if (path.equals("push")) {
                assertEquals(renewed, string(body, "registration"));
                assertEquals(wire, body.getAsJsonArray("groups").get(0));
                JsonArray outcomes = new JsonArray();
                outcomes.add(receipt(frozen, device, high));
                response.add("outcomes", outcomes);
            } else if (path.startsWith("changes?")) {
                response.addProperty("after", anchor);
                response.addProperty("through", high);
                response.addProperty("next", high);
                response.addProperty("hasMore", false);
                JsonArray groups = new JsonArray();
                groups.add(echo);
                response.add("groups", groups);
            } else {
                assertEquals("ack", path);
                assertEquals(high, body.get("cursor").getAsLong());
                response.add("conflicts", new JsonArray());
            }
            return response;
        });
        SyncExchange.Result result = second.exchange();
        assertEquals(java.util.List.of("status", "push", "changes?after=" + anchor + "&through=" + high,
            "status", "ack"), calls);
        assertEquals(high, result.cursor());
        assertEquals(0, result.remaining());
        assertEquals(proposed, first("subjects"));
    }

    @Test
    public void wrongRegistrationAndMalformedPageDoNotAdvance() throws Exception {
        JsonArray rows = snapshot();
        JsonObject scope = remoteScope();
        Bootstrap.activate(db, Bootstrap.state(db), scope, rows.size(), rows);
        String device = Bootstrap.state(db).device(), registration = uid();
        long anchor = rows.size();
        for (boolean wrongRegistration : new boolean[] {true, false}) {
            SyncRunner run = SyncRunner.acquire(db, db.s.activation());
            SyncExchange exchange = new SyncExchange(db, run, scope, device, registration, (path, body) -> {
                JsonObject response = status(scope, device, wrongRegistration ? uid() : registration, anchor + 1);
                if (!path.equals("status")) {
                    assertTrue(path.startsWith("changes?"));
                    response.addProperty("after", anchor);
                    response.addProperty("through", anchor + 1);
                    response.addProperty("next", anchor + 1);
                    response.addProperty("hasMore", false);
                    response.add("groups", new JsonArray());
                }
                return response;
            });
            assertThrows(IllegalArgumentException.class, exchange::exchange);
            assertEquals(anchor, Bootstrap.state(db).cursor());
        }
    }

    @Test
    public void reportRetryKeepsOriginalEvidenceAndAckDoesNotReleaseReview() throws Exception {
        JsonArray rows = snapshot();
        JsonObject scope = remoteScope();
        Bootstrap.activate(db, Bootstrap.state(db), scope, rows.size(), rows);
        JsonObject old = first("subjects"), local = old.deepCopy(), remote = old.deepCopy();
        local.addProperty("name", "Local proposal");
        remote.addProperty("name", "Remote proposal");
        db.execute(write("subjects", local, old), null);
        String device = Bootstrap.state(db).device(), registration = uid();
        long cursor = rows.size() + 4;
        try (SyncRunner owner = SyncRunner.acquire(db, db.s.activation())) {
            assertFalse(new SyncStore(db, owner, scope, device).pull(remoteGroup(rows.size(), remote), cursor));
        }

        JsonObject[] original = new JsonObject[1];
        for (boolean retry : new boolean[] {false, true}) {
            SyncRunner run = SyncRunner.acquire(db, db.s.activation());
            SyncExchange exchange = new SyncExchange(db, run, scope, device, registration, (path, body) -> {
                JsonObject result = status(scope, device, registration, cursor);
                if (path.equals("push")) {
                    JsonObject report = body.getAsJsonArray("reports").get(0).getAsJsonObject();
                    if (!retry) {
                        original[0] = report.deepCopy();
                        throw new IOException("report response lost");
                    }
                    assertEquals(original[0], report);
                    JsonObject outcome = new JsonObject();
                    outcome.add("report", report.get("id"));
                    outcome.add("conflict", report.get("id"));
                    outcome.addProperty("status", "duplicate");
                    outcome.addProperty("version", 1);
                    outcome.addProperty("fingerprint", SyncContract.fingerprint(
                        SyncContract.logical("conflict-report", scope, device, report)));
                    JsonArray outcomes = new JsonArray();
                    outcomes.add(outcome);
                    result.add("outcomes", outcomes);
                } else if (path.equals("ack")) {
                    assertEquals(original[0].get("id"), body.getAsJsonArray("conflicts").get(0));
                    JsonObject item = new JsonObject(), decision = new JsonObject();
                    item.add("id", original[0].get("id"));
                    item.addProperty("version", 2);
                    decision.addProperty("cursor", cursor + 1);
                    item.add("decision", decision);
                    JsonArray conflicts = new JsonArray();
                    conflicts.add(item);
                    result.add("conflicts", conflicts);
                } else {
                    assertEquals("status", path);
                }
                return result;
            });
            if (!retry) {
                assertThrows(IOException.class, exchange::exchange);
                reopen();
            } else {
                SyncExchange.Result result = exchange.exchange();
                assertTrue(result.decisionNeedsReconciliation());
                assertEquals(1, result.unresolved());
                assertEquals(cursor, result.cursor());
                assertEquals(local, first("subjects"));
            }
        }
    }

    @Test
    public void normalizedReceiptSurvivesRestartAndDecisionWaitsForEcho() throws Exception {
        JsonArray rows = snapshot();
        JsonObject scope = remoteScope();
        Bootstrap.activate(db, Bootstrap.state(db), scope, rows.size(), rows);
        JsonObject old = first("subjects"), local = old.deepCopy(), canonical = old.deepCopy();
        local.addProperty("name", "Offline  name");
        canonical.addProperty("name", "Offline name");
        db.execute(write("subjects", local, old), null);
        String source = Bootstrap.state(db).device();
        long anchor = rows.size(), boundary = anchor + 4;
        JsonObject echo = remoteGroup(anchor, canonical);
        try (SyncRunner run = SyncRunner.acquire(db, db.s.activation())) {
            SyncStore store = new SyncStore(db, run, scope, source);
            SyncStore.Frozen frozen = store.freeze(store.readyCandidates().get(0));
            JsonObject outcome = receipt(frozen, source, boundary);
            JsonObject member = outcome.getAsJsonArray("receipts").get(0).getAsJsonObject();
            member.add("document", canonical);
            store.accept(frozen, outcome);
            assertTrue(store.frozen().isEmpty());
            echo.addProperty("source", source);
            echo.addProperty("transaction", frozen.transaction());
            echo.getAsJsonArray("entries").get(0).getAsJsonObject().add("operation", member.get("operation"));
        }
        reopen();
        assertEquals(local, first("subjects"));
        JsonObject archived = dump();
        apply(preview("recovery", JSON.toJson(archived)));
        assertRecoveryContents(archived);
        JsonObject conflict = parse(db.s.one("SELECT doc FROM sync_conflicts"));
        JsonObject response = decision(conflict, boundary, "subjects", string(old, "id"), 4);
        try (SyncRunner run = SyncRunner.acquire(db, db.s.activation())) {
            SyncStore store = new SyncStore(db, run, scope, source);
            assertFalse(store.reconcile(response, anchor));
            assertTrue(store.pull(echo, boundary));
            assertEquals(local, first("subjects"));
            assertTrue(store.reconcile(response, boundary));
            assertTrue(store.reconcile(response, boundary));
        }
        assertEquals(canonical, first("subjects"));
        assertEquals("resolved", db.s.one("SELECT state FROM sync_delivery"));
        assertFalse(SyncConflicts.locked(db.s, "subjects", string(old, "id")));
        JsonObject backup = dump();
        apply(preview("recovery", JSON.toJson(backup)));
        assertRecoveryContents(backup);
    }

    @Test
    public void keepLaptopWithoutJournalMutationKeepsUnreviewedSuccessor() throws Exception {
        JsonArray rows = snapshot();
        JsonObject scope = remoteScope();
        Bootstrap.activate(db, Bootstrap.state(db), scope, rows.size(), rows);
        JsonObject old = first("subjects"), first = old.deepCopy(), successor = old.deepCopy();
        first.addProperty("name", "Approved review candidate");
        successor.addProperty("name", "Later draft");
        db.execute(write("subjects", first, old), null);
        String source = Bootstrap.state(db).device();
        SyncStore.Frozen frozen;
        try (SyncRunner run = SyncRunner.acquire(db, db.s.activation())) {
            SyncStore store = new SyncStore(db, run, scope, source);
            frozen = store.freeze(store.readyCandidates().get(0));
        }
        db.execute(write("subjects", successor, first), null);
        JsonObject outcome = new JsonObject();
        outcome.addProperty("status", "conflict");
        outcome.addProperty("conflict", uid());
        outcome.addProperty("transaction", frozen.transaction());
        outcome.addProperty("fingerprint", frozen.fingerprint());
        outcome.addProperty("version", 1);
        try (SyncRunner run = SyncRunner.acquire(db, db.s.activation())) {
            SyncStore store = new SyncStore(db, run, scope, source);
            store.reject(frozen, outcome);
            JsonObject archived = parse(db.s.one("SELECT doc FROM sync_conflicts"));
            assertEquals(1, archived.getAsJsonArray("operations").size());
            JsonObject decision = decision(archived, rows.size(), "subjects", string(old, "id"), 3);
            assertTrue(store.reconcile(decision, rows.size()));
            assertEquals(successor, first("subjects"));
            assertEquals(rows.size(), store.cursor());
            assertEquals(1, store.remaining());
            assertEquals(1, store.conflictIds(true).size());
        }
        reopen();
        JsonObject backup = dump();
        apply(preview("recovery", JSON.toJson(backup)));
        assertRecoveryContents(backup);
    }

    @Test
    public void decisionGroupExtendsExistingLockWithoutChangingReportedEvidence() throws Exception {
        JsonArray rows = snapshot();
        JsonObject scope = remoteScope();
        Bootstrap.activate(db, Bootstrap.state(db), scope, rows.size(), rows);
        JsonObject old = first("subjects"), proposed = old.deepCopy(), laptop = old.deepCopy();
        proposed.addProperty("name", "Pending");
        laptop.addProperty("name", "Laptop");
        db.execute(write("subjects", proposed, old), null);
        String source = Bootstrap.state(db).device();
        long first = rows.size() + 4, last = first + 5;
        try (SyncRunner run = SyncRunner.acquire(db, db.s.activation())) {
            SyncStore store = new SyncStore(db, run, scope, source);
            assertFalse(store.pull(remoteGroup(rows.size(), laptop), first));
            JsonObject conflict = parse(db.s.one("SELECT doc FROM sync_conflicts"));
            String id = string(conflict, "id");
            JsonObject report = store.report(id);
            JsonObject chosen = proposed.deepCopy();
            chosen.addProperty("name", "Reviewed choice");
            JsonObject decisionGroup = remoteGroup(first, chosen);
            JsonArray entries = decisionGroup.getAsJsonArray("entries");
            entries.get(0).getAsJsonObject().addProperty("revision", 5);
            JsonObject extra = new JsonObject();
            extra.addProperty("id", uid());
            extra.addProperty("name", "Other member of resolution");
            extra.addProperty("code", "9997");
            JsonObject created = entries.get(0).getAsJsonObject().deepCopy();
            created.addProperty("operation", uid());
            created.add("id", extra.get("id"));
            created.addProperty("action", "create");
            created.addProperty("revision", 1);
            created.addProperty("sequence", last);
            created.add("document", extra);
            entries.add(created);
            decisionGroup.addProperty("next", last);
            assertFalse(store.pull(decisionGroup, last));
            assertEquals(java.util.List.of(id), store.conflictIds(false));
            assertEquals(report, store.report(id));
            assertNull(db.s.doc("subjects", string(extra, "id")));
            assertTrue(store.reconcile(decision(conflict, last, "subjects", string(old, "id"), 5), last));
            assertEquals(chosen, first("subjects"));
            assertEquals(extra, db.s.doc("subjects", string(extra, "id")));
        }
        JsonObject backup = dump();
        apply(preview("recovery", JSON.toJson(backup)));
        assertRecoveryContents(backup);
    }

    private static JsonObject decision(JsonObject conflict, long cursor, String table, String id, int revision) {
        JsonObject expected = new JsonObject();
        expected.addProperty("table", table);
        expected.addProperty("id", id);
        expected.addProperty("revision", revision);
        expected.addProperty("deleted", false);
        JsonArray revisions = new JsonArray();
        revisions.add(expected);
        JsonObject decision = new JsonObject();
        decision.addProperty("resolution", uid());
        decision.addProperty("choice", "keep-laptop");
        decision.addProperty("cursor", cursor);
        decision.add("reviewedVersion", conflict.get("version"));
        decision.add("covered", conflict.get("operations"));
        decision.add("revisions", revisions);
        JsonObject envelope = new JsonObject();
        envelope.add("id", conflict.get("id"));
        envelope.addProperty("version", 2);
        envelope.add("decision", decision);
        return envelope;
    }

    @Test
    public void cascadeRequiresSeparatePdfReviewAndFreezesExactDigest() throws Exception {
        JsonArray rows = snapshot();
        JsonObject scope = remoteScope();
        Bootstrap.activate(db, Bootstrap.state(db), scope, rows.size(), rows);
        String paper = string(first("papers"), "id");
        JsonObject impact = db.s.impact(paper, null);
        db.reviewedCascade(req("cascade", "id", paper, "revision", string(impact, "revision")),
            SyncRunner.pickerTicket());
        JsonObject backup = dump();
        apply(preview("recovery", JSON.toJson(backup)));
        assertRecoveryContents(backup);
        String source = Bootstrap.state(db).device();
        try (SyncRunner run = SyncRunner.acquire(db, db.s.activation())) {
            SyncStore store = new SyncStore(db, run, scope, source);
            SyncStore.Frozen frozen = store.freeze(store.readyCandidates().get(0));
            JsonObject payload = frozen.payload();
            JsonArray operations = payload.getAsJsonArray("operations");
            JsonObject reviewed = payload.getAsJsonObject("review").getAsJsonArray("papers").get(0).getAsJsonObject();
            assertEquals(operations.size(), reviewed.getAsJsonArray("members").size());
            assertEquals("papers", string(operations.get(operations.size()-1).getAsJsonObject(), "table"));
            JsonObject file = reviewed.getAsJsonArray("attachments").get(0).getAsJsonObject();
            assertEquals("a".repeat(64), string(file, "digest"));
            assertEquals(3, file.get("revision").getAsInt());
            assertFalse(operations.get(0).getAsJsonObject().has("pdfReviewed"));
        }
        reopen();
    }

    private static JsonObject status(JsonObject scope, String device, String registration, long cursor) {
        JsonObject status = new JsonObject();
        status.add("scope", scope);
        status.addProperty("device", device);
        status.addProperty("registration", registration);
        status.addProperty("cursor", cursor);
        status.addProperty("incremental", true);
        return status;
    }

    private static JsonObject remoteGroup(long after, JsonObject updated) {
        JsonObject group = new JsonObject();
        group.addProperty("source", "laptop");
        group.addProperty("transaction", uid());
        group.addProperty("after", after);
        group.addProperty("next", after + 4);
        JsonObject entry = new JsonObject();
        entry.addProperty("operation", uid());
        entry.addProperty("table", "subjects");
        entry.add("id", updated.get("id"));
        entry.addProperty("action", "update");
        entry.addProperty("revision", 4);
        entry.addProperty("sequence", after + 4);
        entry.add("document", updated);
        JsonArray entries = new JsonArray();
        entries.add(entry);
        group.add("entries", entries);
        return group;
    }
}
