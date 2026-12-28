package org.ciepapertracker.store;

import com.google.gson.JsonObject;
import java.io.IOException;
import java.util.concurrent.*;
import java.util.concurrent.locks.ReentrantLock;

import static org.ciepapertracker.store.Domain.check;

/** Serializes admission and fences late responses across all native connections. */
public final class SyncRunner implements AutoCloseable {
    static final ReentrantLock GATE = new ReentrantLock(true);
    private static final long DEADLINE_MS = 60_000;
    private static volatile SyncRunner owner;
    private static long fence;
    private final String activation;
    private FutureTask<?> request;

    private SyncRunner(String activation) {
        this.activation = activation;
    }

    public static SyncRunner acquire(Tracker tracker, String activation) {
        synchronized (tracker) {
            GATE.lock();
            try {
                idle();
                check(activation.equals(tracker.s.activation()), "Workspace replaced. Reload before syncing.");
                fence++;
                SyncRunner runner = new SyncRunner(activation);
                owner = runner;
                return runner;
            } finally {
                GATE.unlock();
            }
        }
    }

    @FunctionalInterface
    public interface Channel {
        JsonObject send(String path, JsonObject body) throws Exception;
    }

    @FunctionalInterface
    public interface CredentialWrite {
        void execute() throws Exception;
    }

    public static void credentialWrite(long ticket, CredentialWrite write) throws Exception {
        GATE.lock();
        try {
            checkPicker(ticket);
            write.execute();
        } finally {
            GATE.unlock();
        }
    }

    public JsonObject exchange(Tracker tracker, JsonObject scope, String device, String registration,
            Channel channel) throws Exception {
        SyncExchange.Result result = new SyncExchange(tracker, this, scope, device, registration, channel::send).exchange();
        JsonObject summary = new JsonObject();
        summary.addProperty("pending", result.remaining());
        summary.addProperty("conflicts", result.unresolved());
        summary.addProperty("cursor", result.cursor());
        summary.addProperty("complete", result.remaining() == 0 && result.unresolved() == 0
            && result.deferred() == 0 && !result.decisionNeedsReconciliation());
        return summary;
    }

    static void idle() {
        check(owner == null, "Sync owns the workspace. Cancel or wait before editing.");
    }

    public static long pickerTicket() {
        GATE.lock();
        try {
            idle();
            return fence;
        } finally {
            GATE.unlock();
        }
    }

    static void checkPicker(long ticket) {
        idle();
        check(ticket == fence, "Selection expired during sync. Select the file again.");
    }

    void requireOwner(Store store) {
        check(owner == this && activation.equals(store.activation()), "Sync session ended.");
    }

    public void requireOwner() {
        check(owner == this, "Sync session ended.");
    }

    /** All DNS, handshake, upload and response work happens in this bounded worker. */
    public <T> T request(Callable<T> action, Runnable disconnect) throws Exception {
        return request(action, disconnect, DEADLINE_MS);
    }

    <T> T request(Callable<T> action, Runnable disconnect, long deadlineMs) throws Exception {
        FutureTask<T> task = new FutureTask<>(action) {
            @Override
            protected void done() {
                if (isCancelled())
                    daemon(disconnect, "tracker-sync-disconnect").start();
            }
        };
        GATE.lock();
        try {
            requireOwner();
            check(request == null, "A sync request is already running.");
            request = task;
        } finally {
            GATE.unlock();
        }
        boolean responded = false;
        try {
            daemon(task, "tracker-sync-request").start();
            T result = task.get(deadlineMs, TimeUnit.MILLISECONDS);
            requireOwner();
            responded = true;
            return result;
        } catch (TimeoutException expired) {
            throw new IOException("Sync request deadline exceeded. Retry when connected.");
        } catch (CancellationException cancelled) {
            throw new IOException("Sync cancelled.");
        } catch (ExecutionException failure) {
            if (failure.getCause() instanceof Exception reason)
                throw reason;
            throw new IOException("Sync request failed.");
        } finally {
            if (!responded)
                close();
            GATE.lock();
            try {
                if (request == task)
                    request = null;
            } finally {
                GATE.unlock();
            }
        }
    }

    private static Thread daemon(Runnable job, String name) {
        Thread thread = new Thread(job, name);
        thread.setDaemon(true);
        return thread;
    }

    @Override
    public void close() {
        FutureTask<?> active;
        GATE.lock();
        try {
            if (owner != this)
                return;
            owner = null;
            active = request;
            request = null;
        } finally {
            GATE.unlock();
        }
        if (active != null)
            active.cancel(true);
    }
}
