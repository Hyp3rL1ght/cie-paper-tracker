# Source from the repository root in Bash. Nothing is installed system-wide.
export JAVA_HOME="$PWD/.android-tools/jdk"
export ANDROID_HOME="$PWD/.android-tools/sdk"
export ANDROID_USER_HOME="$PWD/.android-tools/user"
export GRADLE_USER_HOME="$PWD/.android-tools/gradle"
export PATH="$JAVA_HOME/bin:$ANDROID_HOME/cmdline-tools/19.0/bin:$ANDROID_HOME/platform-tools:$PATH"
