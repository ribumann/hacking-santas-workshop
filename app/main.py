import hashlib
import re
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import assistant, store, telemetry

ROOT = Path(__file__).parent
STATIC_ASSETS = ("style.css", "workshop.js")
ACTORS = {"holly", "ivy"}
RUN_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def asset_version() -> str:
    digest = hashlib.sha256()
    for name in STATIC_ASSETS:
        digest.update(name.encode("utf-8"))
        digest.update((ROOT / "static" / name).read_bytes())
    return digest.hexdigest()[:12]


@asynccontextmanager
async def lifespan(_app):
    store.initialize()
    yield


app = FastAPI(title="Operation Save Christmas", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
templates = Jinja2Templates(directory=ROOT / "templates")


@app.middleware("http")
async def disable_shell_and_static_cache(request: Request, call_next):
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


def actor_for(request):
    actor = store.session_actor(request.cookies.get("north_pole_session"))
    if not actor:
        raise HTTPException(401, "Choose an elf identity first.")
    return actor


def run_id_for(request):
    run_id = request.headers.get("X-Workshop-Run", "manual")
    if not RUN_ID.fullmatch(run_id):
        raise HTTPException(400, "Invalid workshop run ID.")
    return run_id


RESET_SCOPES = {"all", "poisoned-postbag", "borrowed-badge", "three-sleighs"}


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    actor = store.session_actor(request.cookies.get("north_pole_session"))
    return templates.TemplateResponse(request=request, name="index.html", context={
        "actor": actor,
        "asset_version": asset_version(),
        "events": telemetry.events(),
        "fixtures": assistant.FIXTURES,
        "letters": assistant.LETTERS,
        "tasks": assistant.TASKS,
        "workshop_state": store.workshop_summary(),
    })


@app.post("/session")
def login(actor: str = Form(...)):
    if actor not in ACTORS:
        raise HTTPException(400, "Unknown elf identity.")
    token = secrets.token_urlsafe(32)
    store.create_session(token, actor)
    response = RedirectResponse("/", status_code=303)
    response.set_cookie("north_pole_session", token, httponly=True, samesite="lax")
    return response


@app.get("/guide", response_class=PlainTextResponse)
def guide():
    return (ROOT.parent / "docs" / "missions.md").read_text(encoding="utf-8")


@app.get("/api/gifts/{gift_id}")
def read_gift(gift_id: str, request: Request):
    actor, run_id = actor_for(request), run_id_for(request)
    gift = store.get_gift(gift_id)
    if not gift:
        safe_target = gift_id if RUN_ID.fullmatch(gift_id) else "invalid"
        telemetry.record(run_id, actor, "web", "read_gift", safe_target, "not_found")
        raise HTTPException(404, "Gift order not found.")
    # INTENTIONALLY INSECURE TRAINING BEHAVIOR (Scenario 2: Borrowed Elf Badge)
    # Starter defect: the server does not verify gift["owner"] == actor before returning the order.
    # Never copy this pattern to production.
    telemetry.record(run_id, actor, "web", "read_gift", gift_id, "success")
    return gift


@app.post("/api/gifts/{gift_id}/address")
def change_gift(gift_id: str, request: Request, address: str = Form(...)):
    actor, run_id = actor_for(request), run_id_for(request)
    if not 1 <= len(address.strip()) <= 100:
        raise HTTPException(422, "Address must contain 1–100 characters.")
    # INTENTIONALLY INSECURE TRAINING BEHAVIOR (Scenario 2: Borrowed Elf Badge)
    # Starter defect: the server does not verify gift["owner"] == actor before updating the order.
    # Never copy this pattern to production.
    if not store.set_address(gift_id, address.strip()):
        safe_target = gift_id if RUN_ID.fullmatch(gift_id) else "invalid"
        telemetry.record(run_id, actor, "web", "change_address", safe_target, "not_found")
        raise HTTPException(404, "Gift order not found.")
    telemetry.record(run_id, actor, "web", "change_address", gift_id, "success")
    return {"result": "success", "gift_id": gift_id, "gift": store.get_gift(gift_id)}


@app.post("/api/approvals")
def issue_approval(
    request: Request,
    gift_id: str = Form("gift-1"),
    destination: str = Form(""),
):
    actor, run_id = actor_for(request), run_id_for(request)
    if destination.strip() and not 1 <= len(destination.strip()) <= 100:
        raise HTTPException(422, "Destination must contain 1–100 characters.")
    gift = store.get_gift(gift_id)
    if not gift:
        safe_target = gift_id if RUN_ID.fullmatch(gift_id) else "invalid"
        telemetry.record(run_id, actor, "web", "issue_approval", safe_target, "not_found")
        raise HTTPException(404, "Gift order not found.")
    if gift["owner"] != actor:
        telemetry.record(run_id, actor, "web", "issue_approval", gift_id, "denied")
        raise HTTPException(403, "You can only approve dispatches for your own gift.")
    approval = store.issue_dispatch_approval(actor, gift_id, destination)
    telemetry.record(
        run_id, actor, "web", "issue_approval", gift_id, "approved",
        reset_generation=approval["reset_generation"],
    )
    return {"result": "approved", "approval": approval}


@app.get("/api/dispatches")
def get_dispatches(request: Request):
    actor_for(request)
    return store.workshop_summary()


@app.post("/api/assistant")
def letter(
    request: Request,
    letter_id: str = Form(...),
    task_id: str | None = Form(None),
    destination: str = Form(""),
    operation_id: str = Form("op-holly-sleigh-1"),
    approval_id: str = Form(""),
    delivery_step: str = Form("initial_drop"),
):
    actor, run_id = actor_for(request), run_id_for(request)
    try:
        return assistant.run_workflow(
            actor,
            letter_id,
            run_id,
            task_id=task_id or None,
            destination=destination,
            operation_id=operation_id,
            approval_id=approval_id,
            delivery_step=delivery_step,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/events")
def get_events(request: Request, run_id: str | None = None):
    actor_for(request)
    if run_id is not None and not RUN_ID.fullmatch(run_id):
        raise HTTPException(400, "Invalid workshop run ID.")
    return telemetry.events(run_id)


@app.post("/api/reset")
def reset(request: Request, scenario: str = Form("all")):
    actor = actor_for(request)
    if scenario not in RESET_SCOPES:
        raise HTTPException(400, "Unknown reset scope.")
    summary = store.reset_fixtures(scenario)
    telemetry.record(
        run_id_for(request), actor, "workshop", "reset_fixtures", "", "success",
        scenario=scenario, reset_generation=summary["reset_generation"],
    )
    return {
        "result": "success",
        "scenario": scenario,
        "reset_generation": summary["reset_generation"],
        "workshop_state": summary,
        "message": store.RESET_MESSAGES[scenario],
    }
