package org.ciepapertracker.store;

import com.google.gson.JsonObject;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.util.concurrent.*;
import org.junit.Rule;
import org.junit.Test;
import org.junit.rules.TemporaryFolder;
import static org.junit.Assert.*;

public class SyncRunnerTest {
    @Rule public TemporaryFolder temp = new TemporaryFolder();

    @Test
    public void ownsWorkspaceAcrossConnectionsAndInvalidatesPickers() throws Exception {
        try (Tracker first = new Tracker(temp.getRoot()); Tracker second = new Tracker(temp.getRoot())) {
            String activation = first.s.activation();
            long ticket = SyncRunner.pickerTicket();
            JsonObject apply = request("apply", activation);
            try (SyncRunner run = SyncRunner.acquire(first, activation)) {
                assertThrows(IllegalArgumentException.class, () -> second.execute(apply, null));
                assertThrows(IllegalArgumentException.class, () -> SyncRunner.acquire(second, activation));
                assertTrue(second.execute(request("load", activation), null).has("tables"));
            }
            JsonObject preview = request("preview", activation);
            preview.addProperty("format", "json");
            assertThrows(IllegalArgumentException.class,
                () -> second.select(preview, new ByteArrayInputStream(new byte[0]), ticket));
            assertThrows(IllegalArgumentException.class, () -> SyncRunner.acquire(second, "stale"));
        }
    }

    @Test
    public void cancellationFencesHungWorkerWithoutWaitingForDisconnect() throws Exception {
        try (Tracker tracker = new Tracker(temp.getRoot());
             SyncRunner first = SyncRunner.acquire(tracker, tracker.s.activation());
             ExecutorService supervisor = Executors.newSingleThreadExecutor()) {
            CountDownLatch entered = new CountDownLatch(1), finish = new CountDownLatch(1);
            CountDownLatch disconnected = new CountDownLatch(1);
            Future<String> answer = supervisor.submit(() -> first.request(() -> {
                entered.countDown();
                while (true) {
                    try {
                        finish.await();
                        return "late";
                    } catch (InterruptedException ignored) {
                        // Model transport ignoring thread interruption.
                    }
                }
            }, disconnected::countDown));
            try {
                assertTrue(entered.await(2, TimeUnit.SECONDS));
                first.close();
                assertTrue(IOException.class.isInstance(
                    assertThrows(ExecutionException.class, () -> answer.get(2, TimeUnit.SECONDS)).getCause()));
                assertTrue(disconnected.await(2, TimeUnit.SECONDS));
                JsonObject edit = request("save", tracker.s.activation());
                JsonObject item = tracker.s.tables().getAsJsonArray("subjects").get(0).getAsJsonObject();
                edit.addProperty("table", "subjects");
                edit.add("id", item.get("id"));
                edit.add("previous", item.deepCopy());
                edit.addProperty("revision", 1);
                item.addProperty("name", "Saved after cancellation");
                edit.add("item", item);
                assertTrue(tracker.execute(edit, null).get("changed").getAsBoolean());
                try (SyncRunner next = SyncRunner.acquire(tracker, tracker.s.activation())) {
                    first.close();
                    assertThrows(IllegalArgumentException.class, first::requireOwner);
                    assertEquals("ready", next.request(() -> "ready", () -> {}));
                }
            } finally {
                finish.countDown();
            }
        }
    }

    @Test
    public void deadlineReleasesOwnership() throws Exception {
        try (Tracker tracker = new Tracker(temp.getRoot());
             SyncRunner run = SyncRunner.acquire(tracker, tracker.s.activation())) {
            CountDownLatch disconnected = new CountDownLatch(1);
            assertThrows(IOException.class, () -> run.request(() -> {
                Thread.sleep(30_000);
                return null;
            }, disconnected::countDown, 50));
            assertTrue(disconnected.await(2, TimeUnit.SECONDS));
            try (SyncRunner next = SyncRunner.acquire(tracker, tracker.s.activation())) {
                next.requireOwner();
            }
        }
    }

    private static JsonObject request(String action, String activation) {
        JsonObject request = new JsonObject();
        request.addProperty("action", action);
        request.addProperty("activation", activation);
        return request;
    }
}
