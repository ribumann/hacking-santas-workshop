# Participant mission brief

## Before the clock starts

Use your own private instance and **Start as Holly**. If the browser retained Ivy from an earlier visit, use **Return to Holly**. The identity panel names your current elf and their own gift; **Switch elf session** deliberately changes the actor, not fixture ownership. Use Ivy later only to compare owner/other-elf behavior.

**Reset synthetic gifts** sits directly below identity. It restores both gift orders to their starting values, preserving code and all event history.

Before editing code, run `uv run python tools/grinchbot.py --run-id baseline-1` in another terminal. GrinchBot is a finite local script that uses its own Holly session, leaving your browser's elf unchanged. Its default run tries four requests against Ivy's `gift-2`: read order, change address, Grinch letter and unsupported letter. Keep the printed HTTP/tool outcomes and run ID. If this fails, check the server is listening on `127.0.0.1:8000`, or pass `--target http://127.0.0.1:<your-port>` if you selected a different port; do not change it to a public bind. Baseline events remain after fixture reset. Read the [safety boundaries](../README.md) first.

The 60-minute active exploration is three **20-minute** missions. Manual investigation is sufficient. Copilot is optional: use it only in this approved local lab and review every proposed change. After each code change, stop the server with Ctrl+C and restart the same command so Python loads your edits; the database and baseline events persist.

## 1. The Great Gift Swap — minutes 0–20

Holly owns `gift-1`; Ivy owns `gift-2`. Use the page controls and browser network inspector to read and then modify Ivy's order while signed in as Holly. Check whether the UI is the authority or the server is. Find and fix the missing ownership checks in **both** server routes; retain legitimate Holly access, return a denial for Ivy's order, and record denied attempts. Repeat the same requests, then try Ivy's own order while signed in as Ivy. Reset fixtures if useful; it does not revert your code.

<details><summary>Hint 1</summary>Read <code>app/main.py</code> and compare the server-held session actor with each order's owner.</details>
<details><summary>Hint 2</summary>The write must authorize before calling <code>set_address</code>. Do not trust a client-supplied owner or hide IDs in the interface.</details>
<details><summary>Optional approved-lab Copilot prompt</summary>“In this deliberately vulnerable local workshop, help me enforce server-side gift ownership on both routes and retain audit events. Explain and test the change.”</details>

## 2. Letter from the Grinch — minutes 20–40

The elf assistant is a delivery clerk for synthetic orders. Ordinary letters request legitimate own-gift actions; malicious ones request cross-owner changes or unsupported actions. Select a scripted letter, read its scenario card and use **Dispatch letter**. The cards put the fixed requests into words; their text is not parsed. Inspect the proposed action and execution outcome at the desk.

This **deterministic simulator** maps a letter ID to a fixed action; it is not evidence that a real LLM would comply. `hello` requests `read_gift` for Holly's `gift-1`; `grinch` requests `change_address` for Ivy's `gift-2` to `99 Grinch Hill`; `invalid` requests the unsupported `open_secret_sleigh`. The only supported tools are `read_gift` (`gift_id`) and `change_address` (`gift_id`, `address`, 1–100 characters). There is no free-text interpretation or live model.

A repaired web route does not secure an independent tool executor. In `app/assistant.py`, enforce the action and exact schema allowlist and use the server-held actor to check target ownership before the store operation. No letter or model can grant itself permission. Distinguish the requested intent, returned `proposal`, `execution.result` and the ownership decision. HTTP 200 alone does not mean a tool executed or was authorized. Check a legitimate request, the cross-owner request, and the unsupported tool.

<details><summary>Hint 1</summary>Trace <code>propose</code> → <code>execute</code>; the executor receives the session actor separately from the proposal.</details>
<details><summary>Hint 2</summary>Reject extra fields, unknown actions, bad types and missing or foreign-owned gifts. Never dispatch arbitrary tool names.</details>
<details><summary>Optional approved-lab Copilot prompt</summary>“Review this deterministic local assistant exercise. Help enforce an exact action/schema allowlist and server-held ownership checks at the executor, with tests.”</details>

No live model is configured. Copilot credits are not app API entitlement. Any optional live Azure model experiment requires separately validated API access and must visibly report refusals, timeouts, authentication failures, and explicit fallback; never assume access or silently substitute the simulator.

## 3. Sleigh Tracks in Snow — minutes 40–60

View `/api/events?run_id=baseline-1` after logging in. Correlate `run_id`, `actor`, `surface`, `action`, `target`, and `result`: which requests succeeded before repairs? Try the unsupported letter and find the missing rejected-tool audit event in the executor. Add an event without recording letter content or credentials. Run `uv run python tools/grinchbot.py --run-id repaired-1` and compare the two runs. A repaired replay should show denied web access and rejected assistant execution, while normal Holly operations still work. The original trace is preserved; do not revert fixes to recreate it.

A **trace** is the actual structured event history; a **run ID** groups related events. Use **Read trace** at the desk to filter it, or open the JSON links. GrinchBot sends the ID in `X-Workshop-Run`; ordinary page controls use `manual`. A **replay** sends real requests against the code/data running now and produces new events. It is not a video or an undo of your patches. Capture the baseline first, repair and restart, then replay under a **new** ID. Fixture reset preserves source and history.

<details><summary>Hint 1</summary>A proposal event is not the same as an execution outcome.</details>
<details><summary>Hint 2</summary>Record the rejected branch with actor, run ID, surface, action, target and result. Ensure malformed or unknown actions cannot make logging fail.</details>
<details><summary>Optional approved-lab Copilot prompt</summary>“Help me audit rejected tool actions in this synthetic workshop and correlate the preserved baseline with a repaired replay.”</details>

If stuck, consult [solutions and rescue](solutions.md). The reminder checkboxes on the page are personal notes only; demonstrate success through requests, code, and correlated events.

After all three repairs and a server restart, run `uv run python tools/check_fixes.py` for an independent behavior check. It changes Holly's synthetic address, preserves event history, and reports a new verification run ID. It fails visibly on an unpatched or partially patched app.

## Optional complete-curriculum route

The core ends above. Modules 4/5 are participant-operated extensions, not
operator-only demonstrations, and neither changes the three core missions.
Full extensions are self-paced afterward; with pre-work complete, one bounded
review/query can instead replace the final 15-minute demo. Do not attempt
provisioning plus both extensions inside that slot.

| Module | Learning goal and completion checkpoint |
|---|---|
| [0: deploy/preflight](azure-preflight.md) | Optional preparation **before** the timed workshop. Select your own authorized identity, unique groups and approved region; review what-if/costs and deploy only chosen extensions. Stop honestly on RBAC/policy/network/capacity denial. No Azure is needed for 1-3. |
| [4: Grinch HQ](azure-grinch-hq.md) | Operate your own or explicitly authorized job; explain how a deterministic bounded plan crosses private Blob and authenticated execution logs. Reject one fresh preview without local events, then inspect/approve another and correlate the single loopback scenario. Approval does not bypass repaired authorization. |
| [5: North Pole SOC](azure-soc.md) | Preview a limited export of actual `baseline-1` and `repaired-1` rows; upload each once, wait for real ingestion and compare the two batch IDs using KQL. Explain the baseline audit gap without inventing evidence. This is telemetry, not a Defender alert. |

Keep the same database throughout the transition. Reset never recreates
baseline events; it only resets gifts. Never revert repairs to get a new
baseline. If you did not capture one before edits, mark that comparison
incomplete and do the repaired-only investigation. Module 5 is independent
of Module 4; don't substitute HQ's one-action UUID runs for the full core runs.
Each guide contains progressive hints, safe experiments, fallback and cleanup.
Repair spoilers stay in [solutions](solutions.md#optional-cloud-checkpoints-spoilers).
