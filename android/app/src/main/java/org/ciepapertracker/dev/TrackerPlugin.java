package org.ciepapertracker.dev;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.net.Uri;
import androidx.activity.result.ActivityResult;
import com.getcapacitor.*;
import com.getcapacitor.annotation.ActivityCallback;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.google.gson.*;
import java.io.*;
import java.util.Set;
import java.util.concurrent.*;
import org.ciepapertracker.store.Tracker;
import org.ciepapertracker.store.SyncRunner;

@CapacitorPlugin(name = "Tracker")
public class TrackerPlugin extends Plugin {
    private static final ExecutorService WORKER = Executors.newSingleThreadExecutor();
    private Tracker tracker;

    public static void afterSaves(Runnable task) {
        WORKER.execute(task);
    }

    @PluginMethod
    public void run(PluginCall call) {
        String action = call.getString("action", "");
        if (!Set.of("load", "points", "cancel", "impact", "export").contains(action)) {
            try {
                call.getData().put("pickerTicket", SyncRunner.pickerTicket());
            } catch (IllegalArgumentException busy) {
                call.reject(busy.getMessage());
                return;
            }
        }
        if (action.equals("preview") || action.equals("export")) {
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
        execute(call, uri, false);
    }

    private void execute(PluginCall call, Uri uri, boolean reviewed) {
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
                Long ticket = request.has("pickerTicket") && !Set.of("load", "points", "cancel", "impact")
                    .contains(action) ? request.get("pickerTicket").getAsLong() : null;
                if (action.equals("cascade") && !reviewed) {
                    JsonObject check = request.deepCopy();
                    check.addProperty("action", "impact");
                    JsonObject impact = tracker.execute(check, null, ticket).getAsJsonObject("impact");
                    if (impact.get("attachments").getAsInt() > 0) {
                        getActivity().runOnUiThread(() -> new AlertDialog.Builder(getActivity())
                            .setTitle("Confirm PDF removal")
                            .setMessage("Sync removes these PDFs from the tracker and retains recoverable copies on the laptop.")
                            .setPositiveButton("Remove PDFs", (dialog, item) -> execute(call, null, true))
                            .setNegativeButton("Cancel", (dialog, item) -> call.reject("Deletion cancelled"))
                            .setOnCancelListener(dialog -> call.reject("Deletion cancelled"))
                            .show());
                        return;
                    }
                }
                JsonObject result;
                if (uri != null)
                    try (InputStream stream = getContext().getContentResolver().openInputStream(uri)) {
                        result = tracker.select(request, stream, request.get("pickerTicket").getAsLong());
                    }
                else if (reviewed)
                    result = tracker.reviewedCascade(request, ticket);
                else
                    result = tracker.execute(request, null, ticket);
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
