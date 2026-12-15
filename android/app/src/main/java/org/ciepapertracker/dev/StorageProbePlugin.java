package org.ciepapertracker.dev;

import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.io.File;

/** One diagnostic only. No SQL, paths or study data cross the bridge. */
@CapacitorPlugin(name = "StorageProbe")
public class StorageProbePlugin extends Plugin {
    @PluginMethod
    public void check(PluginCall call) {
        File file = new File(getContext().getNoBackupFilesDir(), "phase3-probe.sqlite3");
        try {
            StorageProbe.Result result = StorageProbe.check(file.getAbsolutePath());
            JSObject report = new JSObject();
            report.put("version", result.version());
            report.put("marker", result.marker());
            report.put("count", result.count());
            call.resolve(report);
        } catch (RuntimeException | LinkageError failure) {
            call.reject("SQLite probe failed: " + failure.getMessage());
        }
    }
}
