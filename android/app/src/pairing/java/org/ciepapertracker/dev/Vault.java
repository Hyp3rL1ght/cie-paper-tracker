package org.ciepapertracker.dev;
import android.security.keystore.*;
import android.util.AtomicFile;
import com.google.gson.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import javax.crypto.*;
import javax.crypto.spec.GCMParameterSpec;

final class Vault {
    static final String ALIAS = "org.ciepapertracker.pairingtest.dev.token";
    final AtomicFile file;
    Vault(File root) {
        file = new AtomicFile(new File(root, "registration.bin"));
    }
    private KeyStore store() throws Exception {
        KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);
        return ks;
    }
    void erase() throws Exception {
        file.delete();
        store().deleteEntry(ALIAS);
    }
    private Cipher cipher(String activation, byte[] iv) throws Exception {
        Key key = store().getKey(ALIAS, null);
        if (key == null && iv == null) {
            KeyGenerator gen = KeyGenerator.getInstance("AES", "AndroidKeyStore");
            gen.init(new KeyGenParameterSpec
                    .Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                    .setKeySize(256)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .build());
            key = gen.generateKey();
        }
        Cipher c = Cipher.getInstance("AES/GCM/NoPadding");
        if (iv == null)
            c.init(Cipher.ENCRYPT_MODE, key);
        else
            c.init(Cipher.DECRYPT_MODE, key, new GCMParameterSpec(128, iv));
        c.updateAAD(
            (BuildConfig.ENDPOINT + BuildConfig.DEPLOYMENT + activation).getBytes(StandardCharsets.UTF_8));
        return c;
    }
    void save(String activation, JsonObject data) throws Exception {
        Cipher c = cipher(activation, null);
        byte[] bytes = c.doFinal(data.toString().getBytes(StandardCharsets.UTF_8));
        FileOutputStream out = file.startWrite();
        try {
            out.write(c.getIV());
            out.write(bytes);
            file.finishWrite(out);
        } catch (Exception e) {
            file.failWrite(out);
            throw e;
        }
        if (!data.equals(read(activation)))
            throw new IOException();
    }
    JsonObject read(String activation) throws Exception {
        byte[] bytes = file.readFully();
        Cipher c = cipher(activation, java.util.Arrays.copyOf(bytes, 12));
        return JsonParser
            .parseString(new String(c.doFinal(bytes, 12, bytes.length - 12), StandardCharsets.UTF_8))
            .getAsJsonObject();
    }
}
