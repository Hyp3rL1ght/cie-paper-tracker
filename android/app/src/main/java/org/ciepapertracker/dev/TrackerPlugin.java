package org.ciepapertracker.dev;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import androidx.activity.result.ActivityResult;
import com.getcapacitor.*;
import com.getcapacitor.annotation.ActivityCallback;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.google.gson.*;
import java.io.*;
import java.util.concurrent.*;
import org.ciepapertracker.store.Tracker;
import org.ciepapertracker.store.SyncRunner;

@CapacitorPlugin(name = "Tracker")
public class TrackerPlugin extends Plugin {
    private static final ExecutorService WORKER = Executors.newSingleThreadExecutor();
    private Tracker tracker;

    @PluginMethod
    public void run(PluginCall call) {
        String action = call.getString("action", "");
        if (action.equals("preview") || action.equals("export")) {
            if (action.equals("preview")) {
                try {
                    call.getData().put("pickerTicket", SyncRunner.pickerTicket());
                } catch (IllegalArgumentException busy) {
                    call.reject(busy.getMessage());
                    return;
                }
            }
            boolean save = action.equals("export");
            Intent intent = new Intent(save ? Intent.ACTION_CREATE_DOCUMENT : Intent.ACTION_OPEN_DOCUMENT);
            intent.addCategory(Intent.CATEGORY_OPENABLE);
            intent.putExtra(Intent.EXTRA_LOCAL_ONLY, true);
            String format = call.getString("format", "");
            if (save) {
                boolean csv = format.equals("csv");
                intent.setType(csv ? "text/csv" : "application/json");
                intent.putExtra(Intent.EXTRA_TITLE,
                    "cie-tracker-" + format + "-" + System.currentTimeMillis() + (csv ? ".csv" : ".json"));
            } else
                intent.setType("*/*");
            startActivityForResult(call, intent, "selected");
        } else
            execute(call, null);
    }
    @ActivityCallback
    private void selected(PluginCall call, ActivityResult result) {
        if (call == null)
            return;
        Uri uri = result.getData() == null ? null : result.getData().getData();
        if (result.getResultCode() != Activity.RESULT_OK || uri == null
            || !"content".equals(uri.getScheme())) {
            call.reject("Document selection cancelled");
            return;
        }
        execute(call, uri);
    }
    private void execute(PluginCall call, Uri uri) {
        WORKER.execute(() -> {
            try {
                if (tracker == null)
                    tracker = new Tracker(getContext().getNoBackupFilesDir());
                String action = call.getString("action", "");
                if (action.equals("export")) {
                    try (OutputStream out = getContext().getContentResolver().openOutputStream(uri, "wt")) {
                        tracker.export(call.getString("activation"), call.getString("format"), out);
                        out.flush();
                    }
                    call.resolve(new JSObject());
                    return;
                }
                JsonObject request = JsonParser.parseString(call.getData().toString()).getAsJsonObject();
                JsonObject result;
                if (uri != null)
                    try (InputStream stream = getContext().getContentResolver().openInputStream(uri)) {
                        result = tracker.select(request, stream, request.get("pickerTicket").getAsLong());
                    }
                else
                    result = tracker.execute(request, null);
                call.resolve(new JSObject(result.toString()));
                if (result.get("changed").getAsBoolean()) {
                    result.remove("item");
                    notifyListeners("committed", new JSObject(result.toString()));
                }
            } catch (IllegalArgumentException error) {
                call.reject(error.getMessage() == null ? "Invalid document" : error.getMessage());
            } catch (Exception | LinkageError error) {
                call.reject("Local operation failed. Check the file format, duplicate records and available "
                            + "storage, then retry.");
            }
        });
    }
    @Override
    protected void handleOnPause() {
        getBridge().triggerWindowJSEvent("trackerPause");
    }
    @Override
    protected void handleOnResume() {
        getBridge().triggerWindowJSEvent("trackerResume");
    }
    @Override
    protected void handleOnDestroy() {
        WORKER.execute(() -> {
            if (tracker != null)
                tracker.close();
        });
    }
}
