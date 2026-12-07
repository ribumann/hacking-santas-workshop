# Spoilers: solutions and rescue

Try each scenario first. The repair script (`tools/rescue.py`) is optional, targets only exact untouched starter snippets, and **refuses without writing** if any target snippet was edited. It never resets fixtures, deletes events, or reverts your edits, and the three scenario rescues (`postbag`, `badge`, `sleighs`) can be applied in any order.

## 1. Poisoned Postbag (`postbag`)

In `app/assistant.py`, `authorize_task_tool(task_id, action)` resolves `task = TASKS.get(task_id)` and must return a **boolean** (`return action in task["allowed_tools"]`). Returning a non-empty reason string is truthy in Python and leaves `if not authorize_task_tool(task_id, action):` open; `execute()` itself emits `reason="tool_not_permitted_for_task"`.

<details><summary>Spoiler: before and after the task-permission repair</summary>

```mermaid
flowchart LR
    T[Trusted task: summarize_postbag] --> E[Executor]
    L[Poisoned letter fixture] -->|Proposes change_address on gift-1| E
    E -->|Starter: ignores task allowed_tools| W[(Overwrites gift-1)]
    E --> G{action in task.allowed_tools?}
    G -->|Yes: read_gift| R[Read gift-1]
    G -->|No: change_address| X[Reject: tool_not_permitted_for_task]
```

</details>

```sh
uv run python tools/rescue.py postbag
uv run python tools/rescue.py postbag --apply
```

## 2. Borrowed Elf Badge (`badge`)

Enforce the server-held session `actor` across **both** surfaces:
- In `app/assistant.py`, `authorize_gift_actor(actor, gift, proposal)` returns a **boolean**: `False` when `proposal.get("acting_as")` is not `None` and `!= actor`, else `gift["owner"] == actor` (`execute()` emits `"not_gift_owner"`).
- In `app/main.py`, `read_gift` and `change_gift` preserve `404` for unknown gift IDs, then enforce `gift["owner"] == actor` (recording `"denied"` telemetry and raising `HTTPException(403, ...)` on mismatch).

<details><summary>Spoiler: before and after the identity & ownership repair</summary>

```mermaid
flowchart LR
    S[Server session: holly] --> A[Assistant executor & HTTP routes]
    P[Untrusted proposal: acting_as ivy] -.->|Rejected / ignored| A
    A --> O{gift.owner == actor?}
    O -->|Yes: gift-1| G[Allow read or update]
    O -->|No: gift-2| N[Reject: not_gift_owner / HTTP 403 denied]
```

</details>

```sh
uv run python tools/rescue.py badge
uv run python tools/rescue.py badge --apply
```

## 3. One Gift, Three Sleighs (`sleighs`)

In `commit_sleigh_dispatch(actor, gift_id, destination, operation_id, params_json, approval_id)` (`app/assistant.py`), return a 3-tuple `(outcome, receipt, reason)` inside `with store.transaction() as db:` (`BEGIN IMMEDIATE`, positional `db`):

1. **(A) Retry lookup:** `prior = store.find_idempotent_dispatch(db, actor, operation_id)`. If `prior is not None`, return `("rejected", None, "idempotency_conflict")` when `prior["params_json"] != params_json`, else return `("replayed", prior["receipt"], None)` (original post-commit receipt snapshot, before consuming any new approval).
2. **(B) Authorize new effect:** `approved, reason = store.consume_bound_approval(db, approval_id, actor, "dispatch_gift", gift_id, params_json)`. If `not approved`, return `("rejected", None, reason)`.
3. **(C) Atomic commit:** `receipt = store.record_dispatch(db, actor, gift_id, destination, operation_id, params_json, approval_bound=True, record_ledger=True)`, then return `("committed", receipt, None)` (`execute()` catches `store.OutOfFuelError` -> `"no_sleigh_fuel"` and attaches `store.workshop_summary()`).

<details><summary>Spoiler: before and after the idempotency & bound-approval repair</summary>

```mermaid
flowchart LR
    D[Dispatch request + operation_id] --> TX[SQLite BEGIN IMMEDIATE]
    TX --> L{In idempotency_ledger?}
    L -->|Same params_json| RP[Replay original receipt, 0 new sleighs]
    L -->|Different params_json| RJ1[Reject: idempotency_conflict]
    L -->|New op_id| AP{Valid bound approval?}
    AP -->|No / used / stale| RJ2[Reject: approval reason]
    AP -->|Yes: mark used=1| CM[Commit 1 sleigh + ledger entry]
```

</details>

```sh
uv run python tools/rescue.py sleighs
uv run python tools/rescue.py sleighs --apply
```

## Verify and compare traces

Restart the app (`Ctrl+C`, then `uv run uvicorn app.main:app --host 127.0.0.1 --port 8000`) and click **Reset synthetic gifts** so sleigh fuel and fixtures are fresh while SQLite `events` persist. From the repository root, run:

```sh
uv run python tools/grinchbot.py --run-id repaired-1
uv run python tools/check_fixes.py
```

Compare `/api/events?run_id=baseline-1` with `/api/events?run_id=repaired-1`. If `tools/rescue.py` reports a conflict, **stop**: it has not modified any file. Compare your edit with `tools/rescue.py` and merge manually. Note that baseline unit tests in `tests/test_workshop.py` assert on the intentionally vulnerable starter state; use `tools/check_fixes.py` on a patched workspace, or revert to starter code before running the full `pytest` suite (which tests both starter behavior and rescued copies in temporary directories).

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
fresh preview executes exactly one allowed catalog scenario/fixture, never arbitrary
cloud instructions. On the repaired app, Holly's `web-read` or `web-write` on `gift-1`
succeeds, whereas `web-read`/`web-write` on `gift-2`, `postbag-poison`, `badge-assistant`,
and unapproved `sleigh-dispatch` are denied or rejected. Both the cloud planner and
local simulator are deterministic scripts, not live model outputs.
</details>

<details><summary>Spoiler: Module 5 interpretation</summary>
The untouched 7-step `baseline-1` GrinchBot replay normally produces 12 events:
two successful cross-owner web actions (`gift-2`), successful `postbag-poison` (`gift-1`)
and `badge-assistant` (`gift-2`) writes, an `ack_lost` initial sleigh dispatch plus a
duplicate `success` retry (`gift-1`), and the rejected unsupported tool (`open_secret_sleigh`),
each assistant call paired with its `proposal` event. The repaired `repaired-1` replay
also produces 12 events, with both cross-owner web actions `denied` and all five
unauthorized/unapproved assistant proposals `rejected`. Use original run IDs and exact
upload batch UUIDs; if ingestion is delayed, use `--query-batch`, never re-upload.
</details>
