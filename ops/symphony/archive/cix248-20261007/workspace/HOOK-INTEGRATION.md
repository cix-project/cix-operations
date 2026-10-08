# Inactive workspace successor preparation

This is preparation only. No clone, hook, build, worker, service, network fetch,
acceptance test or active configuration change has been performed.

Use the existing native `after_create`/`before_run` hooks and existing 60-second
timeout. The serialized integration owner must select an existing local clone
whose ordinary `origin/main` has been refreshed from actual accepted private main.
No worker fetches a shared mirror or writes its references. At this read-only
preparation checkpoint, delivery244 origin/main is b3befbebff1db7845c10b981f846c25fcf5c959b,
tree 34f6b1ba7afd9cc9743499dec997b2593cd76f54; integration origin/main remains
ba72e190abc17c8f7edfcf4aa7175ff63d7085df. These are local observations, not a
fresh GitHub network read or a permanent accepted-main pin.

Proposed literal hooks (owner chooses the maintained mirror before activation):

```yaml
hooks:
  timeout_ms: 60000
  after_create: >-
    python3 /home/user/src/cix-approved-migration/workspace-successor-preparation/prepare_workspace.py
    init /home/user/src/cix-approved-migration/delivery244
  before_run: >-
    python3 /home/user/src/cix-approved-migration/workspace-successor-preparation/prepare_workspace.py
    verify /home/user/src/cix-approved-migration/delivery244
```

Initialization reads accepted-main SHA once from the owner's local origin/main,
records SHA/tree in ordinary local Git config, clones independently with no
hardlinks, keeps the accepted sparse rule excluding docs, creates a named issue
branch and sets origin to the private publication URL. It performs no fetch,
push, shared Git mutation, custom registry, dispatcher or admission gate. Actual
START records the base, tree and chosen branch using existing Linear evidence.
Docs-scoped work may restore its needed paths through ordinary Git.

The pinned native Workspace source passes only cwd to literal shell hooks;
it does not interpolate issue.branch_name or export issue fields. Thus the
generic hook initializes cix/cix-N as a valid issue branch. If the exact Linear
branch differs, the ordinary worker may rename its fresh branch using `git
branch -m` and record it at START, preserving all source state. An owner who
already has the exact branch may supply --branch. Do not invent an unsupported
Liquid hook argument or add per-issue bindings. Exact native branch selection
is an integration decision for the technical owner, not claimed exercised here.

Resume performs no reset, checkout, sparse change, fetch, remote repair or
config write. It checks existing repository and exact private origin only; an
old retained workspace using a local mirror origin needs explicit owner
reconciliation before this successor verify hook is enabled for that root.
CIX-245 is retained untouched. A partial failed creation must be preserved and
read back before repeating; native after_create failure cleanup is not a
retention barrier. Required evidence remains outside disposable roots before
terminal state, following the existing approved custody process.

Remaining acceptance: owner integration, focused authorized init/resume fixture,
effective hook binding, actual fresh worker branch/base receipt and private PR
publication. None is established by this preparation. This script does not
implement independent review or merge serialization; those remain native
workflow/Linear/GitHub integration work owned by the technical executor.

Affected Quinn review correction: resume verifies non-bare status and exact
resolved repo top level, rejecting ancestor checkout discovery without mutation.
The runtime retains runtime-cix243-v2/libexec/ld-musl.so as its actual ELF
interpreter; retain v2 and verify the external loader pin before application key
consumption. SYSTEM LoadCredential itself precedes ExecStartPre.
