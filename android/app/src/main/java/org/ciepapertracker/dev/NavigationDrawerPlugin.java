package org.ciepapertracker.dev;

import androidx.activity.OnBackPressedCallback;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

/** Leave normal Android Back behavior untouched while the drawer is closed. */
@CapacitorPlugin(name = "NavigationDrawer")
public class NavigationDrawerPlugin extends Plugin {
    private final OnBackPressedCallback back = new OnBackPressedCallback(false) {
        @Override
        public void handleOnBackPressed() {
            setEnabled(false);
            getBridge().triggerWindowJSEvent("drawerBack");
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
            back.setEnabled(open);
            call.resolve();
        });
    }
}
