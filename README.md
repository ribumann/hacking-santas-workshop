# Operation Save Christmas

Welcome to a two-hour, synthetic security workshop for cloud solution architects. Investigate three connected incidents at the North Pole: a gift-order API, an elf assistant and the evidence they leave behind. You will practice identifying trust boundaries, repairing authorization and comparing a preserved baseline with a repaired replay.

> **Deliberately vulnerable training app.** Use synthetic fixtures only. Run your own instance on loopback; never expose it publicly, enter real credentials or target another service. The assistant is a **deterministic simulator, not an AI model**. No Azure account, model API credential or Copilot response is needed for the core workshop.

## Your route

1. **Start here:** follow the setup below, use **Start as Holly** in the app and preserve a baseline before changing code. A returning browser keeps its previous elf session; if it shows Ivy, use **Return to Holly**.
2. **Explore:** follow the [participant missions](docs/missions.md) in order. Each has graduated hints and an optional lab-scoped Copilot prompt. The app's buttons show responses in the Dispatch desk; its event link opens JSON.
3. **Stuck?** Open hints first, then [spoiler solutions and conflict-safe rescue](docs/solutions.md). After repairing and restarting, follow the mission brief's independent verification.
4. **Debrief:** use the [system diagrams](docs/architecture.md) and [security learning guide](docs/security-learning.md). Discuss [The Time-Capsule Wish List](docs/security-learning.md#the-time-capsule-wish-list) for an informational introduction to post-quantum cryptography. Facilitators use the [runbook](docs/facilitator.md).
5. **Extend, optionally:** each participant can do [Module 0: Azure preparation](docs/azure-preflight.md), [Module 4: Grinch HQ](docs/azure-grinch-hq.md) and [Module 5: North Pole SOC](docs/azure-soc.md). They are hands-on, not operator-only.

Work individually, or pair by screen-sharing while **each person keeps a separate private instance**. Never share credentials, cookies, Codespace access or ports. You need a browser, a terminal, an editor, and basic HTTP/Python familiarity; Copilot is optional. A local installation needs Python 3.12 and [uv](https://docs.astral.sh/uv/getting-started/installation/).

## Two-hour itinerary

| Elapsed time | Activity |
|---|---|
| 0–15 min | Welcome, story, safety and private-instance check |
| 15–25 min | Start the app, choose Holly and preserve the baseline |
| 25–45 min | Mission 1: The Great Gift Swap |
| 45–65 min | Mission 2: Letter from the Grinch |
| 65–85 min | Mission 3: Sleigh Tracks in Snow |
| 85–100 min | Debrief and compare evidence |
| 100–110 min | The Time-Capsule Wish List (discussion only) |
| 110–120 min | Optional Azure discussion/demo and close |

The three missions are exactly **60 minutes of active exploration**; setup, debrief and optional Azure are outside that hour. This is a facilitation plan, not a measured human rehearsal.

## Start your private workshop

**Private Codespaces (preferred):** [Create your own Codespace for this workshop](https://codespaces.new/ribumann/hacking-santas-workshop). Wait for setup, open a terminal and run:

```sh
uv sync --locked
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In the Ports view, verify port 8000 is **Private** before opening it in the browser. The dev container requests private visibility, but the actual port setting must be verified; if privacy cannot be verified, stop and use the local fallback. Do not make the port public.

**Local fallback:** install the prerequisites above, run the same commands from the repository root and open `http://127.0.0.1:8000`. Leave the server running. In another terminal, before editing, record the baseline:

```sh
uv run python tools/grinchbot.py --run-id baseline-1
```

Keep the output and run ID, then start the [missions](docs/missions.md). GrinchBot uses its own Holly session, without changing your browser's signed-in elf. Its default run sends four real requests against Ivy's `gift-2`: read, address change, Grinch letter and unsupported letter. It only accepts an explicit loopback target and refuses redirects. A replay sends those requests against the current code/data and creates new events; it does not undo repairs or play a recording. If you started the server on a different local port, use that port for the baseline and, **after completing the repairs**, the verification, for example:

```sh
uv run python tools/grinchbot.py --target http://127.0.0.1:8001 --run-id baseline-1
uv run python tools/check_fixes.py --target http://127.0.0.1:8001
```

The in-page controls automatically use the current app origin. Use a new run ID for each replay, such as `repaired-1` after repairs. A trace is the actual structured event history, grouped by run ID; use **Read trace** at the Dispatch desk or open the JSON links. Page controls record under `manual`. Restart the server after code edits. Reset restores the two synthetic orders, **not** code, and preserves event history. If you missed the baseline, mark it missing rather than reverting repairs. The browser checkboxes are personal reminders, not proof of success.

## Optional Azure modules

**Any authorized participant can deploy and operate these modules.** The earlier facilitator-only route was a scheduling simplification, not a technical restriction. Azure remains unnecessary for modules 1-3. Choose 4, 5, both or neither; 5 uses the core evidence and does not depend on 4.

Module 0 is optional preparation **before the timed workshop**, only for people choosing 4/5. Full modules 4/5 are additional, self-paced post-session work, not hidden mandatory time or extra activities squeezed into the core hour. Alternatively, with deployment/preflight already complete, replace the final 15-minute Azure demo/discussion with **one** bounded task (one HQ review, or one already-ingested SOC query); do the rest later. Cloud provisioning and first ingestion cannot be promised to fit that slot. If access or capacity fails, continue the unchanged core and its local evidence.

| Module | Where it fits | Inputs and participant experience |
|---|---|---|
| [0: Deploy and preflight](docs/azure-preflight.md) | Optional cloud preparation before the timed workshop. | Select your own identity/subscription, unique dedicated groups and region; review scoped permissions/costs, prepare, preview and deploy only the chosen extensions. No target app is deployed to Azure. |
| [4: Grinch HQ](docs/azure-grinch-hq.md) | After core repairs; learn proposal/execution separation. | Personally deploy or connect with explicit authorization, start a deterministic bounded planner, inspect its exact authenticated log relay, reject once and approve a fresh run against your own loopback app. Verify the local events. Short-lived logs require prompt preview. |
| [5: North Pole SOC](docs/azure-soc.md) | After mission 3; learn evidence projection, ingestion and KQL. | Personally deploy or use an authorized dedicated workspace/DCR, inspect the limited export of actual preserved baseline and repaired events, upload each once and investigate batch-specific outcomes. Account for latency without duplicate uploads. |

Neither extension needs a model. Do not enable Sentinel, Defender paid plans or subscription-wide policy. Each resource owner is responsible for consent, scoped access, actual connectivity, costs and verified cleanup; facilitators help preflight and can offer an optional demonstration when a participant is blocked. Same company-managed subscription type does not imply identical RBAC, regional capacity or network access. Never share credentials or make Storage/the vulnerable target public.

## Development

```sh
uv sync --locked
uv run pytest -q
```

Browser verification requires a Playwright Chromium installation (`uv run playwright install chromium`), then `uv run pytest tests/test_browser.py -q`. There is no public leaderboard.
