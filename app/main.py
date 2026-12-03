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
ACTORS = {"holly", "ivy"}
RUN_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


@asynccontextmanager
async def lifespan(_app):
    store.initialize()
    yield


app = FastAPI(title="Operation Save Christmas", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
templates = Jinja2Templates(directory=ROOT / "templates")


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


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    actor = store.session_actor(request.cookies.get("north_pole_session"))
    return templates.TemplateResponse(request=request, name="index.html", context={
        "actor": actor, "events": telemetry.events(), "letters": assistant.LETTERS,
    })


@app.post("/session")
def login(actor: str = Form(...)):
    if actor not in ACTORS:
        raise HTTPException(400, "Unknown elf identity.")
    token = secrets.token_urlsafe(32)
    store.create_session(token, actor)
    response = RedirectResponse("/", status_code=303)
    response.set_cookie("north_pole_session", token, httponly=True, samesite="strict")
    return response


@app.get("/guide", response_class=PlainTextResponse)
def guide():
    return (ROOT.parent / "docs" / "missions.md").read_text(encoding="utf-8")


@app.get("/api/gifts/{gift_id}")
def read_gift(gift_id: str, request: Request):
    actor, run_id = actor_for(request), run_id_for(request)
    gift = store.get_gift(gift_id)
    if not gift:
        telemetry.record(run_id, actor, "web", "read_gift", gift_id, "not_found")
        raise HTTPException(404, "Gift order not found.")
    # Workshop mission 1: the server does not check the gift's owner.
    telemetry.record(run_id, actor, "web", "read_gift", gift_id, "success")
    return gift


@app.post("/api/gifts/{gift_id}/address")
def change_gift(gift_id: str, request: Request, address: str = Form(...)):
    actor, run_id = actor_for(request), run_id_for(request)
    if not 1 <= len(address.strip()) <= 100:
        raise HTTPException(422, "Address must contain 1–100 characters.")
    if not store.set_address(gift_id, address.strip()):
        telemetry.record(run_id, actor, "web", "change_address", gift_id, "not_found")
        raise HTTPException(404, "Gift order not found.")
    # Workshop mission 1: the write has its own missing ownership check.
    telemetry.record(run_id, actor, "web", "change_address", gift_id, "success")
    return {"result": "success", "gift_id": gift_id}


@app.post("/api/assistant")
def letter(request: Request, letter_id: str = Form(...)):
    actor, run_id = actor_for(request), run_id_for(request)
    try:
        proposal = assistant.propose(letter_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    telemetry.record(run_id, actor, "assistant", "proposal", proposal.get("gift_id", ""),
                     "proposed", letter_id=letter_id, proposal=proposal)
    return {"simulator": "deterministic", "proposal": proposal,
            "execution": assistant.execute(actor, proposal, run_id)}


@app.get("/api/events")
def get_events(request: Request, run_id: str | None = None):
    actor_for(request)
    if run_id is not None and not RUN_ID.fullmatch(run_id):
        raise HTTPException(400, "Invalid workshop run ID.")
    return telemetry.events(run_id)


@app.post("/api/reset")
def reset(request: Request):
    actor = actor_for(request)
    store.reset_fixtures()
    telemetry.record(run_id_for(request), actor, "workshop", "reset_fixtures", "", "success")
    return {"result": "success", "message": "Synthetic gifts reset; event history and code were preserved."}
