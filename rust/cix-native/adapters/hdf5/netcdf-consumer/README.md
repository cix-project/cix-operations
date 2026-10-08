# CIX-252 historical-provider netCDF consumer

This dedicated C consumer qualifies only the accepted historical d435 HDF5
plugin with its 8cf native library on the pinned Ubuntu netCDF 4.9.2/HDF5
1.10.10 runtime. It does not certify current-main/provider integration,
h5py, incompressible or corruption behavior, full-engine use, or all RC30.
No existing adapter, SDK, plugin or library is changed or rebuilt.

From the issue repo, run:

    python3 rust/cix-native/adapters/hdf5/netcdf-consumer/run.py

The runner checks the Sage receipt and declared file sizes/SHA256, retained
matched development package and compiler. Headers remain in their isolated
input directory. It builds only consumer.c, checks and hashes the whole ELF
loader closure, then invokes three separate processes. Private discovery uses
the accepted plugin directory and native-only LD_LIBRARY_PATH. Runtime maps
must agree with the closure and show the exact accepted pair in positive runs.

The writer creates a 4096-element NC_UINT variable in NC_NETCDF4, with four
1024-element chunks and filter 65001 parameters {1,2,1,8,64}. Values are 3,
20,37,54 in successive chunks to exercise distinct controlled compressible
payloads. It closes before the reader starts. The reader verifies persisted
filter count/ID/parameters, type, extent and chunking; compares every value;
and independently reopens for each complete chunk and a boundary-crossing
32-element slice. Negative execution sets HDF5_PLUGIN_PRELOAD=:: and calls
H5PLset_loading_state(0), reads back mask zero, and requires filtered read
failure. It outputs no restored values and must not map either provider object.
This actually exercises unavailable-filter data, rather than trusting an
unset HDF5_PLUGIN_PATH or a metadata-only result.

The producer and all descendants inherit a single CPU affinity. The runner
samples summed resident memory every 10ms, includes compiler descendants,
and stops at the 2GB summed memory / 512MiB gross storage / 600s boundaries.
Each child also has a 1.5GB address-space limit and 590s CPU limit. The inherited
worker cgroup must have memory.swap.max=0. RSS sampling is an observed peak,
not a kernel-enforced per-ticket 2GB cgroup; very short peaks may escape samples.
Gross owned bytes include build, fixtures, evidence, harness and the retained
header package counted once. Baseline checkout and externally retained provider
objects are shared inputs, not new owned copies. Exact commands, stdout/stderr,
loaded mappings, closure hashes and resource readings live in issue evidence/.

Own checks are not independent acceptance. Freeze source/patch and evidence
manifest for ONE distinct Quinn review; Morgan alone owns durable custody,
ordinary private PR integration and merged-tree acceptance. Preserve workspace
until Morgan verifies retention. GitHub Actions remain disabled.
