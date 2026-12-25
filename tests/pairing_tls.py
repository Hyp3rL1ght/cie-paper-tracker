"""Run manually with the project JDK and cached Gson after Gradle assembly."""

import ssl
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.server.requests.append(self.path)
        if self.path.endswith("/snapshot"):
            self.send_response(302)
            self.send_header("Location", "/redirected")
        else:
            self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"ok":true}')


def exercise(folder):
    jar = next(
        Path(
            ".android-tools/gradle/caches/modules-2/files-2.1/com.google.code.gson/gson/2.11.0"
        ).glob("*/*.jar")
    )
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=localhost",
            "-addext",
            "subjectAltName=DNS:localhost",
            "-keyout",
            "server.key",
            "-out",
            "server.pem",
        ],
        cwd=folder,
        check=True,
        stderr=subprocess.PIPE,
    )
    subprocess.run(
        [
            "keytool",
            "-importcert",
            "-noprompt",
            "-keystore",
            "test.p12",
            "-storepass",
            "testonly",
            "-file",
            "server.pem",
        ],
        cwd=folder,
        check=True,
    )
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(folder / "server.pem", folder / "server.key")
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        server.requests = []
        server.socket = ctx.wrap_socket(server.socket, server_side=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        harness = folder / "Check.java"
        harness.write_text("""
package org.ciepapertracker.dev;
final class BuildConfig {
    static String ENDPOINT;
    static final String DEPLOYMENT="synthetic";
}
class Check {
    public static void main(String[] args) throws Exception {
        BuildConfig.ENDPOINT=args[0];
        try {
            if(!Transport.send("status",null,"test",null).get("ok").getAsBoolean()) throw new AssertionError();
            if(!args[1].equals("trusted"))throw new AssertionError();
        } catch(javax.net.ssl.SSLException ex){
            if(args[1].equals("trusted"))throw ex;
            return;
        }
        try {
            Transport.send("snapshot",null,"test",null);
            throw new AssertionError();
        } catch(Transport.Failure expected){}
    }
}
""")
        subprocess.run(
            [
                "javac",
                "-cp",
                jar,
                "-d",
                folder,
                harness,
                "android/app/src/pairing/java/org/ciepapertracker/dev/Transport.java",
            ],
            check=True,
        )
        for test in ["untrusted", "hostname", "trusted"]:
            trust = (
                []
                if test == "untrusted"
                else [
                    f"-Djavax.net.ssl.trustStore={folder}/test.p12",
                    "-Djavax.net.ssl.trustStorePassword=testonly",
                ]
            )
            host = "127.0.0.1" if test == "hostname" else "localhost"
            subprocess.run(
                [
                    "java",
                    *trust,
                    "-cp",
                    f"{jar}:{folder}",
                    "org.ciepapertracker.dev.Check",
                    f"https://{host}:{server.server_port}",
                    test,
                ],
                check=True,
                timeout=20,
            )
        server.shutdown()
        assert server.requests == ["/api/sync/v1/status", "/api/sync/v1/snapshot"]
        print("PASS trusted TLS, rejected unknown CA, hostname mismatch and redirect")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        exercise(Path(root))
