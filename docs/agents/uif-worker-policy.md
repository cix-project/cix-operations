# CIX Operations execution environment policy

UIF operating policy **2.1.0** is owned and installed by the selected execution
environment. Use the [reviewed policy source](https://github.com/maldous/uif/blob/bb972a9d8301e9b714a706dd8e7094e6641d715b/docs/agents/uif-worker-policy.md)
and its [version manifest](https://github.com/maldous/uif/blob/bb972a9d8301e9b714a706dd8e7094e6641d715b/docs/agents/uif-worker-policy.json)
to verify the loaded bundle.

The pinned profile describes private operations custody. Apply that
restriction to credentials, operational inputs and restricted evidence.
Both source repositories are public and keep separate approval paths.

When the UIF maintenance lane is selected, use the `cix` profile for the public
`cix-project/cix-operations` repository. Apply [repository instructions](../../AGENTS.md)
and applicable nested instructions. Record the loaded version, manifest digest,
source revision, executor and task ownership in the existing handoff. Verify
actual Git, Foo Codex and Foo MCP capabilities separately for the selected action.

Use the environment's startup and recovery checks for the tasks they govern.
Preserve the observed CIX control state, original operations, unresolved effects,
current owners and project holds. This source reference adds no CIX build or
runtime dependency and conveys no activation or publication authority.

The [archive guide](../archive/README.md) locates earlier policy references.
