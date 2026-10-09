#!/bin/bash
set -euo pipefail
: "${CIX_JAVA_STREAM_RUNTIME_ADMITTED:?owner must admit exact reviewed monitor and inputs}"
[[ "$CIX_JAVA_STREAM_RUNTIME_ADMITTED" == CIX-261-owner-reviewed ]]
[[ $# == 7 ]] || { echo 'usage: run.sh absolute-javac absolute-java absolute-wrapper absolute-native absolute-jni absolute-C-decoder absolute-fresh-work'; exit 2; }
for path in "$@"; do [[ "$path" == /* ]] || exit 2; done
# One explicit, identical finite profile for compiler JVM and application JVM.
# Remove inherited injection before either supplied tool starts.
unset JAVA_TOOL_OPTIONS JDK_JAVA_OPTIONS _JAVA_OPTIONS
jvm=(-Xms16m -Xmx64m -XX:MaxMetaspaceSize=96m -XX:ReservedCodeCacheSize=32m -Xss512k -XX:ActiveProcessorCount=1 -XX:+UseSerialGC)
compiler_jvm=()
for option in "${jvm[@]}"; do compiler_jvm+=("-J${option}"); done
work=$7
mkdir "$work"
mkdir "$work/classes"
"$1" "${compiler_jvm[@]}" -d "$work/classes" "$3" "$(dirname "$0")/Main.java"
"$2" "${jvm[@]}" -cp "$work/classes" Main "$4" "$5" "$6" "$work/output"
