# Workshop architecture and trust boundaries

This is the starter's actual flow, including deliberate gaps; [solutions](solutions.md) contain the repairs. Each participant uses a separate private instance. Arrows mean data or actions, not automatically granted trust.

## Local workshop

```mermaid
flowchart LR
    P[Participant browser] -->|Choose elf| S[Session cookie]
    P -->|Read or change gift| W[HTTP gift routes]
    S -->|Server-held actor| W
    P -->|Select letter ID| A[Deterministic simulator]
    S -->|Server-held actor| A
    A -->|Fixed proposal| X[Separate tool executor]
    W -->|Read or write| D[(SQLite gifts)]
    X -->|Read or write| D
    W --> E[(SQLite events)]
    A --> E
    X --> E
    G[Local GrinchBot] -->|Fixed loopback requests| W
    G -->|Fixed loopback requests| A
    P -->|View JSON by run ID| Q[Events API]
    Q --> E
```

The browser sends a session cookie; the server resolves the actor from its session store. `POST /session` chooses Holly or Ivy. The gift forms call `GET /api/gifts/{gift_id}` and `POST /api/gifts/{gift_id}/address`; the letter form calls `POST /api/assistant`. The Dispatch desk displays responses. The event link is `GET /api/events`, optionally filtered by `run_id`; `POST /api/reset` restores gifts without deleting events or code. Manual requests use run ID `manual` unless a valid `X-Workshop-Run` header is supplied.

Both HTTP routes and the independent assistant executor reach the same store. The starter lacks ownership checks on both paths; an HTTP fix alone does not guard the executor. The executor recognizes fixed action shapes but initially lacks actor/owner authorization, and its reject branch omits an execution event. A proposal event is not an execution outcome. The app's SQLite `details` can include proposals; avoid real or sensitive data even locally.

The simulator maps letter IDs to fixed proposals: no letter is sent to a model and no LLM behavior is tested. A real model would add a separate, untrusted model-output boundary; it must not decide its own authority. Copilot is optional developer assistance, not the app's assistant.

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
