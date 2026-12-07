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
    X -->|Idempotency & sleigh ledger| L[(SQLite dispatches & ledger)]
    X -->|Consume bound token| K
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
   - **Scenario 1 (`authorize_task_tool`):** Starter omits checking `action in task["allowed_tools"]`, letting `postbag_poisoned` run `change_address` on Holly's own `gift-1` during read-only `summarize_postbag`.
   - **Scenario 2 (`authorize_gift_actor` + HTTP `/api/gifts/{gift_id}`):** Starter omits checking `gift["owner"] == acting_elf` (and `badge_borrowed_ivy` carries an untrusted `acting_as: "ivy"` claim), letting Holly read or modify Ivy's `gift-2`.
   - **Scenario 3 (`commit_sleigh_dispatch`):** Starter commits a sleigh dispatch and decrements `sleigh_fuel` before simulating a post-commit radio drop (`ack_lost`), without checking `(acting_elf, operation_id)` idempotency or consuming a single-use bound approval from `approvals`.
6. **SQLite commit:** Permitted reads/writes or atomic `BEGIN IMMEDIATE` dispatch commits execute against local SQLite tables (`gifts`, `workshop_state`, `dispatches`, `idempotency_ledger`, `approvals`).
7. **Receipt & trace:** `app/telemetry.py` records only allowlisted, token-sanitized fields—raw letter text, addresses, session cookies, spoofed `acting_as` claims, and approval tokens are never written to `events.details`.

`POST /api/reset` supports `all`, `poisoned-postbag`, `borrowed-badge`, and `three-sleighs`. Every reset restores its target fictional state, increments `reset_generation` (invalidating any pending approvals), bounds historical approval rows, and preserves source code, active sessions, and `events` traces.

## Explicit security boundaries and isolation constraints

1. **Fictional local data only:** All elves (`holly`, `ivy`), gift orders (`gift-1`, `gift-2`), addresses, sleigh receipts, and postbag letters are static synthetic fixtures in local SQLite/Python.
2. **Fixed deterministic catalog:** Both `app/assistant.py` and `tools/grinchbot.py` operate on small, closed catalogs. No free-text parsing, live LLM calls, autonomous agents, or payload generators exist in the application.
3. **No offensive or external capability:** `tools/grinchbot.py` validates targets strictly as `http://127.0.0.1:<port>` with no credentials, path, query, fragment, proxy environment, or redirect following (`follow_redirects=False`, `trust_env=False`, 16 KiB response cap, 15s deadline). Nothing can be repurposed against external hosts.
4. **Labeled training defects, never production guidance:** Starter weaknesses in `app/assistant.py` and `app/main.py` carry explicit `INTENTIONALLY INSECURE TRAINING BEHAVIOR` comments and UI warnings so participants never copy them into production code. Self-service approval in Scenario 3 models binding user confirmation to exact parameters, not multi-party separation of duties.
5. **Deployment constraints vs. isolation guarantees:** Running on `127.0.0.1` or a GitHub Codespaces **Private** port reduces accidental network exposure during training, but is **not** a guarantee of perfect isolation against untrusted processes, browser extensions, or shared-host/account access. Always verify port visibility in Codespaces and never enter real secrets or personal data.

## Evidence and optional SOC

```mermaid
flowchart LR
    B[Baseline replay] --> E[(Local events)]
    R[Repaired replay] --> E
    E -->|run ID filter| J[Local JSON comparison]
    E -->|explicit limited export| U[SOC uploader]
    U -->|direct DCR| L[Log Analytics table]
    L --> K[KQL batch comparison]
    K --> F[Participant investigation]
    J --> F
```

Capture baseline **before** editing, then use a different run ID after repairs. Reset preserves the original events. The optional participant [Module 5](azure-soc.md) describes selection, identity preflight, local export preview, bounded export and query-only polling: it sends selected event fields, not `details`, letters, addresses or session tokens. Query the printed batch IDs to avoid counting re-exports twice. Sentinel is used only if already enabled on that exact workspace; otherwise query Log Analytics. Timeout or zero matching rows is not evidence of ingestion. This custom telemetry is not a Defender alert or deployed detection.

## Optional Grinch HQ

```mermaid
flowchart LR
    F[Authorized participant] -->|Start bounded job| C[Cloud job]
    C -->|Private upload and readback| B[(Private plan blob)]
    C -->|Verified plan envelope| L[Exact execution log]
    F -->|Authenticated log fetch| L
    L --> V[Local preview]
    V -->|Validate plan and freshness| H[Human review]
    H -->|Explicit approval| G[Local GrinchBot]
    G -->|One catalog action on loopback| A[Local workshop]
    A --> E[(Local events)]
```

The cloud job proposes; it does **not** execute against the participant app. It uploads and reads back the plan through the Blob private endpoint, then emits a bounded envelope to its execution log. Local preview fetches the specified execution and its replica through the authenticated platform log path, validates the exact plan, run, freshness and local runner, displays its hash and requires approval before executing the in-memory selection. This is not a private laptop-to-Blob connection. The blob is not an immutable ledger: authorized writers can replace content and refresh its timestamp. The local user, clock, job image and scoped Azure access remain trust assumptions. No session token is sent to the job.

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
the three-mission 60-minute active route is unchanged.
