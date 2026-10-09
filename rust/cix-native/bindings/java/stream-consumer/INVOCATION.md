# Exact v2 joint invocation contract

Stage run.sh beside the unchanged, separately hash-pinned Main.java. Owner monitor
also pins both staged files and supplies the exact seven absolute arguments:

/bin/bash -x <staged-run.sh> <javac> <java> <NativeCix.java> <native-library>
<JNI-library> <accepted-public-C-decoder> <fresh-work>

Marker: CIX_JAVA_STREAM_RUNTIME_ADMITTED=CIX-261-owner-reviewed.
This marker is set only after real owner resource/runtime admission.
Fresh-work is an ABSENT child under the monitor's existing owned runtime/work;
use runtime/work/harness, not the already created runtime/work directory itself.
The script exclusively creates fresh-work and classes; Main exclusively creates
fresh-work/output. Existing work fails before either tool invocation.

Both supplied JDK tools use the identical finite JVM profile:
Xms16m, Xmx64m, MaxMetaspaceSize96m, ReservedCodeCacheSize32m, Xss512k,
ActiveProcessorCount1, UseSerialGC. javac gets each via -J; java gets each directly.
JAVA_TOOL_OPTIONS, JDK_JAVA_OPTIONS and _JAVA_OPTIONS are unset before both calls,
so inherited monitor/default/environment strings cannot conflict with the profile.
No source or setting change to NativeCix, JNI, SDK or other consumers.

Main.java is unchanged from the accepted original packet. README.md was owner-updated
after the focused runtime; its original source-only version is retained with the
stopped evidence.
This invocation supplement specifies the corrected precise command/profile.
Owner still verifies all real source/input pins and actual loader/resource closure.
CPU singleton and total memory/time/gross storage enforcement remain monitor duties.

checks.py uses executable Python stubs named javac/java only inside a temporary
fixture. They record argv/env and perform no compilation, JVM startup, class/native
load, decoder execution or resource probe. A fake staged Main is not executed;
actual staged Main and script hashes are compared. The test checks profile equality,
environment removal, exact args, marker, fresh work, and refusal to reuse it.
