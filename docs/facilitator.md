# Facilitator runbook

## Timing (120 minutes total)

| Minutes | Activity |
|---|---|
| 0–15 | Welcome, story, safety boundaries, private instance check |
| 15–25 | Open app, choose Holly, preserve a baseline GrinchBot trace |
| 25–45 | Mission 1: web authorization |
| 45–65 | Mission 2: assistant executor |
| 65–85 | Mission 3: audit and hunt |
| 85–100 | Group debrief: trust boundaries and baseline versus repaired evidence |
| 100–110 | The Time-Capsule Wish List (discussion only) |
| 110–120 | Optional Azure discussion/demo and close |

This allocates exactly **60 minutes of active exploration**. No mandatory Azure provisioning occurs in that hour. Facilitator demonstrates private Codespace port visibility, or local loopback if not available. Participants operate individual instances; screen-sharing pairs remain separate. Verify all synthetic content and remind participants not to use real credentials, make public ports, or attack other targets.

## Preparation

Before the workshop run `uv sync --locked`, `uv run pytest -q`, and start the app as in the README. Test a browser and ensure private port visibility in an actual Codespace. Choose a unique baseline run ID and verify successful web and assistant events before repairs. Do not ship a fixed workspace as the starting baseline. Exercise the rescue in a disposable copy. Explain the deterministic simulator is not a real model and cannot establish prompt-injection behavior.

## During the missions

Ask participants to show observed requests and outcomes, not a progress checkbox. Offer hints in stages; Copilot is optional and its response may be refused or unavailable. The [approved prompts](missions.md) are scoped to this lab. Do not bypass provider safeguards or put credentials in prompts. If a browser control fails, inspect the response and restart the app; preserve the SQLite database and code. If a fixture is changed, use reset; it preserves event history. If a code edit conflicts with rescue, the script refuses and the participant merges manually.

## Debrief

Compare a successful baseline unauthorized write and assistant action with denied/rejected repaired events using run ID, actor, target and surface. Ask why the web fix alone cannot secure an independent tool executor, why proposals are not execution events, and what is missing if rejections are not logged. Avoid claiming simulator results generalize to a live model.

### The Time-Capsule Wish List

Use the [learning guide](security-learning.md#the-time-capsule-wish-list) for a 10-minute conversation. Present the fictional capture, then ask which data will still be sensitive years from now, which cryptographic component establishes the session key, and whether a securely delivered letter can authorize a gift change. The key distinction: better transport protection addresses confidentiality in transit, not tool authorization. This is a thought experiment: no commands, live cryptographic demonstration, or app changes.

## Access and completion limitations

Codespaces privacy must be checked in a real Codespace. Human pacing, accessibility and facilitation require a live rehearsal; automated tests do not establish that the schedule fits participants. Azure extensions are optional, require explicit resource targets and permissions, incur costs, and are not necessary for the workshop.

The automated technical rehearsal covers a novice-style browser journey and checked rescue path, plus an experienced-style replay and direct request comparison in a disposable copy. It is not a timed human rehearsal or evidence of participant comprehension.

A separate blind AI-simulated pass started from the README and UI without solutions or source inspection. Its first 23 requests exposed friction discovering form encoding and methods; the UI now includes optional manual request references and a participant-brief link. A nine-request follow-up verified ordinary, Grinch and unsupported letters with the documented encoding. This was an HTTP rehearsal, not a human pacing or visual-accessibility review.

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
