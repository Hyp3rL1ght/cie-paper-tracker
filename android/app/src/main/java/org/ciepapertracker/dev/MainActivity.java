package org.ciepapertracker.dev;

import android.os.Bundle;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(TrackerPlugin.class);
        registerPlugin(NavigationDrawerPlugin.class);
        if (getPackageName().equals("org.ciepapertracker.pairingtest.dev")) {
            try {
                registerPlugin(Class.forName("org.ciepapertracker.dev.PairingPlugin").asSubclass(com.getcapacitor.Plugin.class));
            } catch (ClassNotFoundException e) { throw new IllegalStateException(e); }
        }
        super.onCreate(savedInstanceState);
    }
}
