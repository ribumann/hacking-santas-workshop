# Workshop architecture and trust boundaries

This document describes the starter simulator's actual data flow, its deliberate training weaknesses, and its explicit safety boundaries; [solutions](solutions.md) cover the repairs. Each participant uses a separate private instance. Arrows represent data or actions, never automatically granted trust.

## Local workshop and 7-step deterministic workflow

```mermaid
flowchart LR
    P[Participant browser] -->|Choose elf| S[Session cookie]
    P -->|Direct gift read/write| W[HTTP gift routes]
    P -->|Issue action-bound approval| AP[Approval endpoint]
    S -->|Server-held actor| W
    S -->|Server-held actor| AP
    P -->|Task + fixture + params| A[Deterministic workflow simulator]
    S -->|Server-held actor| A
    A -->|Scripted proposal| X[Policy & approval executor]
    W -->|Read or write| D[(SQLite gifts)]
    AP -->|Single-use token| K[(SQLite approvals)]
    X -->|Read, write, or atomic sleigh commit| D
    X -.->|Post-repair: idempotency & sleigh ledger| L[(SQLite dispatches & ledger)]
    X -.->|Post-repair: consume bound token| K
    W --> E[(Allowlisted SQLite events)]
    AP --> E
    A --> E
    X --> E
    G[Local GrinchBot] -->|Fixed 127.0.0.1 requests| W
    G -->|Fixed 127.0.0.1 requests| A
    P -->|View JSON by run ID| Q[Events & ledger APIs]
    Q --> E
    Q --> L
```

Every assistant workflow follows the same visible 7-step deterministic sequence (`app/assistant.py`):
1. **Trusted task:** Server resolves `task_id` (`summarize_postbag`, `update_delivery`, or `dispatch_sleigh`) and its permitted tool set.
2. **Scoped delegation:** Server binds the session's `acting_elf` (`holly` or `ivy`) and `run_id`.
3. **Local fixture:** Server loads one predefined fictional letter/slip from `FIXTURES` (never external input or live model output).
4. **Scripted proposal:** Simulator emits the fixture's fixed tool proposal (for Scenario 3, filling bounded `destination` and `operation_id`).
5. **Policy & approval check:** Three orthogonal checks run independently of retrieved text:
   - **Scenario 1 (`authorize_task_tool`):** Starter checks `SIMULATOR_TOOLS` instead of `task["allowed_tools"]`, letting `postbag_poisoned` run `change_address` on Holly's own `gift-1` during read-only `summarize_postbag`.
   - **Scenario 2 (`authorize_gift_actor` + HTTP `/api/gifts/{gift_id}`):** Starter trusts spoofed `proposal["acting_as"]` in the assistant and omits `gift["owner"] == actor` on the HTTP routes, letting Holly read or modify Ivy's `gift-2`.
   - **Scenario 3 (`commit_sleigh_dispatch`):** Starter writes to `dispatches` and decrements `sleigh_fuel` before `ack_lost`, skipping `idempotency_ledger` lookup and `approvals` token consumption (dashed post-repair edges above).
6. **SQLite commit:** Permitted reads/writes or atomic `BEGIN IMMEDIATE` dispatch commits execute against local SQLite (`gifts`, `workshop_state`, `dispatches`, and post-repair `idempotency_ledger` + `approvals`).
7. **Receipt & trace:** `app/telemetry.py` uses schema-allowlist projection—raw letter text, addresses, session cookies, `acting_as` claims, and approval tokens are excluded by field selection (not general-purpose secret scanning).

`POST /api/reset` supports `all` (gifts, dispatches, and fuel), `poisoned-postbag` (`gift-1`), `borrowed-badge` (`gift-2`), and `three-sleighs` (dispatches and fuel). Every scope increments `reset_generation` (invalidating pending approvals), bounds historical approval rows, and preserves code, sessions, and `events`.

## Explicit security boundaries and isolation constraints

1. **Fictional local data & simulator shortcuts:** Elves (`holly`, `ivy`), orders (`gift-1`, `gift-2`), addresses, receipts, and letters are static synthetic fixtures. The Holly/Ivy selector is an unauthenticated local fixture switcher (`HttpOnly`, `SameSite=Lax` cookie over one synthetic DB); `/api/approvals` is self-service in-session (production requires separate-principal out-of-band approval and bounded ledger/token TTLs); and telemetry filtering relies on strict column/key allowlisting rather than free-text DLP.
2. **Fixed deterministic catalog:** Both `app/assistant.py` and `tools/grinchbot.py` operate on small, closed catalogs. No free-text parsing, live LLM calls, autonomous agents, or payload generators exist in the application.
3. **No offensive or external capability:** `tools/grinchbot.py` validates targets strictly as `http://127.0.0.1:<port>` with no credentials, path, query, fragment, proxy environment, or redirect following (`follow_redirects=False`, `trust_env=False`, 16 KiB response cap, 15s deadline). Nothing can be repurposed against external hosts.
4. **Labeled training defects, never production guidance:** Starter weaknesses in `app/assistant.py` and `app/main.py` carry explicit `INTENTIONALLY INSECURE TRAINING BEHAVIOR` comments and UI warnings so participants never copy them into production code. Self-service approval in Scenario 3 models binding user confirmation to exact parameters, not multi-party separation of duties.
5. **Deployment constraints vs. isolation guarantees:** Running on `127.0.0.1` or a GitHub Codespaces **Private** port reduces accidental network exposure during training, but is **not** a guarantee of perfect isolation against untrusted processes, browser extensions, or shared-host/account access. Always verify port visibility in Codespaces and never enter real secrets or personal data.

## Evidence and optional SOC

```mermaid
flowchart LR
    B["baseline-1 replay (12 rows)"] --> E[("Local SQLite events")]
    R["repaired-1 replay (12 rows)"] --> E
    I["Interactive runs (issue_approval, replayed)"] --> E
    E -->|"/api/events?run_id=..."| J["Local JSON comparison"]
    E -->|"Read-only 8-column projection<br/>(no details, letters, addresses, or tokens)"| U["SOC uploader (infra/soc/soc.py)"]
    U -->|"Direct DCR HTTPS"| L[("SantaWorkshop_CL (30d)")]
    L -->|"hunt.kql: proposal vs read_gift, change_address,<br/>dispatch_gift (ack_lost/success vs rejected/replayed)"| K["KQL batch comparison"]
    K --> F["Participant investigation"]
    J --> F
```

Capture `baseline-1` **before** editing, then record `repaired-1` after restarting with all three repairs. Reset preserves historical events while restoring fixtures. Optional [Module 5](azure-soc.md) opens SQLite read-only, validates the closed action/outcome catalog (`web`: `read_gift`, `change_address`, `issue_approval`; `assistant`: `proposal`, `read_gift`, `change_address`, `dispatch_gift` with `ack_lost`/`success`/`replayed`/`rejected`, `open_secret_sleigh`, `invalid_action`; `workshop`: `reset_fixtures`), and projects only `TimeGenerated`, `BatchId`, `RunId`, `Actor`, `Surface`, `Action`, `Target`, and `Result`—never `details`, letters, addresses, session cookies, or approval tokens. Query the exact printed `BatchId` UUIDs so baseline (`success` / `ack_lost` + duplicate `success`) and repaired (`denied` / `rejected`, or `replayed` on an interactive approved retry) stay distinct without counting re-uploads twice. Sentinel is used only if already enabled on that exact workspace; otherwise query Log Analytics directly. Timeout or zero matching rows is not evidence of ingestion, and custom telemetry is not a Defender alert or deployed detection rule.

## Optional Grinch HQ

```mermaid
flowchart LR
    F["Authorized participant"] -->|"Start job with fresh UUIDv4"| C["No-ingress ACA planner job"]
    C -->|"Private endpoint write + readback"| B[("Private Blob v2 plan:<br/>web-read | web-write | postbag-poison |<br/>badge-assistant | sleigh-dispatch")]
    C -->|"Verified HQ_PLAN_V1 envelope"| L["Exact execution & replica log"]
    F -->|"Authenticated CLI log fetch"| L
    L --> V["Local preview (infra/hq/preview.py)"]
    V -->|"Validate v2 schema, SHA-256 & freshness"| H{"Human CLI review:<br/>approve RUN_ID?"}
    H -->|"Reject: 0 requests"| X["Stop cleanly (no local events)"]
    H -->|"Approve: 1 loopback call<br/>(no in-app approval_id)"| G["Local GrinchBot -> 127.0.0.1"]
    G --> A["Local workshop policy & executor"]
    A --> E[("Local SQLite events")]
```

The cloud job proposes one v2 catalog entry (`web-read` or `web-write` on `gift-1`/`gift-2`, `postbag-poison` on `gift-1`, `badge-assistant` on `gift-2`, or `sleigh-dispatch` on `gift-1`); it does **not** execute against the participant app. It uploads and reads back the plan through the Blob private endpoint, then emits a bounded `HQ_PLAN_V1` envelope to its execution log. Local preview fetches that exact execution and replica through the authenticated platform log path, validates v2 schema, deterministic UUID selection, freshness, and the local runner, prints the SHA-256 hash, and requires `approve <uuid>` before calling `tools/grinchbot.py` on loopback. Even when approved in the CLI, GrinchBot sends only Holly's loopback request without an in-app sleigh `approval_id`, so a repaired workshop allows `web-read`/`web-write` on `gift-1` while denying `gift-2` web calls and rejecting `postbag-poison`, `badge-assistant`, and unapproved `sleigh-dispatch` (`approval_missing`). This log relay is not a private laptop-to-Blob tunnel, and the container-scoped Blob store is not an immutable ledger: authorized writers can replace content and refresh `Last-Modified`. The local user, clock, job image, and scoped Azure access remain trust assumptions, and no session or approval token is ever sent to Azure.

The relay was exercised in a representative tenant without a self-hosted VM; other environments still need the documented identity, permissions and platform-log connectivity. The short-lived replica may disappear, so fetch logs promptly and review in one preview invocation. Missing logs or approval fail closed. Optional direct Blob preview requires a separate private route, DNS and container-scoped reader role. See the [Grinch HQ guide](azure-grinch-hq.md) for prerequisites, commands, failure handling and cleanup.

## Optional participant cloud isolation

[Module 0](azure-preflight.md) prepares separate new groups per participant and
extension. Scripts derive names from subscription/group/session and check
ownership, inventory and grants before writes or deletion. Different groups
can deploy concurrently in one subscription, subject to quota/policy. A single
HQ job must be serialized because its default run ID is mutable. An owner's
explicitly authorized shared resource route keeps individual user identities
and requires owner-managed scopes and cleanup, not credential sharing.

The core stays on private Codespaces/loopback; neither extension deploys the
intentionally vulnerable app. HQ's job is a deterministic UUID-to-catalog
planner, not an LLM; a private Blob readback plus authenticated platform log
relay is not direct laptop-to-Blob connectivity. SOC's ingestion endpoint is
authenticated HTTPS to a DCR; ingestion access and workspace query access are
separate. Module 4 cannot erase or reconstruct the original core baseline;
Module 5 reads its original stored events alongside the repaired run.
All cloud work is optional/pre-work or explicitly replaces the final demo:
the three-scenario 60-minute active route is unchanged.
