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
}
