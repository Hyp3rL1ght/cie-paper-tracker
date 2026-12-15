package org.ciepapertracker.dev;

import static org.junit.Assert.*;
import java.io.File;
import java.util.Set;
import java.util.concurrent.Executors;
import org.junit.Rule;
import org.junit.Test;
import org.junit.rules.TemporaryFolder;

public class StorageProbeTest {
    @Rule public TemporaryFolder folder = new TemporaryFolder();

    @Test public void survivesProcessRestart() throws Exception {
        String path = folder.newFile().getPath();
        String first = runInNewProcess(path);
        assertTrue(first.endsWith(":1"));
        assertEquals(first.substring(0, first.length() - 1) + "2", runInNewProcess(path));
    }

    private String runInNewProcess(String path) throws Exception {
        Process child = new ProcessBuilder(new File(System.getProperty("java.home"), "bin/java").getPath(),
            "-cp", System.getProperty("probe.classpath"), StorageProbeTest.class.getName(), path)
            .redirectErrorStream(true).start();
        String output = new String(child.getInputStream().readAllBytes()).trim();
        assertEquals(output, 0, child.waitFor());
        return output;
    }

    public static void main(String[] args) {
        var result = StorageProbe.check(args[0]);
        System.out.println(result.marker() + ":" + result.count());
    }

    @Test public void serializesConcurrentAccess() throws Exception {
        String path = folder.newFile().getPath();
        try (var pool = Executors.newFixedThreadPool(2)) {
            var a = pool.submit(() -> StorageProbe.check(path));
            var b = pool.submit(() -> StorageProbe.check(path));
            assertEquals(a.get().marker(), b.get().marker());
            assertEquals(Set.of(1L, 2L), Set.of(a.get().count(), b.get().count()));
            assertEquals(3, StorageProbe.check(path).count());
        }
    }
}
