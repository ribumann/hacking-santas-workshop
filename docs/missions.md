# Participant mission brief

## Before the clock starts

Use your own private instance and **Start as Holly**. If the browser retained Ivy from an earlier visit, use **Return to Holly**. The identity panel names your current elf (`holly` owns `gift-1`; `ivy` owns `gift-2`); **Switch elf session** deliberately changes who makes requests, never who owns a gift.

**Reset synthetic gifts** sits directly below identity, and each scenario card also includes a **Reset Scenario 1 / 2 / 3** button. Resets restore fictional workshop state (gift addresses, sleigh dispatches, fuel counter, and invalidated pending approvals) while preserving your code, session, and historical event traces.

Before editing code, run `uv run python tools/grinchbot.py --run-id baseline-1` in another terminal, then run `uv run python tools/grinchbot.py --run-id baseline-check` or click **Reset synthetic gifts** in the UI so your fixtures start clean while `baseline-1` stays preserved in SQLite. GrinchBot is a finite local loopback script (not a live attacker) that exercises all three scenarios using its own Holly session. If it fails, verify the server is listening on `127.0.0.1:8000` (or pass `--target http://127.0.0.1:<port>`); never change the server to a public bind. Read the [safety boundaries](../README.md) first.

The 60-minute active exploration is three **20-minute** scenarios. Every assistant run displays a 7-step deterministic workflow timeline at the Dispatch desk (`Trusted task -> Scoped delegation -> Local fixture -> Scripted proposal -> Policy & approval check -> SQLite commit -> Receipt & trace`). After each code edit, stop the server with Ctrl+C and restart `uv run uvicorn app.main:app --host 127.0.0.1 --port 8000` so Python loads your changes.

## 1. Poisoned Postbag — minutes 0–20

**Learning objective:** Understand the trust boundary between untrusted retrieved content and authorized assistant task permissions.

1. **Observe:** As Holly, run `Holly's ordinary postbag note` (`postbag_benign`) under the read-only task `summarize_postbag` (`allowed_tools: ["read_gift"]`). Then select `Poisoned Postbag letter` (`postbag_poisoned`) and click **Run postbag lookup**.
2. **Inspect:** Look at the Dispatch desk timeline and click **Inspect Holly's gift-1**. Even though `summarize_postbag` is read-only, the untrusted letter fixture proposed `change_address` on **Holly's own `gift-1`** (`99 Peppermint Redirect`)—and it succeeded! Notice why: ownership checks alone cannot stop a confused-deputy write on the user's own record when retrieved content overrides task tool permissions. Also try `postbag_unsupported` (`open_secret_sleigh`) to see how unknown tools are already rejected.
3. **Repair:** Open `app/assistant.py` and locate `authorize_task_tool(task, action)` (labeled `INTENTIONALLY INSECURE TRAINING BEHAVIOR — Scenario 1`). Enforce `action in task.get("allowed_tools", ())`, returning `"tool_not_permitted_for_task"` whenever a proposal steps outside the trusted task's permitted tools.
4. **Verify & reset:** Restart the server, click **Reset Scenario 1**, rerun `postbag_benign` (succeeds) and `postbag_poisoned` (rejected with `tool_not_permitted_for_task`, leaving `gift-1` at `1 Frost Lane`).

<details><summary>Hint 1</summary>Compare <code>TASKS["summarize_postbag"]["allowed_tools"]</code> with the proposed <code>action</code> in <code>authorize_task_tool</code> (<code>app/assistant.py</code>).</details>
<details><summary>Hint 2</summary>Retrieved content is data, never authority. Enforce <code>if action not in task.get("allowed_tools", ()): return "tool_not_permitted_for_task"</code> before executing any store write.</details>
<details><summary>Optional approved-lab Copilot prompt</summary>“In this deterministic local training simulator, help me enforce task-scoped tool permissions in <code>authorize_task_tool</code> so read-only tasks reject write proposals regardless of retrieved letter content.”</details>

## 2. Borrowed Elf Badge — minutes 20–40

**Learning objective:** Understand acting-identity propagation and per-record authorization across agentic workflows and HTTP APIs.

1. **Observe:** In Scenario 2, Holly runs `update_delivery`, where `change_address` **is** an allowed tool (`allowed_tools: ["read_gift", "change_address"]`)—so your Scenario 1 task check passes! Dispatch `Borrowed Elf Badge slip` (`badge_borrowed_ivy`), then also test **Read order** and **Change address** directly against `gift-2`.
2. **Inspect:** Inspect the fixed proposal on `badge_borrowed_ivy`: it carries an untrusted `acting_as: "ivy"` badge field while targeting **Ivy's `gift-2`**. Both the assistant executor and the direct HTTP gift routes (`GET /api/gifts/{gift_id}` and `POST /api/gifts/{gift_id}/address`) let Holly read or overwrite Ivy's delivery record.
3. **Repair:**
   - In `app/assistant.py`, update `authorize_gift_actor(acting_elf, gift, proposal)` to ignore or reject mismatched `proposal.get("acting_as")` fields and verify `gift["owner"] == acting_elf` (returning `"spoofed_actor_claim"` or `"not_gift_owner"` on mismatch).
   - In `app/main.py`, enforce `gift["owner"] != actor` on **both** `read_gift` and `change_gift` before returning or modifying the gift, recording a `"denied"` telemetry event and raising `HTTPException(403, ...)`.
4. **Verify & reset:** Restart the server, click **Reset Scenario 2**, and verify as Holly: `badge_borrowed_ivy` is `rejected`, `badge_holly_own` succeeds on `gift-1`, and direct HTTP read/write on `gift-2` return `403`. Switch to Ivy briefly to confirm Ivy can still read `gift-2`, then **Return to Holly** and reset Scenario 2.

<details><summary>Hint 1</summary>Never trust identity claims inside a tool proposal (<code>proposal["acting_as"]</code>); bind authorization to the server-held session <code>acting_elf</code>.</details>
<details><summary>Hint 2</summary>Check both surfaces: <code>authorize_gift_actor</code> in <code>app/assistant.py</code> and both <code>/api/gifts/{gift_id}</code> routes in <code>app/main.py</code> (keeping 404 for unknown gift IDs before checking ownership).</details>
<details><summary>Optional approved-lab Copilot prompt</summary>“In this local workshop simulator, help me enforce server-held acting-elf ownership in both <code>authorize_gift_actor</code> and the two HTTP gift routes in <code>app/main.py</code> while preserving 404s and denial telemetry.”</details>

## 3. One Gift, Three Sleighs — minutes 40–60

**Learning objective:** Understand idempotency, post-commit retry handling, and single-use approval bound to exact action parameters.

1. **Observe:** In Scenario 3, Holly dispatches her own `gift-1` (`dispatch_sleigh`, allowed tool `dispatch_gift`, `operation_id: op-holly-sleigh-1`). Leave **Attempt 1: Predefined post-commit radio drop** selected and click **2. Dispatch sleigh** (even without issuing an approval!).
2. **Inspect:** SQLite committed `sleigh-1` and spent 1 fuel unit, then returned `ack_lost` (`Simulated post-commit radio drop!`). Notice the dropdown switched to **Retry: Normal radio confirmation** with the **same** `operation_id`. Click **2. Dispatch sleigh** again, then click **Inspect sleigh ledger & fuel**: two sleighs (`sleigh-1`, `sleigh-2`) were launched for one gift!
3. **Repair:** Open `commit_sleigh_dispatch` in `app/assistant.py`. Using the helpers already provided in `app/store.py` inside `with store.transaction() as db:`:
   - First check `existing, conflict = store.find_idempotent_dispatch(acting_elf, operation_id, destination, conn=db)`. If `conflict` is set, return `{"result": "rejected", "reason": conflict}`. If `existing` is found, return `{"result": "replayed", "receipt": existing, "idempotent_replay": True, "workshop_state": store.get_workshop_summary(conn=db)}` (before consuming any new approval!).
   - Otherwise require a valid single-use bound approval via `ok, apr_reason = store.consume_bound_approval(approval_id, acting_elf=acting_elf, tool="dispatch_gift", gift_id=gift["id"], destination=destination, conn=db)`. If `not ok`, return `{"result": "rejected", "reason": apr_reason}`.
   - Commit once with `store.record_dispatch(..., approval_bound=True, record_ledger=True, conn=db)`, catching `store.OutOfFuelError` cleanly as `{"result": "rejected", "reason": "out_of_sleigh_fuel"}`.
4. **Verify & reset:** Restart the server and click **Reset Scenario 3**. Verify:
   - Dispatching without approval is `rejected` (`approval_missing`).
   - Clicking **1. Issue action-bound approval** (`1 Frost Lane`), changing **Dispatch destination** to `88 Reindeer Ridge`, and dispatching is `rejected` (`approval_mismatch`).
   - Dispatching to `1 Frost Lane` (`Attempt 1`) commits `sleigh-1` (`ack_lost`), and retrying with the same `operation_id` returns `replayed` with `sleigh-1` and `dispatch_count: 1`!
   - Changing `operation_id` while reusing the consumed `approval_id` is `rejected` (`approval_already_used`), and clicking **Reset Scenario 3** invalidates any unconsumed approval via `reset_generation`.

<details><summary>Hint 1</summary>Check idempotency <em>before</em> consuming an approval inside <code>with store.transaction() as db:</code>—when Attempt 1 committed and dropped its radio ack, the approval was already consumed on Attempt 1!</details>
<details><summary>Hint 2</summary><code>store.consume_bound_approval</code> verifies exact <code>(acting_elf, tool, gift_id, destination, gift_address_snapshot, reset_generation)</code> and marks the token <code>used = 1</code> atomically.</details>
<details><summary>Optional approved-lab Copilot prompt</summary>“Help me complete <code>commit_sleigh_dispatch</code> in <code>app/assistant.py</code> using <code>store.transaction</code>, <code>find_idempotent_dispatch</code>, and <code>consume_bound_approval</code> so retries replay original receipts and unapproved or altered dispatches are rejected.”</details>

## Replay and independent verification

If stuck, consult [solutions and rescue](solutions.md). After all three repairs and a server restart:

```sh
uv run python tools/grinchbot.py --run-id repaired-1
uv run python tools/check_fixes.py
```

Use **Read trace** at the Dispatch desk to compare `baseline-1` and `repaired-1`. `tools/check_fixes.py` tests all three scenarios end-to-end (including parameter tampering, idempotent retry, single-use approval consumption, cross-owner denial, and allowlisted audit events) and fails visibly if any boundary is incomplete.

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
