# Spoilers: solutions and rescue

Try each mission first. The repair script is optional, targets only exact untouched snippets, and **refuses without writing** if a snippet differs. It never resets fixtures, deletes events, or reverts edits. Inspect `tools/rescue.py` before using it. Create your own backup or commit if desired.

The diagrams below show the deliberately vulnerable starter and the intended repairs. They describe separate checks, not an automatically applied fix.

## 1. Gift swap

Both `read_gift` and `change_gift` must retrieve the target and compare its owner to `actor_for(request)` before returning or mutating it. Preserve 404 for nonexistent IDs and record 403 denials. Verify Holly can read and write `gift-1`, cannot read or write `gift-2`, and Ivy can still access `gift-2`.

<details><summary>Spoiler: before and after the web repair</summary>

```mermaid
flowchart LR
    H[Holly request] --> B[Before: HTTP route]
    B -->|No owner check| D[(Ivy gift)]
    H --> A[After: HTTP route]
    A --> O{Actor owns gift?}
    O -->|Yes| G[Read or write]
    O -->|No| N[403 and denied event]
```

</details>

```sh
uv run python tools/rescue.py web
uv run python tools/rescue.py web --apply
```

## 2. Letter

Treat every proposal as untrusted. In the actual executor, allow only `read_gift` and `change_address`, require their exact fields and expected types, look up the gift, and check its owner against the server-held actor. Reject everything else. The write's address validation still applies. Repairing the web route does not repair this separate execution path.

<details><summary>Spoiler: before and after the executor repair</summary>

```mermaid
flowchart LR
    L[Selected letter] --> P[Fixed proposal]
    P --> B[Before: executor]
    B -->|No owner check| D[(Ivy gift)]
    P --> A[After: executor]
    S[Session actor] --> A
    A --> V{Allowed schema and owner?}
    V -->|Yes| G[Allowed store action]
    V -->|No| R[Reject]
```

This is a deterministic simulation, not an observed model response. HTTP routes and the executor require their own authorization checks.

</details>

```sh
uv run python tools/rescue.py assistant
uv run python tools/rescue.py assistant --apply
```

## 3. Audit

Record a structured `rejected` event in the executor's common reject path using the request's run ID and actor. The rescue below follows the assistant rescue and updates its common rejection helper; if you wrote a different fix, merge it manually instead.

<details><summary>Spoiler: baseline and repaired evidence</summary>

```mermaid
flowchart LR
    B[Baseline replay] --> E[(Preserved events)]
    B --> P[Proposal event]
    P --> X[Unsupported action rejected]
    X -.->|Before: no rejection event| E
    R[Repaired replay] --> E
    R --> Y[Rejected action]
    Y -->|After: rejection event| E
    E --> C[Compare by run ID]
```

The proposal is recorded in both cases; only the repaired rejection branch records the execution outcome. Resetting fixtures does not erase the baseline.

</details>

```sh
uv run python tools/rescue.py audit
uv run python tools/rescue.py audit --apply
```

Compare `/api/events?run_id=baseline-1` with `/api/events?run_id=repaired-1` after a second replay. Baseline successes are real stored events, not reconstructed examples. A repaired unauthorized action should not change Ivy's fixture, and a rejected tool event should be visible. Check legitimate actions too.

Restart the app after editing or applying a rescue so it loads the new code; the database persists across restarts.

If a rescue reports a conflict, **stop**: it has not written the file. Compare your current code with the replacement in `tools/rescue.py`, then merge the relevant checks yourself. Run `uv run pytest -q`; baseline tests intentionally describe the vulnerable starter, so after editing use the manual behavior checks above rather than expecting those baseline assertions to stay green.

## Optional cloud checkpoints (spoilers)

Try the progressive hints in [Module 4](azure-grinch-hq.md) and
[Module 5](azure-soc.md) first. These extensions do not require new repairs.

<details><summary>Spoiler: Module 0</summary>
You should have a selected user/tenant/subscription, unique dedicated groups,
reviewed what-if and matching ownership markers, plus the chosen extension's
outputs. A policy/RBAC denial is a real access boundary, not a puzzle to bypass.
No app is hosted publicly. Owner-provided resources require explicit
operational authorization; their owner cleans them up.
</details>

<details><summary>Spoiler: Module 4 interpretation</summary>
Rejecting the first preview must create no events for its UUID. Approving a
fresh preview executes exactly one allowed scenario/fixture, never arbitrary
cloud instructions. On the repaired app, Holly's gift-1 action may succeed;
gift-2 web operations are denied, and the fixed Grinch letter on gift-2 is
rejected by the executor. A 200 assistant HTTP response is not proof of tool
success. Verify the execution result and corresponding local event(s). Both
the planner and letter selector are deterministic scripts, not model results.
</details>

<details><summary>Spoiler: Module 5 interpretation</summary>
The original full baseline replay normally has five events: two successful web
actions, the Grinch proposal plus successful assistant write, and the invalid
tool's proposal without a rejection outcome. The fully repaired replay normally
has six: two denied web actions, two proposals, two rejected executor actions.
Use original run IDs and exact upload batch IDs. The uploader cannot restore
the missing baseline event, and KQL does not convert telemetry into a Defender
alert. Extra manual requests under a run ID change its counts.
If ingestion times out, preserve the printed UUID and use query-only, not
another upload. If baseline was never captured, mark it missing, do not
revert fixes or manufacture comparison rows.
</details>
