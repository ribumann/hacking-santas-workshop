# Operation Save Christmas

Welcome to a two-hour, synthetic security workshop for cloud solution architects. Investigate three connected incidents at the North Pole: a gift-order API, an elf assistant and the evidence they leave behind. You will practice identifying trust boundaries, repairing authorization and comparing a preserved baseline with a repaired replay.

> **Deliberately vulnerable training app.** Use synthetic fixtures only. Run your own instance on loopback; never expose it publicly, enter real credentials or target another service. The assistant is a **deterministic simulator, not an AI model**. No Azure account, model API credential or Copilot response is needed for the core workshop.

## Your route

1. **Start here:** follow the setup below, choose Holly in the app and preserve a baseline before changing code.
2. **Explore:** follow the [participant missions](docs/missions.md) in order. Each has graduated hints and an optional lab-scoped Copilot prompt. The app's buttons show responses in the Dispatch desk; its event link opens JSON.
3. **Stuck?** Open hints first, then [spoiler solutions and conflict-safe rescue](docs/solutions.md). After repairing and restarting, follow the mission brief's independent verification.
4. **Debrief:** use the [system diagrams](docs/architecture.md) and [security learning guide](docs/security-learning.md). Facilitators use the [runbook](docs/facilitator.md).

Work individually, or pair by screen-sharing while **each person keeps a separate private instance**. Never share credentials, cookies, Codespace access or ports. You need a browser, a terminal, an editor, and basic HTTP/Python familiarity; Copilot is optional. A local installation needs Python 3.12 and [uv](https://docs.astral.sh/uv/getting-started/installation/).

## Two-hour itinerary

| Elapsed time | Activity |
|---|---|
| 0–15 min | Welcome, story, safety and private-instance check |
| 15–25 min | Start the app, choose Holly and preserve the baseline |
| 25–45 min | Mission 1: The Great Gift Swap |
| 45–65 min | Mission 2: Letter from the Grinch |
| 65–85 min | Mission 3: Sleigh Tracks in Snow |
| 85–105 min | Debrief and compare evidence |
| 105–120 min | Optional Azure discussion/demo and close |

The three missions are exactly **60 minutes of active exploration**; setup, debrief and optional Azure are outside that hour. This is a facilitation plan, not a measured human rehearsal.

## Start your private workshop

**Private Codespaces (preferred):** create your own Codespace from this repository. Wait for setup, open a terminal and run:

```sh
uv sync --locked
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In the Ports view, verify port 8000 is **Private** before opening it in the browser. The dev container requests private visibility, but the actual port setting must be verified; if privacy cannot be verified, stop and use the local fallback. Do not make the port public.

**Local fallback:** install the prerequisites above, run the same commands from the repository root and open `http://127.0.0.1:8000`. Leave the server running. In another terminal, before editing, record the baseline:

```sh
uv run python tools/grinchbot.py --run-id baseline-1
```

Keep the output and run ID, then start the [missions](docs/missions.md). GrinchBot sends a fixed, finite set of requests only to an explicit loopback target and refuses redirects. If you started the server on a different local port, use that port for the baseline and, **after completing the repairs**, the verification, for example:

```sh
uv run python tools/grinchbot.py --target http://127.0.0.1:8001 --run-id baseline-1
uv run python tools/check_fixes.py --target http://127.0.0.1:8001
```

The in-page controls automatically use the current app origin. Use a new run ID for each replay. Restart the server after code edits. Reset restores the two synthetic orders, **not** code, and preserves event history. The browser checkboxes are personal reminders, not proof of success.

## Optional Azure modules

These are facilitator-owned extensions, not prerequisites and not part of the 60-minute active route. Prepare them **before** the session and use the final 15 minutes for a demo or discussion; if preparation fails, finish with local evidence instead. They require an explicitly selected Azure public-cloud subscription, tenant and signed-in user, appropriate narrow permissions, new dedicated resources, cost approval and cleanup planning. Follow each guide's identity preflight, exact commands and stop conditions; never bypass a denial.

| Module | Where it fits | Inputs and participant experience |
|---|---|---|
| [North Pole SOC](docs/azure-soc.md) | After mission 3, compare actual baseline and repaired events in Log Analytics using KQL. | Facilitator deploys a dedicated workspace and DCR, verifies ingestion/query access, selects the local SQLite database and non-identifying run IDs, and reviews the limited export. Participants can follow a screen-share. Ingestion or query failure/timeout is not success; use local JSON evidence and follow the guide's retry guidance. |
| [Grinch HQ](docs/azure-grinch-hq.md) | Optional facilitator demo of a bounded cloud proposal and locally approved replay; it does not replace the baseline or missions. | Facilitator prepares the private Blob endpoint, job, registry, scoped identities, a new run ID and a running local app. The job privately reads its plan back and relays it through authenticated logs for the exact execution; the local preview validates it and requires approval. This is not a private laptop-to-Blob connection. A representative tenant was tested without a self-hosted VM, but log access and permissions must be checked in each target environment. Preview promptly in one invocation: the short-lived replica's logs may disappear. Failure, denied permission, invalid/stale plan or missing approval stops execution. |

Neither extension needs a model. Do not enable Sentinel, Defender paid plans or subscription-wide policy for this workshop. Costs, permissions, actual network access, cleanup and cloud deployment remain facilitator responsibilities.

## Development

```sh
uv sync --locked
uv run pytest -q
```

Browser verification requires a Playwright Chromium installation (`uv run playwright install chromium`), then `uv run pytest tests/test_browser.py -q`. There is no public leaderboard.
