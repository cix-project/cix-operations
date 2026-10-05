Imported 2026-10-05. SHA-256: ae543da7b3ae94bec02069291c5dc029d21751860908216163c69323b3d34607. Requirements RC01–RC55 are individual issues. This companion preserves all remaining source fields, including resource policy, gate prerequisites, additional scope and external obligations. Import changes no acceptance state.

```json
{
  "schema": "cix-cross-session-requirements-v1",
  "date": "2026-10-04",
  "benchmark_gate": "HOLD",
  "status": "requirements_reconciled; implementation_and_new_rc_acceptance_open",
  "scope_rule": "All practical source deliverables in the approved phased integration programme remain required. Phases order work; they do not silently defer it beyond the next RC. External blockers require explicit disposition and are not automatic waivers. No new required-source deferrals introduced.",
  "resource_policy": {
    "physical_cores": 4,
    "aggregate_memory_bytes": 12000000000,
    "aggregate_temporary_bytes": 4000000000,
    "swap": false,
    "parallelism": "maximum useful concurrency within aggregate limits; do not infer a higher cap from past superseded 20-core or four-by-four proposals"
  },
  "stop_evidence": "../2026-10-04-automatic-specialised-models/qualification/silesia-confirmation-v1/stop-20261004-user/stop.json",
  "stop_result": {
    "verified_cells": 5,
    "interrupted_unqualified_cells": 1,
    "unstarted_cells": 30,
    "both_benchmark_automations": "PAUSED"
  },
  "sources": {
    "current": "This coordinator thread 01a103be-69f6-76b1-aa46-b1c65331c533: automatic mixed-content scope, hygiene, CIX-only fixes, single executable/libraries, benchmark stop and all-features-before-RC instructions.",
    "rust-origin": "Port CIX tools to Rust, thread 01a0f409-8b61-7eb3-9be6-0b7bd3817f94: original delivered USER migration prompt and repeated full-parity/automatic-selection/queue-completion instructions, read directly from retained session user messages.",
    "stream-origin": "Same Rust thread: delivered USER bounded-streaming prompt; supported by CIX Compression Diagram chat 6abce623-7428-83ec-89b4-836f0b26a81d.",
    "modes": "Rust thread delivered FAST/DEFAULT/BEST prompt; Clarify CIX Compression Modes chat 6abdee68-a6ec-83ec-9b7e-66d6fd1f0d0b.",
    "sdk": "SDK/integration planning thread 01a10495-8aa1-7893-81eb-3eb28ebe3f51: CIX SDK and compression integration programme plan, four explicit user selections and latest coordination request; ten-group handoff and corrected no-Python authority.",
    "architecture": "CIX Compression Diagram 6abce623-7428-83ec-89b4-836f0b26a81d; Branch · Write R&D Prompt 6abccceb-aaf0-83ec-b71c-5d94e0ed5174; CIX Architecture Summary 6ac09c00-f7b8-83ec-921f-7f8bb0800b25 and Branch · CIX Architecture Summary 6ac0c202-3a28-83ec-ae89-e1a2210feb64.",
    "parallel": "Delivered Rust-thread parallelism/performance directives; Rust Performance Optimisation Guidance chat 6abf3fd8-3c6c-83ec-9cea-2d5abf205456; current user maximum-parallelism instruction.",
    "distribution": "CIX Optimisation thread 01a0f927-3e23-7cb1-bdc3-cb7d08783ade: delivered user version-0.1 source/package/man/platform/SDK/SquashFS/reporting request, subject to later no-publication/Silesia-first holds.",
    "review": "../2026-10-04-automatic-specialised-models/REVIEW-SUPPLEMENT.md, ACCEPTANCE.md, FINAL-OPPORTUNITY-REVIEW.md, known-better-candidates.md, performance-carry-forward.md; ../2026-10-04-release-0.1/OPPORTUNITIES.md and closed result reports.",
    "host": "../2026-10-04-host-performance-audit.md: passive governor/topology/busy-frequency/thermal/power observations, not a claimed improvement.",
    "source-backlog": "../2026-10-04-automatic-specialised-models/RC-BACKLOG-HANDOFF.md, implementation owner's post-stop read-only inventory (groups A–G and canonical source comparison).",
    "gpu-review": "New direct user request in CIX Optimisation thread 01a0f927-3e23-7cb1-bdc3-cb7d08783ade: 'I want you to investigate additionally if there are any GPU/CUDA OPTIMISATION OPPORTUNITIES AS WELL'. Bounded audit owned there under ../2026-10-04-gpu-cuda; no GPU workload or benchmark restart authorized by this ledger addition.",
    "gpu-methods": "Additional direct user steering in CIX Optimisation thread 01a0f927-3e23-7cb1-bdc3-cb7d08783ade: research GPU compression methodologies beyond current selection, and beneficial throughput/performance/interoperability/features/packages/distribution requirements. Audit divided among existing workers; benchmark HOLD unchanged.",
    "distribution-naming": "Direct user distribution steering reported by CIX Optimisation thread 01a0f927-3e23-7cb1-bdc3-cb7d08783ade: regularly formatted shipping files/directories named for mathematical/process concepts rather than Silesia/member or file-type inference; chemical.rs explicitly rejected. Current implementation mapping in ../2026-10-04-native-rc/source-naming.json uses structured_frames.rs, record_ordering.rs, address_relations.rs, volume_lifting.rs and strided_values.rs; names reflect implemented content, not pending capabilities. Historical evidence and third-party identities stay unchanged.",
    "platform-delivery-2026-10-05": "Direct user instruction in coordinator thread 01a103be-69f6-76b1-aa46-b1c65331c533: no graphical app; dependable cross-platform end-user compression; PAQ mandatory; accepts GPL where required and no commercial-exploitation requirement; Apple ID available, Windows signing application can be started; phased delivery; QEMU or online runners including GitHub explicitly authorised for actual software validation.",
    "launch-coverage-2026-10-05": "Direct user instruction received in SDK thread 01a10495-8aa1-7893-81eb-3eb28ebe3f51 and confirmed by implementation owner: maximize practical launch platform/language/SDK/integration coverage; use emulation where possible but missing target execution does not gate an appropriately prepared build/distribution. Exact directive and 159 planning groups are in ../2026-10-05-launch-integration-coverage/LAUNCH-COVERAGE-PLAN.txt and coverage.json.",
    "i18n-readiness-2026-10-05": "Direct user instruction reported by owner thread 01a1098c-af0d-7362-9920-39c75537afe0 and confirmed by CIX Optimisation: make every application text and possible user interaction translation-ready; translations themselves are not required yet. Source owner is inventorying and implementing catalog/extraction/coverage and coordinated Rust CLI human text.",
    "service-programme-2026-10-05": "User approved the proposed standalone-server/integration plan in thread 01a10981-5ed6-7971-8ec5-926e43cb5ba8; CIX Optimisation confirmed source ownership. Full next-release scope: local/shared/hosted server; unified API/schema/MCP; durable jobs; versioned managed storage, snapshots/retention/sync/mounts; explicit TCP/UDP tunnels; S3/WebDAV/SFTP/SMB/NFS; existing159 coverage groups. FAST defaults for new storage/network, online writes/cached reads, caller-authorised MCP operations. Source handoff and detailed contracts remain required; no deployment/publication permission inferred.",
    "managed-configuration-auth-2026-10-05": "Direct user approved proposed plan in SDK/config thread01a10495-8aa1-7893-81eb-3eb28ebe3f51: one executable/permittedcodec libraries, one versioned TOML configuration per invocation, offline CLI and explicit managedSDK config/identitycontext; adminenforced sharedRBAC/resourcecaps; built-in HTTP/gRPC/localIPC; localpasswords/APIkeys/mTLS, OS/hostidentities, optionalOIDC/LDAP/Kerberos/SSPI/PAM/SAML and OSsecretstores/protectedconfigfallback; confinedserverroots/hosthandles; atomicconfigreload; no mandatorysystemd/registry/authdatabase. Coordinate with existing service/config.rs and service/auth.rs owners; no completion claim."
  },
  "native_port_groups": [
    {
      "group": "Orchestration",
      "reference": "engine/model/CLI/backends",
      "required": "Catalogue, admission, tie priority, resources, reports, CIXP and native library bridge dispatch."
    },
    {
      "group": "Mixed content",
      "reference": "heterogeneous/regions",
      "required": "CIXH1 paid framing, region/nested selection, unknown fallback, decode and aggregate limits."
    },
    {
      "group": "Registry",
      "reference": "specialized/image_grid/legacy dispatch",
      "required": "Every retained family and historical binary/ASCII magic; no corpus-based routing."
    },
    {
      "group": "Chemical and database",
      "reference": "SDF geometry/hydrogen; MyISAM constraints/remaining counts/fixed columns; multinomial",
      "required": "Exact parsers/transforms/ranks/counts/framing/inverses; reusable Rust primitives do not alone establish parity."
    },
    {
      "group": "Grid/image/volume",
      "reference": "WCSTools float grids; grid context/feedback/interval/conditional/grouped; spatial/volume/multiscale",
      "required": "Native validated layouts, grouped prediction, direct JXL API, dtype/output limits and historical frames."
    },
    {
      "group": "Executable",
      "reference": "ELF/ECOFF/TAR fields, constraints, GOT, relocation, pointers, calls, sections, symbols, pdata, ordered subset, filters/joint discount",
      "required": "Input-derived complete reversible coverage and historical frames; generic CIXB1 wrapping is not a substitute."
    }
  ],
  "gate_rule": "All listed pre_benchmark_prerequisites and pre_benchmark_external_obligations need accepted current-RC evidence before RC51 review. Conditional external outcomes also need evidence if their stock-support claim is made. RC51 readiness binds the freeze/benchmark plan and independent review; only then can HOLD transition to READY. RC52 remains required after the transition and must never be a prerequisite for itself. This consistency contract does not authenticate test receipts or authorize changing scope.",
  "pre_benchmark_prerequisites": [
    "RC01",
    "RC02",
    "RC03",
    "RC04",
    "RC05",
    "RC06",
    "RC07",
    "RC08",
    "RC09",
    "RC10",
    "RC11",
    "RC12",
    "RC13",
    "RC14",
    "RC15",
    "RC16",
    "RC17",
    "RC18",
    "RC19",
    "RC20",
    "RC21",
    "RC22",
    "RC23",
    "RC24",
    "RC25",
    "RC26",
    "RC27",
    "RC28",
    "RC29",
    "RC30",
    "RC31",
    "RC32",
    "RC33",
    "RC34",
    "RC35",
    "RC36",
    "RC37",
    "RC38",
    "RC39",
    "RC40",
    "RC41",
    "RC43",
    "RC44",
    "RC45",
    "RC46",
    "RC47",
    "RC48",
    "RC49",
    "RC50",
    "RC55"
  ],
  "external_obligations": [
    {
      "id": "RC42-owned",
      "parent": "RC42",
      "status": "open",
      "pre_benchmark_required": true,
      "dependent_ids": [
        "RC42"
      ],
      "requirement": "Owned per-format proposals, feasible prototypes, source/compatibility evidence and explicit infeasibility evidence where applicable. A pending upstream decision does not excuse missing owned work.",
      "current_rc_evidence": []
    },
    {
      "id": "RC54-sdk-runners",
      "parent": "RC54",
      "status": "open",
      "pre_benchmark_required": true,
      "dependent_ids": [
        "RC24",
        "RC28",
        "RC29",
        "RC30",
        "RC31",
        "RC32",
        "RC33",
        "RC34",
        "RC35",
        "RC36",
        "RC37",
        "RC38",
        "RC39",
        "RC40",
        "RC41",
        "RC43"
      ],
      "requirement": "Account for real pinned SDKs/toolchains/providers required by each claimed artifact and record runner availability separately. This mandatory obligation is artifact preparation and truthful claim disposition, not a universal runtime-execution gate. Missing target runtime hardware/emulator/runner alone does not prevent launch of an appropriate source-bound build/distribution labelled unvalidated. Actual execution is required for validated labels; source SDKs, recipes and proposals are separate delivery classes. Missing essential build/provider closure or known failures cannot pass as ready binaries. Continue authorised bounded QEMU/hosted validation where practical.",
      "current_rc_evidence": []
    },
    {
      "id": "RC54-identities",
      "parent": "RC54",
      "status": "open",
      "pre_benchmark_required": true,
      "dependent_ids": [
        "RC26",
        "RC28",
        "RC29",
        "RC30",
        "RC32",
        "RC33",
        "RC34",
        "RC38",
        "RC40",
        "RC41",
        "RC42"
      ],
      "requirement": "Each adapter/format has collision-free documented development identity and explicit experimental-versus-stock compatibility profile. No invented registration or existing codec-ID reuse.",
      "current_rc_evidence": []
    },
    {
      "id": "RC42-upstream",
      "parent": "RC42",
      "status": "external_pending",
      "pre_benchmark_required": false,
      "required_if_claim": "stock_format_extensions",
      "dependent_ids": [
        "RC42"
      ],
      "requirement": "Actual upstream/standard acceptance and qualified stock support required before claiming stock support for format extensions; a documented experimental proposal/prototype does not establish it.",
      "current_rc_evidence": []
    },
    {
      "id": "RC54-registry-stock",
      "parent": "RC54",
      "status": "external_pending",
      "pre_benchmark_required": false,
      "required_if_claim": "registered_stock_interoperability",
      "dependent_ids": [
        "RC29",
        "RC30",
        "RC38",
        "RC40",
        "RC41",
        "RC42"
      ],
      "requirement": "Real registry allocation/upstream release and interoperability evidence before claiming registered/stock-compatible integration. Experimental CIX-owned work remains separately required.",
      "current_rc_evidence": []
    }
  ],
  "pre_benchmark_external_obligations": [
    "RC42-owned",
    "RC54-sdk-runners",
    "RC54-identities"
  ],
  "support_claims": {
    "stock_format_extensions": false,
    "registered_stock_interoperability": false
  },
  "readiness": {
    "rc_identity": null,
    "freeze_manifest": null,
    "benchmark_plan": null,
    "independent_review": null,
    "transition_accepted": false
  },
  "additional_investigations": [
    {
      "id": "RC50-GPU",
      "parent_requirement": "RC50",
      "status": "audit_complete_optional_provider_unqualified",
      "owner": "CIX Optimisation / 01a0f927-3e23-7cb1-bdc3-cb7d08783ade",
      "evidence_directory": "../2026-10-04-gpu-cuda",
      "evidence": [
        "docs/research/2026-10-04-gpu-cuda/OPPORTUNITIES.md",
        "docs/research/2026-10-04-gpu-cuda/PROBE-SPEC.md",
        "docs/research/2026-10-04-gpu-cuda/source-requirements.json",
        "docs/research/2026-10-04-rc-reconciliation/RESEARCH-CLOSURE.txt",
        "docs/research/2026-10-04-rc-reconciliation/RESEARCH-CLOSURE.json"
      ],
      "qualification": "The bounded source/prior-art/host audit is complete. No GPU workload, measured GPU performance or provider qualification was performed. Conditional source, SDK, format, resource, interoperability, licensing and distribution obligations remain in force. This is not RC50 acceptance or deferral of a required product feature.",
      "scope": "Bounded source/prior-art/host opportunity audit; no GPU experiment/benchmark or speculative implementation commitment. Expanded to additional lossless GPU compression methods and SDK/interoperability/package/distribution requirements; derive conditional source obligations from evidence, not mandatory adoption of every candidate."
    }
  ],
  "platform_delivery_direction": {
    "date": "2026-10-05",
    "source": "platform-delivery-2026-10-05",
    "gui": "excluded_by_user",
    "paq": "mandatory_for_complete_product",
    "licensing": "GPL-compatible full distribution authorised where dependencies require it; choose exact compatible terms from the verified closure, preserve all third-party rights; no separate approval needed merely because GPL is required",
    "signing": "Prepare Apple Developer ID/notarization and Windows publisher signing. User-authorised private mailbox review on 2026-10-05 found Apple Developer Program enrolment confirmation dated 2026-03-08; current membership status, Team ID and usable Developer ID signing identity remain unverified. No Windows signing record was located in targeted searches; user can start Windows certification. Completed signing is a later distribution milestone, not a prerequisite to private functional validation. Do not copy private mailbox content or account identifiers into the repository",
    "runner_authority": "Provision QEMU VMs and use accessible hosted runners including GitHub for bounded actual target-software validation",
    "actions_exception": "Prior blanket Actions-disabled policy is superseded only for scoped private platform-validation workflows. Inventory and disable old research/benchmark/publication workflows before enabling the repository, and use manual explicit dispatch with a pinned source identity. Root owns enablement/dispatch.",
    "continuing_holds": [
      "benchmark RC51 gate",
      "public repository/release/publication",
      "old benchmark automations",
      "corpus acquisition",
      "third-party source edits"
    ],
    "resource_policy": "Existing aggregate resource policy remains; root schedules local and hosted work with explicit per-job budgets and records any provider constraints. No new subscription, paid runner purchase or budget increase follows automatically.",
    "qualification": "Maximum practical launch coverage with explicit per-artifact construction/execution/capability/delivery/signing status. Missing target execution alone is non-gating for an appropriately prepared build/distribution. Validated support requires actual scoped native/virtualized/emulated/simulator evidence; unexecuted builds remain visibly unvalidated. Common correctness, target build/link/provider/package/license closure and known-defect repair remain required. Emulated timings are not native performance.",
    "owner": "CIX Optimisation / 01a0f927-3e23-7cb1-bdc3-cb7d08783ade",
    "status": "authorised_direction_and_infrastructure_discovery; no_target_run_or_licence_acceptance_claim",
    "coverage_inventory": "../2026-10-05-launch-integration-coverage/coverage.json",
    "coverage_inventory_note": "159 planning groups initially:41 platform,38 language/runtime,52 integration,28 distribution; every group has artifact/disposition ownership, no implied completed-support count or arbitrary cutoff."
  },
  "additional_required_scope": {
    "i18n_readiness": {
      "status": "required_for_current_rc_source_freeze",
      "source": "i18n-readiness-2026-10-05",
      "owner": "01a1098c-af0d-7362-9920-39c75537afe0 with CIX Optimisation integration",
      "linked_requirements": [
        "RC11",
        "RC20",
        "RC23",
        "RC44",
        "RC48",
        "RC50"
      ],
      "translations_required_now": false
    },
    "standalone_server_and_integrations": {
      "status": "required_for_current_rc_source_freeze",
      "source": "service-programme-2026-10-05",
      "owner": "01a10981-5ed6-7971-8ec5-926e43cb5ba8 with CIX Optimisation integration",
      "linked_requirements": [
        "RC20",
        "RC23",
        "RC44",
        "RC48",
        "RC50"
      ],
      "source_handoff_received": false,
      "deployment_authorised_by_this_record": false,
      "additional_approved_contract": "managed-configuration-auth-2026-10-05"
    }
  }
}
```
