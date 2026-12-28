#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/android-env.sh
mkdir -p tmp/phase8
fixture=$(mktemp -d "$PWD/tmp/phase8/tls.XXXXXXXX")
keytool -genkeypair -alias loopback -storetype PKCS12 -keystore "$fixture/loopback.p12" \
  -storepass phase8fixture -keyalg RSA -keysize 2048 -dname CN=localhost \
  -ext SAN=dns:localhost,dns:phone.synthetic.ts.net -validity 1 >/dev/null 2>&1
cat > "$fixture/BuildConfig.java" <<'JAVA'
package org.ciepapertracker.dev;
final class BuildConfig {
    static final String DEPLOYMENT = "fixture";
    static final String ENDPOINT = System.getProperty("phase8.fixture.endpoint");
}
JAVA
cache="$GRADLE_USER_HOME/caches/modules-2/files-2.1"
jars=$(find "$cache" -name '*.jar' | rg '/(gson-2.11.0|sqlite-bundled-jvm-2.6.2|sqlite-jvm-2.6.2|kotlin-stdlib-2.2.0)\.jar$' | paste -sd:)
mapfile -t sources < <(rg --files android/tracker/src/main/java -g '*.java')
javac -cp "$jars" -d "$fixture" "${sources[@]}" "$fixture/BuildConfig.java" \
  android/app/src/pairing/java/org/ciepapertracker/dev/Transport.java tests/fixtures/Phase8TlsHarness.java
if [[ ${1:-} != replica-only ]]; then
  java -cp "$fixture:$jars" org.ciepapertracker.dev.Phase8TlsHarness "$fixture"
fi

printf '127.0.0.1 phone.synthetic.ts.net\n' > "$fixture/hosts"
PYTHONPATH=. .venv/bin/python tests/fixtures/stage8_replica.py "$fixture" "$fixture:$jars"
