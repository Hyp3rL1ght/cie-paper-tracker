package org.ciepapertracker.dev;

import androidx.activity.OnBackPressedCallback;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

/** Keep Back inside an open drawer or the guarded marking session. */
@CapacitorPlugin(name = "NavigationDrawer")
public class NavigationDrawerPlugin extends Plugin {
    private boolean drawer;
    private final OnBackPressedCallback back = new OnBackPressedCallback(false) {
        @Override
        public void handleOnBackPressed() {
            getBridge().triggerWindowJSEvent(drawer ? "drawerBack" : "markBack");
        }
    };

    @Override
    public void load() {
        getActivity().getOnBackPressedDispatcher().addCallback(getActivity(), back);
    }

    @PluginMethod
    public void setOpen(PluginCall call) {
        boolean open = call.getBoolean("open", false);
        getActivity().runOnUiThread(() -> {
            drawer = open;
            back.setEnabled(open || call.getBoolean("editing", false));
            call.resolve();
        });
    }
}
