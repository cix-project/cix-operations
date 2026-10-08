#!/bin/bash
set -euo pipefail
export PATH="/usr/local/bin:$PATH"
export RUSTC=/opt/cix-toolchains/rust-1.98.1/bin/rustc
export RUSTDOC=/opt/cix-toolchains/rust-1.98.1/bin/rustdoc
runner_dir="$(cd "$(dirname "$0")" && pwd)"
export CIX_NATIVE_LIBRARY_DIR="$(python3 -B "$runner_dir/verify-native-libraries.py")"
exec "$@"
