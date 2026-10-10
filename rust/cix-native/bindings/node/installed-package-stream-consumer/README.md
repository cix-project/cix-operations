# Independent installed-package application

After private offline installation, copy main.cjs into the fresh application
beside its node_modules, then invoke Node with absolute fixture and new output
directories. The fixture directory contains fragmented-binary.raw, empty.raw,
unrelated.raw and reset.raw. Each produced .cixg archive needs a separate public
C decoder invocation and exact restoration hash before qualification passes.

This is a synchronous CIXG1 incremental API application, not a Node Transform
adapter or in-flight cancellation implementation. Cancel fences subsequent
calls; reset permits reuse. Calls/progress/output are bounded. No addon build,
native library load or package installation occurs during source syntax checks.
