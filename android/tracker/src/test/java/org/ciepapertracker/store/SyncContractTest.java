package org.ciepapertracker.store;

import com.google.gson.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import org.junit.Test;
import static org.junit.Assert.*;
import static org.ciepapertracker.store.Domain.*;

public class SyncContractTest {
    @Test
    public void sharedVectors() throws Exception {
        JsonArray fixtures = fixture("phase8-contract.json").getAsJsonArray();
        for (JsonElement item : fixtures) {
            JsonObject vector = item.getAsJsonObject(), e = vector.getAsJsonObject("input");
            byte[] bytes = SyncContract.logical(string(e, "type"), e.getAsJsonObject("scope"),
                string(e, "source"), e.getAsJsonObject("payload"));
            assertArrayEquals(string(vector, "bytes").getBytes(StandardCharsets.UTF_8), bytes);
            assertEquals(string(vector, "digest"), SyncContract.fingerprint(bytes));
            assertArrayEquals(bytes, SyncContract.canonical(SyncContract.parse(bytes)));
        }
    }

    private JsonElement fixture(String name) throws Exception {
        Path path = Path.of("tests/fixtures", name);
        if (!Files.exists(path)) path = Path.of("../../tests/fixtures", name);
        return JsonParser.parseString(Files.readString(path));
    }

    @Test
    public void sharedReplayReceipt() throws Exception {
        JsonObject vector = fixture("phase8-replay.json").getAsJsonObject();
        JsonObject e = vector.getAsJsonObject("request"), group = e.getAsJsonObject("payload");
        JsonObject receipt = vector.getAsJsonObject("receipt");
        String source = string(e, "source");
        byte[] raw = SyncContract.logical("push", e.getAsJsonObject("scope"), source, group);
        assertEquals(string(receipt, "fingerprint"), SyncContract.fingerprint(raw));
        JsonObject op = group.getAsJsonArray("operations").get(0).getAsJsonObject().deepCopy();
        op.add("transaction", group.get("transaction"));
        Delivery.verifyReceipt(source, op, receipt);
        assertEquals(1, SyncContract.counter(receipt.get("revision")));
        assertEquals(1, SyncContract.counter(receipt.get("seq")));
        assertEquals(op.get("document"), receipt.get("document"));
        assertThrows(IllegalArgumentException.class, () -> Delivery.verifyReceipt(uid(), op, receipt));
    }

    @Test
    public void strictInput() {
        for (String raw : new String[] {"{\"a\":1,\"a\":2}", "{}\n", "{\"n\":1e999}", "{\"x\":\"\\ud800\"}", "\ufeff{}"})
            assertThrows(Exception.class, () -> SyncContract.parse(raw.getBytes(StandardCharsets.UTF_8)));
        assertThrows(Exception.class, () -> SyncContract.parse(new byte[] {(byte)0xff}));
        assertThrows(Exception.class, () -> SyncContract.counter(new JsonPrimitive(9007199254740992L)));
    }
}
