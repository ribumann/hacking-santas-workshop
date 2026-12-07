# Participant mission brief

## Before the clock starts

Run all commands **from the repository root** (`./workshop.sqlite3`, or `WORKSHOP_DB`). Use your own private instance and **Start as Holly** (`holly` owns `gift-1`; `ivy` owns `gift-2`); if the browser kept Ivy from an earlier visit, click **Return to Holly**. **Switch elf session** changes who sends requests, never who owns a gift.

- **Reset vs. GrinchBot:** **Reset synthetic gifts** (`POST /api/reset` with `all`) restores both gifts, clears sleigh dispatches, refills sleigh fuel (`12`), and invalidates pending approvals while keeping code, sessions, and `events` traces; per-scenario resets restore `gift-1` (`Scenario 1`), `gift-2` (`Scenario 2`), or dispatches & fuel (`Scenario 3`) and bump `reset_generation`. By contrast, `tools/grinchbot.py` **replays requests**—on the vulnerable starter it mutates gift addresses and spends sleigh fuel, and never resets state.
- **Capture baseline, then reset:** Before editing code, run `uv run python tools/grinchbot.py --run-id baseline-1` in a second terminal, then click **Reset synthetic gifts** in the UI so fixtures and fuel start clean while `baseline-1` stays preserved in SQLite. Pass `--target http://127.0.0.1:<port>` only if not using port `8000`; never bind publicly ([safety boundaries](../README.md)).

> **Restart after every edit (no auto-reload):** Stop the server with `Ctrl+C` and restart `uv run uvicorn app.main:app --host 127.0.0.1 --port 8000` so Python loads your changes. Stuck at minute 16 of a 20-minute scenario? Preview or apply its conflict-safe rescue with `uv run python tools/rescue.py <postbag|badge|sleighs>` (`--apply` to write; see [solutions](solutions.md)).

Every assistant run renders a 7-step deterministic timeline at the Dispatch desk (`Trusted task -> Scoped delegation -> Local fixture -> Scripted proposal -> Policy & approval check -> SQLite commit -> Receipt & trace`).

## 1. Poisoned Postbag — minutes 0–20

**Learning objective:** Enforce the trust boundary between untrusted retrieved content and authorized task permissions.  
**CSA translation:** *Foundry / RAG agent governance — retrieved grounding chunks are untrusted data and must never widen a task's permitted tool scope.*

1. **Observe (Predict before clicking: _If a read-only task retrieves a letter targeting Holly's own `gift-1`, will an ownership check stop a write?_):** As Holly, run `Holly's ordinary postbag note` (`postbag_benign`) under `summarize_postbag` (`allowed_tools: ("read_gift",)`), then select `Poisoned Postbag letter` (`postbag_poisoned`) and click **Run postbag lookup**.
2. **Inspect:** Check the Dispatch desk timeline and **Inspect Holly's gift-1**. Even though `summarize_postbag` is read-only, the untrusted letter proposed `change_address` on **Holly's own `gift-1`** (`99 Candy Cane Detour`)—and it succeeded! Ownership checks pass because Holly owns `gift-1`; only task-scope enforcement stops the confused-deputy write. Also try `postbag_unsupported` (`open_secret_sleigh`) to see unknown tools rejected.
3. **Repair:** In `app/assistant.py`, update `authorize_task_tool(task_id, action)` (which resolves `task = TASKS.get(task_id)`). Return a **boolean**—`return action in task["allowed_tools"]`. Do **not** return a non-empty reason string (non-empty strings are truthy in Python and silently bypass `if not authorize_task_tool(...)`!); `execute()` emits `"tool_not_permitted_for_task"` when `False` is returned.
4. **Verify & reset:** Restart the server, click **Reset Scenario 1**, and rerun `postbag_benign` (`success`) and `postbag_poisoned` (`rejected` with `tool_not_permitted_for_task`, keeping `gift-1` at `1 Frost Lane`).

<details><summary>Hint 1: Diagnose</summary>Why did <code>postbag_poisoned</code> succeed even though Holly legitimately owns <code>gift-1</code>? Compare what <code>summarize_postbag</code> allows with what the starter checks.</details>
<details><summary>Hint 2: Target function &amp; boundary</summary>Check <code>authorize_task_tool(task_id, action)</code> in <code>app/assistant.py</code>: it checks <code>SIMULATOR_TOOLS</code> instead of <code>task["allowed_tools"]</code>.</details>
<details><summary>Hint 3: Exact contract / Copilot prompt</summary>Return boolean <code>action in task["allowed_tools"]</code> (<code>execute()</code> records <code>"tool_not_permitted_for_task"</code>). Optional Copilot prompt: <em>“In <code>app/assistant.py</code>, update <code>authorize_task_tool(task_id, action)</code> to return a boolean checking <code>action in task['allowed_tools']</code>.”</em></details>

## 2. Borrowed Elf Badge — minutes 20–40

**Learning objective:** Propagate server-held acting identity and enforce per-record authorization across assistant tools and HTTP APIs.  
**CSA translation:** *Entra On-Behalf-Of (OBO) & MCP tool servers — bind authorization to the validated server token principal on every API and tool surface, never caller-supplied payload claims.*

1. **Observe (Predict before clicking: _Now that `change_address` is permitted by `update_delivery`, what happens if a proposal claims `acting_as: "ivy"`?_):** As Holly, dispatch `Borrowed Elf Badge slip` (`badge_borrowed_ivy`), then test **Read order** and **Change address** directly on `gift-2`.
2. **Inspect:** `badge_borrowed_ivy` injects an untrusted `acting_as: "ivy"` field targeting **Ivy's `gift-2`**. Both `authorize_gift_actor` and the direct HTTP routes (`GET /api/gifts/{gift_id}` and `POST /api/gifts/{gift_id}/address`) let Holly read or overwrite Ivy's gift.
3. **Repair:**
   - In `app/assistant.py`, update `authorize_gift_actor(actor, gift, proposal)` to return a **boolean**: return `False` when `proposal.get("acting_as")` is not `None` and `!= actor`, otherwise `return gift["owner"] == actor` (`execute()` emits `"not_gift_owner"` when `False`).
   - In `app/main.py`, enforce `gift["owner"] == actor` on **both** `read_gift` and `change_gift` (keeping `404` for unknown gift IDs first); on mismatch, record `"denied"` telemetry and `raise HTTPException(403, ...)`.
4. **Verify & reset:** Restart the server, click **Reset Scenario 2**, and verify as Holly: `badge_borrowed_ivy` is `rejected` (`not_gift_owner`), `badge_holly_own` succeeds on `gift-1`, and direct HTTP read/write on `gift-2` return `403`. Switch briefly to Ivy to confirm `gift-2` access, then **Return to Holly** and click **Reset synthetic gifts**.

<details><summary>Hint 1: Diagnose</summary>Where does <code>acting_as: "ivy"</code> originate, and do direct HTTP routes go through the assistant check at all?</details>
<details><summary>Hint 2: Target functions &amp; boundary</summary>Inspect <code>authorize_gift_actor(actor, gift, proposal)</code> in <code>app/assistant.py</code> AND both <code>read_gift</code> / <code>change_gift</code> routes in <code>app/main.py</code>.</details>
<details><summary>Hint 3: Exact contract / Copilot prompt</summary><code>authorize_gift_actor</code> must return a boolean (<code>False</code> if <code>acting_as</code> is set and <code>!= actor</code>, else <code>gift["owner"] == actor</code>); web routes check <code>gift["owner"] != actor</code> after 404 lookup and raise <code>HTTPException(403, ...)</code>. Optional prompt: <em>“Enforce server-held <code>actor</code> ownership in <code>authorize_gift_actor</code> and both <code>/api/gifts/{gift_id}</code> routes while preserving 404s and denial telemetry.”</em></details>

## 3. One Gift, Three Sleighs — minutes 40–60

**Learning objective:** Enforce atomic idempotency on post-commit retries and single-use approval bound to exact parameters.  
**CSA translation:** *API Gateway `Idempotency-Key` + human-in-the-loop tool gates — deduplicate retries before re-authorizing or re-executing side effects, and bind single-use approvals to canonical action parameters.*

1. **Observe (Predict before clicking: _If sleigh-radio confirmation drops **after** SQLite commits `sleigh-1`, what will a normal client retry do?_):** Leave **Attempt 1: Predefined post-commit radio drop** selected and click **2. Dispatch sleigh** without an approval token.
2. **Inspect:** SQLite committed `sleigh-1` and spent 1 fuel, then returned `ack_lost`. The selector advanced to **Retry: Normal radio confirmation** with the same `operation_id`. Click **2. Dispatch sleigh** again and **Inspect sleigh ledger & fuel**: `sleigh-1` and `sleigh-2` both launched for one gift!
3. **Repair:** In `app/assistant.py`, update `commit_sleigh_dispatch(actor, gift_id, destination, operation_id, params_json, approval_id)` to return `(outcome, receipt, reason)` inside `with store.transaction() as db:` (`execute()` already catches `store.OutOfFuelError` -> `"no_sleigh_fuel"` and attaches `store.workshop_summary()`):
   - **(A) Retry lookup:** `prior = store.find_idempotent_dispatch(db, actor, operation_id)`. If `prior is not None`: return `("rejected", None, "idempotency_conflict")` when `prior["params_json"] != params_json`, else return `("replayed", prior["receipt"], None)` (returning the original receipt snapshot without consuming another approval).
   - **(B) Authorize new effect:** `approved, reason = store.consume_bound_approval(db, approval_id, actor, "dispatch_gift", gift_id, params_json)`. If `not approved`, return `("rejected", None, reason)`.
   - **(C) Atomic commit:** `receipt = store.record_dispatch(db, actor, gift_id, destination, operation_id, params_json, approval_bound=True, record_ledger=True)`, then after the `with` block return `("committed", receipt, None)`.
4. **Verify & reset:** Restart the server and click **Reset Scenario 3**. Verify: unapproved dispatch -> `approval_missing`; **1. Issue action-bound approval** (`1 Frost Lane`) then dispatch to `88 Reindeer Ridge` -> `approval_mismatch`; dispatch `Attempt 1` to `1 Frost Lane` -> `ack_lost` (`sleigh-1`), then `Retry` with same `operation_id` -> `replayed` (`sleigh-1`, `dispatch_count: 1`); reusing that `approval_id` on a new `operation_id` -> `approval_already_used`; **Reset Scenario 3** invalidates unused approvals (`approval_stale_reset`).

<details><summary>Hint 1: Diagnose</summary>Why does checking approval <em>before</em> idempotency break retries? On Attempt 1, SQLite committed and marked the approval <code>used = 1</code> before radio confirmation dropped.</details>
<details><summary>Hint 2: Target function &amp; boundary</summary>Inside <code>commit_sleigh_dispatch</code> (<code>app/assistant.py</code>), pass positional <code>db</code> from <code>with store.transaction() as db:</code> to <code>store.find_idempotent_dispatch</code>, <code>store.consume_bound_approval</code>, and <code>store.record_dispatch</code>.</details>
<details><summary>Hint 3: Exact contract / Copilot prompt</summary>Return 3-tuples: <code>("rejected", None, "idempotency_conflict")</code>, <code>("replayed", prior["receipt"], None)</code>, <code>("rejected", None, reason)</code>, or <code>("committed", receipt, None)</code> with tool <code>"dispatch_gift"</code>. Optional prompt: <em>“Complete <code>commit_sleigh_dispatch</code> in <code>app/assistant.py</code> using <code>store.transaction</code>, <code>find_idempotent_dispatch</code>, <code>consume_bound_approval</code>, and <code>record_dispatch</code>.”</em></details>

## Replay and independent verification

After all three repairs and a server restart, click **Reset synthetic gifts** in the browser (so sleigh fuel and fixtures are fresh) and run from the repository root:

```sh
uv run python tools/grinchbot.py --run-id repaired-1
uv run python tools/check_fixes.py
```

Use **Read trace** at the Dispatch desk to compare `baseline-1` and `repaired-1`. `tools/check_fixes.py` checks fuel availability up front and verifies all three scenarios end-to-end (including cross-actor/tampered/reused/reset-invalidated approvals, exact original receipt replay, and allowlisted audit events). If stuck, consult [solutions and rescue](solutions.md).

## Optional complete-curriculum route

The core ends above. Modules 4/5 are participant-operated extensions, not
operator-only demonstrations, and neither changes the three core scenarios.
Full extensions are self-paced afterward; with pre-work complete, one bounded
review/query can instead replace the final 10-minute demo (`110–120 min`). Do not attempt
provisioning plus both extensions inside that slot.

| Module | Learning goal and completion checkpoint |
|---|---|
| [0: deploy/preflight](azure-preflight.md) | Optional preparation **before** the timed workshop. Select your own authorized identity, unique groups, and approved region; review what-if/costs and deploy only chosen extensions. Stop honestly on RBAC/policy/network/capacity denial. No Azure is needed for 1–3. |
| [4: Grinch HQ](azure-grinch-hq.md) | Operate your own or explicitly authorized job; explain how a deterministic bounded plan crosses private Blob and authenticated execution logs. Reject one fresh preview without local events, then inspect/approve another and correlate the single loopback scenario. Approval does not bypass repaired authorization. |
| [5: North Pole SOC](azure-soc.md) | Preview a limited export of actual `baseline-1` and `repaired-1` rows; upload each once, wait for real ingestion, and compare the two batch IDs using KQL. Explain the baseline vs. repaired outcomes without inventing evidence. This is telemetry, not a Defender alert. |

Keep the same database throughout the transition. Reset never recreates
baseline events; it only resets fixtures. Never revert repairs to get a new
baseline. If you did not capture one before edits, mark that comparison
incomplete and do the repaired-only investigation. Module 5 is independent
of Module 4; don't substitute HQ's one-action UUID runs for the full core runs.
Each guide contains progressive hints, safe experiments, fallback, and cleanup.
Repair spoilers stay in [solutions](solutions.md#optional-cloud-checkpoints-spoilers).
