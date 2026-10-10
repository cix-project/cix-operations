# Independent installed-JAR application

Compile Main.java in a fresh application directory with `javac -cp
/absolute/installed/lib/java/cix-native.jar -d /absolute/app/classes Main.java`.
Do not compile the binding sources or add their class directories to the
classpath. Use the same explicitly selected JDK as the package build.

Run `java -cp /absolute/app/classes:/absolute/installed/lib/java/cix-native.jar
Main /absolute/installed/lib/java/cix-native.jar
/absolute/installed/lib/libcix_native.so /absolute/installed/lib/libcix_jni.so
/absolute/qualified/cdecode /absolute/new/output` under the bounded owner
qualification scope. The output directory must not already exist.

The consumer verifies its wrapper JAR code source and installed library mappings,
complete-buffer roundtrip, fragmented binary and empty streams, local
cancel-next-call, reset, unrelated handles and idempotent close. Four fresh
archives are each independently restored by the selected public C decoder.
It writes progress, native mapping and exact restoration evidence. Cancellation
is cooperative between calls; it does not interrupt an executing native call.
This is Linux default-mode qualification, not full-engine stream or platform
coverage. The supplied decoder must already be qualified; this app fetches
nothing and installs nothing globally.
