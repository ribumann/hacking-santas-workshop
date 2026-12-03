# Operation Save Christmas

A two-hour remote, synthetic security workshop for cloud solution architects. Investigate three connected incidents: web authorization, an elf-assistant trust boundary, and structured-event hunting. The simulator is deterministic; it is **not** an AI model and does not demonstrate that a real model will follow an injection. No cloud account, API credential, or Copilot response is needed.

> **Deliberately vulnerable training app.** Use synthetic fixtures only. Run one instance per participant, bound to loopback; never expose it publicly, enter real credentials, or target another service.

## Get started

**Private Codespaces (preferred):** create your own Codespace from this repository. Wait for setup, open a terminal, and run:

```sh
uv sync --locked
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In the Ports view, verify port 8000 is **Private** before opening it in the browser. The dev container requests private visibility, but the actual port setting must be verified; if privacy cannot be verified, stop and use the local fallback. Do not make the port public.

**Local fallback:** install Python 3.12 and [uv](https://docs.astral.sh/uv/getting-started/installation/), then run the same commands in a terminal in the repository. Open `http://127.0.0.1:8000`.

Choose Holly, then follow [the missions](docs/missions.md). For optional pairing, each person keeps a separate private instance and may share their screen; do not share credentials, cookies, Codespace access, or ports. If Codespaces is unavailable, the exercise works locally.

## Run and restore

In a second terminal, preserve an initial trace **before editing**:

```sh
uv run python tools/grinchbot.py --run-id baseline-1
```

GrinchBot accepts only an explicit `http://127.0.0.1:<port>` target, performs a fixed finite set of requests, refuses redirects, and contains no shell, arbitrary URL, or exfiltration capability. The app's reset button restores only the two synthetic orders and preserves all event history and code. Use a new run ID for each replay.

If port 8000 is occupied, start on another loopback port and pass the same target to every tool, for example `uv run python tools/grinchbot.py --target http://127.0.0.1:8001 --run-id baseline-1` and `uv run python tools/check_fixes.py --target http://127.0.0.1:8001`. The in-page controls automatically use the current app origin.

The [spoiler solutions](docs/solutions.md) explain code fixes and checked rescue commands that refuse conflicts rather than overwrite edits. [Facilitator instructions](docs/facilitator.md) include timing, troubleshooting and verification. [North Pole SOC](docs/azure-soc.md) and [Grinch HQ](docs/azure-grinch-hq.md) are optional facilitator-owned Azure extensions, not prerequisites.

## Development

```sh
uv sync --locked
uv run pytest -q
```

Browser verification requires a Playwright Chromium installation (`uv run playwright install chromium`), then `uv run pytest tests/test_browser.py -q`. The exercise has no public leaderboard; personal reminder checkboxes remain in the browser and do not determine success.