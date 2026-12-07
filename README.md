# Operation Save Christmas

Welcome to a two-hour, synthetic security workshop for cloud solution architects and AI engineers. Investigate three connected agentic security incidents at the North Pole: **Poisoned Postbag**, **Borrowed Elf Badge**, and **One Gift, Three Sleighs**. You will practice separating untrusted retrieved content from task authority, enforcing acting-elf identity across tools and APIs, protecting stateful tool execution with idempotency and action-bound approvals, and comparing a preserved baseline trace against a repaired replay.

> **Deliberately vulnerable training simulator.** Use fictional local workshop fixtures only. Run your own instance on loopback; never expose it publicly, enter real credentials, or target external services. The assistant is a **deterministic local simulator, not a live AI model or attacker**, and intentionally weak starter checks are labeled so they are never mistaken for production patterns. Treat Codespaces private ports and loopback binding as deployment constraints to verify, not guarantees of perfect isolation. No Azure account, model API credential, or Copilot subscription is needed for the core workshop.

## Your route

1. **Start here:** follow the setup below, use **Start as Holly** in the app, and preserve a baseline before changing code. A returning browser keeps its previous elf session; if it shows Ivy, use **Return to Holly**.
2. **Explore:** follow the [participant missions](docs/missions.md) in order. Each 20-minute scenario lets you observe the failure, inspect the 7-step workflow timeline and simulated state, apply the defensive repair, rerun, verify, and reset fixtures.
3. **Stuck?** Open hints first, then [spoiler solutions and conflict-safe rescue](docs/solutions.md). After repairing and restarting, run the independent verification script.
4. **Debrief:** review the [7-step architecture and cloud trust boundaries](docs/architecture.md) and [layered control gates in the security learning guide](docs/security-learning.md#layered-agentic-control-gates). Discuss [The Time-Capsule Wish List](docs/security-learning.md#the-time-capsule-wish-list) for an informational introduction to post-quantum cryptography. Facilitators use the [runbook](docs/facilitator.md).
5. **Extend, optionally:** each participant can do [Module 0: Azure preparation](docs/azure-preflight.md), [Module 4: Grinch HQ](docs/azure-grinch-hq.md), and [Module 5: North Pole SOC](docs/azure-soc.md). They are hands-on, not operator-only.

Work individually, or pair by screen-sharing while **each person keeps a separate private instance**. Never share credentials, cookies, Codespace access, or ports. You need a browser, a terminal, an editor, and basic HTTP/Python familiarity; Copilot is optional. A local installation needs Python 3.12 and [uv](https://docs.astral.sh/uv/getting-started/installation/).

## Two-hour itinerary

| Elapsed time | Activity |
|---|---|
| 0–15 min | Welcome, story, safety boundaries, and private-instance check |
| 15–25 min | Start the app, choose Holly, and preserve the baseline |
| 25–45 min | Scenario 1: Poisoned Postbag (retrieved content vs. task permissions) |
| 45–65 min | Scenario 2: Borrowed Elf Badge (acting identity and authorization) |
| 65–85 min | Scenario 3: One Gift, Three Sleighs (idempotency and bound approval) |
| 85–100 min | Debrief and compare baseline vs. repaired evidence |
| 100–110 min | The Time-Capsule Wish List (discussion only) |
| 110–120 min | Optional Azure discussion/demo and close |

The three scenarios are **60 minutes of active exploration** (20 minutes each); setup, debrief, and optional Azure are outside that hour. This is a facilitation plan, not a measured human rehearsal.

## Start your private workshop

**Private Codespaces (preferred):** [Create your own Codespace for this workshop](https://codespaces.new/ribumann/hacking-santas-workshop). Wait for setup, open a terminal, and run:

```sh
uv sync --locked
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In the Ports view, verify port 8000 is **Private** before opening it in the browser. The dev container requests private visibility, but the actual port setting must be verified; if privacy cannot be verified, stop and use the local fallback. Do not make the port public.

**Local fallback:** install the prerequisites above, run the same commands **from the repository root** (`./workshop.sqlite3`, or `WORKSHOP_DB`), and open `http://127.0.0.1:8000`. Leave the server running. In a second terminal at the repository root, capture the baseline before editing code:

```sh
uv run python tools/grinchbot.py --run-id baseline-1
```

Then click **Reset synthetic gifts** in the browser so fixtures and sleigh fuel start clean while `baseline-1` stays preserved in SQLite, and open the [missions](docs/missions.md). GrinchBot uses its own Holly session without changing your browser's signed-in elf. Its default run sends seven fixed loopback requests exercising all three scenarios: cross-owner web read and write (`gift-2`), Poisoned Postbag (`gift-1`), Borrowed Elf Badge (`gift-2`), initial sleigh dispatch with post-commit radio drop (`gift-1`), retry dispatch (`gift-1`), and an unsupported sleigh tool. It defaults to `http://127.0.0.1:8000`, accepts only an explicit `http://127.0.0.1:<port>` target, and refuses redirects. After completing the repairs and restarting the server, click **Reset synthetic gifts** and run:

```sh
uv run python tools/grinchbot.py --run-id repaired-1
uv run python tools/check_fixes.py
```

Pass `--target http://127.0.0.1:<port>` to both scripts only if you chose a local port other than `8000`. The in-page controls use the current app origin; page actions record under `manual`. Stop (`Ctrl+C`) and restart the server after code edits—there is no auto-reload. Top-level **Reset synthetic gifts** restores both gifts, clears sleigh dispatches, refills fuel (`12`), and bumps `reset_generation`; per-scenario resets scope to `gift-1`, `gift-2`, or the sleigh ledger while invalidating pending approvals and keeping code and event history intact. If you missed the baseline, mark it missing rather than reverting repairs. Browser checkboxes are personal reminders, not proof of success.

## Optional Azure modules

**Any authorized participant can deploy and operate these modules.** The earlier facilitator-only route was a scheduling simplification, not a technical restriction. Azure remains unnecessary for Scenarios 1–3. Choose 4, 5, both, or neither; 5 uses the core evidence and does not depend on 4.

Module 0 is optional preparation **before the timed workshop**, only for people choosing 4/5. Full modules 4/5 are additional, self-paced post-session work, not hidden mandatory time or extra activities squeezed into the core hour. Alternatively, with deployment/preflight already complete, replace the final 10-minute Azure demo/discussion (`110–120 min`) with **one** bounded task (one HQ review, or one already-ingested SOC query); do the rest later. Cloud provisioning and first ingestion cannot be promised to fit that slot. If access or capacity fails, continue the unchanged core and its local evidence.

| Module | Where it fits | Inputs and participant experience |
|---|---|---|
| [0: Deploy and preflight](docs/azure-preflight.md) | Optional cloud preparation before the timed workshop. | Select your own identity/subscription, unique dedicated groups and region; review scoped permissions/costs, prepare, preview and deploy only the chosen extensions. No target app is deployed to Azure. |
| [4: Grinch HQ](docs/azure-grinch-hq.md) | After Scenarios 1–3; learn proposal/execution separation. | Personally deploy or connect with explicit authorization, start a deterministic bounded planner, inspect its exact authenticated log relay, reject once and approve a fresh run against your own loopback app. Verify the local events. Short-lived logs require prompt preview. |
| [5: North Pole SOC](docs/azure-soc.md) | After Scenario 3; learn evidence projection, ingestion and KQL. | Personally deploy or use an authorized dedicated workspace/DCR, inspect the limited export of actual preserved baseline and repaired events, upload each once and investigate batch-specific outcomes. Account for latency without duplicate uploads. |

Neither extension needs a model. Do not enable Sentinel, Defender paid plans or subscription-wide policy. Each resource owner is responsible for consent, scoped access, actual connectivity, costs and verified cleanup; facilitators help preflight and can offer an optional demonstration when a participant is blocked. Same company-managed subscription type does not imply identical RBAC, regional capacity or network access. Never share credentials or make Storage/the vulnerable target public.

## Development

```sh
uv sync --locked
uv run pytest -q
```

Browser verification requires a Playwright Chromium installation (`uv run playwright install chromium`), then `uv run pytest tests/test_browser.py -q`. There is no public leaderboard.
