package org.ciepapertracker.dev;

import static org.junit.Assert.*;
import android.content.Context;
import android.content.pm.PackageManager;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import java.io.File;
import org.junit.Test;
import org.junit.runner.RunWith;

@RunWith(AndroidJUnit4.class)
public class NativeStorageTest {
    @Test public void worksWithoutActivityOrWebView() throws Exception {
        Context context = InstrumentationRegistry.getInstrumentation().getTargetContext();
        assertEquals("org.ciepapertracker.dev", context.getPackageName());
        assertEquals(PackageManager.PERMISSION_DENIED, context.checkSelfPermission("android.permission.INTERNET"));
        File db = File.createTempFile("native-test-", ".sqlite3", context.getCacheDir());
        try {
            var first = StorageProbe.check(db.getAbsolutePath());
            var second = StorageProbe.check(db.getAbsolutePath());
            assertEquals(first.marker(), second.marker());
            assertEquals(1, first.count());
            assertEquals(2, second.count());
        } finally {
            assertTrue(db.delete());
        }
    }
}
