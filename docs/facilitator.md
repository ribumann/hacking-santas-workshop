# Facilitator runbook

## Timing (120 minutes total)

| Minutes | Activity |
|---|---|
| 0–15 | Welcome, story, safety boundaries, private instance check |
| 15–25 | Open app, choose Holly, preserve a baseline GrinchBot trace |
| 25–45 | Scenario 1: Poisoned Postbag (retrieved content vs. task tool permissions) |
| 45–65 | Scenario 2: Borrowed Elf Badge (acting identity and object authorization) |
| 65–85 | Scenario 3: One Gift, Three Sleighs (idempotency and action-bound approval) |
| 85–100 | Group debrief: agentic trust boundaries and baseline vs. repaired evidence |
| 100–110 | The Time-Capsule Wish List (discussion only) |
| 110–120 | Optional Azure discussion/demo and close |

This allocates **60 minutes of active exploration** (three 20-minute scenarios). No mandatory Azure provisioning occurs in that hour. Demonstrate verifying Codespaces private port visibility—or local `127.0.0.1` loopback—before opening the app. Treat Codespaces port privacy and loopback binding as operational deployment constraints, **not** guarantees of perfect isolation. Participants operate separate instances; never share sessions, cookies, credentials, or ports, and remind everyone that starter weaknesses are labeled training defects, never production patterns.

## Preparation

Before the workshop run `uv sync --locked`, `uv run pytest -q`, and start the app as in the README. Verify private port visibility in an actual Codespace. Run `uv run python tools/grinchbot.py --run-id baseline-1` followed by a fixture reset (`POST /api/reset` or UI button) to confirm baseline capture preserves events while restoring starting state. Exercise `tools/rescue.py` (`postbag`, `badge`, `sleighs`) and `tools/check_fixes.py` in a disposable copy. Emphasize up front that the workshop uses a deterministic local simulator and predefined fictional fixtures—no live LLM, external target, or offensive payload generator is involved.

## During the scenarios

Ask participants to walk through the 7-step timeline at the Dispatch desk and show concrete state/trace evidence rather than checkboxes:
- **Scenario 1 (Poisoned Postbag):** Highlight why ownership checks pass (`holly` owns `gift-1`), so `authorize_task_tool(task_id, action)` must return a boolean enforcing `task["allowed_tools"]`. *Observe prompt:* “Watch who clicks **Inspect Holly's gift-1** and realizes `99 Candy Cane Detour` landed on Holly's own record during a read-only task.”
- **Scenario 2 (Borrowed Elf Badge):** Have participants test both `badge_borrowed_ivy` (`acting_as: "ivy"`) and direct `/api/gifts/gift-2` HTTP routes so server-held `actor` is checked on every surface. *Observe prompt:* “Watch whether teams patch `authorize_gift_actor` first and forget the two `/api/gifts/{gift_id}` web routes.”
- **Scenario 3 (One Gift, Three Sleighs):** Have participants inspect `/api/dispatches` after Attempt 1 (`ack_lost`) and Retry (`dispatch_count: 2` before repair vs. `replayed` original receipt with `dispatch_count: 1` after repair). Point to `transaction()`, `find_idempotent_dispatch()`, and `consume_bound_approval()` in `app/store.py`, and note self-service UI approval models parameter binding rather than multi-user separation of duties. *Observe prompt:* “Watch whether anyone consumes the single-use approval *before* checking `find_idempotent_dispatch`, causing retries to fail with `approval_already_used`.”

Offer progressive hints (`Diagnose -> Target function -> Contract`); Copilot is optional, and `tools/rescue.py <postbag|badge|sleighs>` provides a conflict-safe escape hatch at minute 16 without overwriting custom edits. Remind everyone to `Ctrl+C` + restart after edits and click **Reset synthetic gifts** before running `check_fixes.py`.

## Debrief

**60-second state-check opener:** Ask everyone to run or pull up their `GrinchBot` summary line for `baseline-1` vs. `repaired-1` (`gift-1 address | gift-2 write | sleigh dispatches for run`) and verify `check_fixes.py` passed after a clean reset. Then compare traces by `run_id`, `actor`, `surface`, `action`, `target`, and `result`:
1. Why did `postbag_poisoned` succeed on `gift-1` even if every gift route checked `gift.owner == actor`?
2. Why must tool executors ignore identity claims (`acting_as`) inside proposals and enforce authorization independently of HTTP controllers?
3. Why must `find_idempotent_dispatch` run *before* consuming a new approval on retry after a post-commit network drop, and what happens if an approval token is not bound to `destination` and `reset_generation`?

Avoid claiming deterministic simulator outcomes prove how a live LLM behaves under prompt injection; the lesson is architectural enforcement outside untrusted data and model output.

### The Time-Capsule Wish List

Use the [learning guide](security-learning.md#the-time-capsule-wish-list) for a 10-minute conversation. Present the fictional harvest-now-decrypt-later capture, then ask which data stays sensitive for a decade, which TLS step negotiates confidentiality, and whether an encrypted letter can authorize `change_address`. If asked how post-quantum security works, highlight three crisp points: classical RSA/ECDH/ECDSA rely on hidden periodic group structure broken by Shor's algorithm, whereas NIST's PQC families—lattices (`ML-KEM`, `ML-DSA`, with no known efficient classical or quantum shortcut), stateless hashes (`SLH-DSA`), and code-based `HQC` (selected in March 2025 for ongoing standardization)—run on **ordinary classical silicon**, where hybrid key agreement (`X25519MLKEM768`, [RFC 10024](https://www.rfc-editor.org/info/rfc10024)) is distinct from peer authentication (certificates/signatures) and `AES-256` bulk encryption, and constant-time side-channel care still applies (unlike optical QKD, which needs dedicated photon links plus an authenticated classical channel and carries **NSA and UK NCSC** cautions for general networks); meanwhile AI adds bounded crypto-agility considerations via sparse-secret LWE research (`SALSA`), side-channel analysis on evaluated targets, and offline QEC decoding (`AlphaQubit`). Keep Scenario 1 central: stronger transport protects confidentiality in transit, never tool authorization. This is a thought experiment: no commands or app changes.

### Optional Azure bridge (`110–120 min`)

Whether closing with a 10-minute architectural walkthrough ([layered control gates](security-learning.md#layered-agentic-control-gates)) or running **one** preflighted checkpoint, connect the three local repairs to the cloud boundaries in two or three crisp points:

- **Cloud plan preview ≠ local execution authority ([Module 4](azure-grinch-hq.md)):** A no-ingress Azure Container Apps job writes a deterministic v2 plan (`web-read`, `web-write`, `postbag-poison`, `badge-assistant`, or `sleigh-dispatch`) to private Blob and relays it via execution logs, but typing `approve <uuid>` in `preview.py` only lets local GrinchBot send one loopback request. Scenarios 1–2 still reject/deny unauthorized writes and `gift-2` access, and Scenario 3 still rejects `sleigh-dispatch` (`approval_missing`) because CLI preview approval is not an in-app parameter-bound `approval_id`.
- **Privacy-filtered telemetry ≠ automatic detection ([Module 5](azure-soc.md)):** `infra/soc/soc.py` exports only allowlisted event columns (`TimeGenerated`, `BatchId`, `RunId`, `Actor`, `Surface`, `Action`, `Target`, `Result`) through a direct DCR—stripping `details`, letters, addresses, and tokens—so `hunt.kql` can diff the 12-row `baseline-1` and `repaired-1` batches without leaking payload data or pretending ingestion equals a Sentinel/Defender alert.
- **No hidden live-provisioning dependency:** Full Azure deployment and first-table ingestion latency belong in optional [Module 0](azure-preflight.md) pre-work or self-paced follow-up, so the 60-minute core workshop remains local and deterministic.

## Access and completion limitations

Codespaces privacy must be checked in a real Codespace. Human pacing, accessibility and facilitation require a live rehearsal; automated tests do not establish that the schedule fits participants. Azure extensions are optional, require explicit resource targets and permissions, incur costs, and are not necessary for the workshop.

The automated technical rehearsal covers a novice-style browser journey across all three scenarios and the conflict-safe rescue path, plus an experienced-style GrinchBot replay and direct request comparison in a disposable copy. It is not a timed human rehearsal or evidence of participant comprehension.

The UI includes explicit manual request references and a plain-text participant-brief link (`/guide`) so participants using HTTP clients or browser DevTools can inspect exact form-urlencoded fields without guesswork.

For company-managed subscriptions with Storage public access disabled by policy, use the [private Azure HQ automation](azure-grinch-hq.md), not a public-access exception. A live run in the same subscription type verified private Blob readback and an authenticated log preview with scripted local approval. This is representative of the policy profile, but each facilitator must still preflight their identity/RBAC, regional capacity and authenticated job-log access. Keep Azure setup outside the participants' exploration hour.

## Complete curriculum: optional participant modules

Modules 4/5 are **not facilitator-only**. The earlier demonstration route was
a scheduling choice. Invite each participant to choose either, both or neither
and complete [Module 0 pre-work](azure-preflight.md) before the timed workshop.
The original two-hour agenda above and 60-minute core remain honest: full cloud
modules are self-paced afterward. Alternatively use the final 10-minute
slot for **one** ready HQ preview or already-ingested KQL query and close.
Do not require extra unexplained mandatory time or promise Azure latency fits.

For participants with their own authorized deployment rights, use new dedicated
groups per person/extension; scripts derive unique names, so same-subscription
deployments need not serialize. Check quotas, policy, regional capacity, company
network and per-user RBAC beforehand. Same subscription type is representative,
not universal permission. Each person logs in separately, consents to costs and
exports, and is responsible for their own cleanup.

If a participant cannot create groups/assign roles, an explicitly authorized
owner can prepare dedicated resources under the owner's own identity and grant
only operational scopes. Record ownership, allowed users and cleanup duty.
Never share credentials or make private app/Storage public. Serialize users
of the same HQ job; its RUN_ID update is mutable. Prefer dedicated jobs/groups.
SOC batches/run IDs distinguish authorized users' synthetic exports; avoid
unfiltered cross-participant queries. Additional shared-user grants require
owner review before guarded cleanup.

Before cloud work, verify everyone preserved a real baseline and completed
repairs/restarted without deleting the database. Do not revert code to recreate
baseline evidence. HQ's UUID runs are additional single-scenario evidence,
not replacements for the full baseline/repaired core traces.

Ask Module 4 participants to show rejection with no UUID events, then approval
of a fresh exact bounded proposal and the repaired app's actual outcome.
Ask Module 5 participants to show the limited local export, the two real batch
IDs and a KQL conclusion, accounting for latency without duplicate uploads.
The planner is not an LLM and the SOC table is not actual Defender alerts.
Provide hints before [spoilers](solutions.md#optional-cloud-checkpoints-spoilers).
If cloud fails, use local JSON and mark the cloud checkpoint incomplete;
screen-share observation is not personal hands-on completion.

At close, confirm owned-group deletion is actually complete, not only accepted,
and record any retained/partially deleted resources and possible charges. HQ's
platform-managed infrastructure group needs observation, not direct deletion.
Post-session experiments require explicit ownership/cost acceptance.
AI-simulated and automated evidence do not replace genuine timed human UAT,
real Codespaces privacy verification, accessibility or comprehension review.
