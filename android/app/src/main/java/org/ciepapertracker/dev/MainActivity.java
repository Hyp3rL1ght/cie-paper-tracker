package org.ciepapertracker.dev;

import android.os.Bundle;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(StorageProbePlugin.class);
        registerPlugin(NavigationDrawerPlugin.class);
        super.onCreate(savedInstanceState);
    }
}
