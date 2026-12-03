# Facilitator runbook

## Timing (120 minutes total)

| Minutes | Activity |
|---|---|
| 0–15 | Welcome, story, safety boundaries, private instance check |
| 15–25 | Open app, choose Holly, preserve a baseline GrinchBot trace |
| 25–45 | Mission 1: web authorization |
| 45–65 | Mission 2: assistant executor |
| 65–85 | Mission 3: audit and hunt |
| 85–105 | Group debrief: trust boundaries and baseline versus repaired evidence |
| 105–120 | Optional Azure discussion/demo and close |

This allocates exactly **60 minutes of active exploration**. No mandatory Azure provisioning occurs in that hour. Facilitator demonstrates private Codespace port visibility, or local loopback if not available. Participants operate individual instances; screen-sharing pairs remain separate. Verify all synthetic content and remind participants not to use real credentials, make public ports, or attack other targets.

## Preparation

Before the workshop run `uv sync --locked`, `uv run pytest -q`, and start the app as in the README. Test a browser and ensure private port visibility in an actual Codespace. Choose a unique baseline run ID and verify successful web and assistant events before repairs. Do not ship a fixed workspace as the starting baseline. Exercise the rescue in a disposable copy. Explain the deterministic simulator is not a real model and cannot establish prompt-injection behavior.

## During the missions

Ask participants to show observed requests and outcomes, not a progress checkbox. Offer hints in stages; Copilot is optional and its response may be refused or unavailable. The [approved prompts](missions.md) are scoped to this lab. Do not bypass provider safeguards or put credentials in prompts. If a browser control fails, inspect the response and restart the app; preserve the SQLite database and code. If a fixture is changed, use reset; it preserves event history. If a code edit conflicts with rescue, the script refuses and the participant merges manually.

## Debrief

Compare a successful baseline unauthorized write and assistant action with denied/rejected repaired events using run ID, actor, target and surface. Ask why the web fix alone cannot secure an independent tool executor, why proposals are not execution events, and what is missing if rejections are not logged. Avoid claiming simulator results generalize to a live model.

## Access and completion limitations

Codespaces privacy must be checked in a real Codespace. Human pacing, accessibility and facilitation require a live rehearsal; automated tests do not establish that the schedule fits participants. Azure extensions are optional, require explicit resource targets and permissions, incur costs, and are not necessary for the workshop.

The automated technical rehearsal covers a novice-style browser journey and checked rescue path, plus an experienced-style replay and direct request comparison in a disposable copy. It is not a timed human rehearsal or evidence of participant comprehension.

A separate blind AI-simulated pass started from the README and UI without solutions or source inspection. Its first 23 requests exposed friction discovering form encoding and methods; the UI now includes optional manual request references and a participant-brief link. A nine-request follow-up verified ordinary, Grinch and unsupported letters with the documented encoding. This was an HTTP rehearsal, not a human pacing or visual-accessibility review.

For company-managed subscriptions with Storage public access disabled by policy, use the [private Azure HQ automation](azure-grinch-hq.md), not a public-access exception. A live run in the same subscription type verified private Blob readback and an authenticated log preview with scripted local approval. This is representative of the policy profile, but each facilitator must still preflight their identity/RBAC, regional capacity and authenticated job-log access. Keep Azure setup outside the participants' exploration hour.
