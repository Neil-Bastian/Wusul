"""Routes only. Start with: .venv\\Scripts\\python.exe -m uvicorn app:app"""
import logging
import os
import secrets
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from dotenv import load_dotenv
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import agent
import auth
import db
import media
import tools

load_dotenv(Path(__file__).parent / ".env")
@asynccontextmanager
async def starting(_):
    if os.environ.get("PREPARE_VOICE") != "0":  # switched off in tests
        threading.Thread(target=media.prepare_voice, daemon=True).start()
    yield


app = FastAPI(title="Wusul prototype", lifespan=starting, docs_url=None, redoc_url=None, openapi_url=None)

# Windows logs a scary but harmless traceback each time a browser tab drops its connection.
logging.getLogger("asyncio").addFilter(
    lambda record: not (record.exc_info and isinstance(record.exc_info[1], ConnectionResetError)))

MAX_AUDIO = 10 * 1024 * 1024
MAX_IMAGE = 3_500_000  # under Claude's 5 MB limit once base64 encoded
AT_DESK = {}  # when a practice guest last looked at the clinic desk
AUTO = {"delay": 2.0, "patience": 40}  # seconds before the automatic clinic answers, in Practice mode only
TIME = r"^([01]\d|2[0-3]):[0-5]\d$"


class NewCase(BaseModel):
    consent: bool
    language: Literal["hi", "ur", "en"]
    name: str = Field(min_length=1, max_length=60)
    shift_start: str | None = Field(None, pattern=TIME)
    shift_end: str | None = Field(None, pattern=TIME)


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class Speech(BaseModel):
    text: str = Field(min_length=1, max_length=600)


class OfferChoice(BaseModel):
    offer_id: int


class ClinicAnswer(BaseModel):
    reply: Literal["accept", "time_gone", "plan_not_accepted"]


class Switch(BaseModel):
    on: bool


class SignIn(BaseModel):
    role: Literal["worker", "clinic", "employer", "admin"]
    username: str = Field("", max_length=30)
    secret: str = Field(min_length=1, max_length=200)


class Join(BaseModel):
    role: Literal["worker", "clinic", "employer"]
    username: str = Field(max_length=30)
    secret: str = Field(max_length=200)
    name: str = Field("", max_length=60)
    invite: str = Field("", max_length=30)


class SignOut(BaseModel):
    role: Literal["worker", "clinic", "employer", "admin"]


class Invite(BaseModel):
    role: Literal["clinic", "employer"]
    clinic_id: str | None = Field(None, max_length=12)


class NewClinic(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    area: str = Field(min_length=2, max_length=40)
    networks: list[Annotated[str, Field(min_length=2, max_length=40)]] = Field(min_length=1, max_length=10)
    copay: int = Field(ge=0, le=1000)
    fare: int = Field(ge=0, le=500)
    travel_min: int = Field(ge=1, le=240)
    languages: list[Literal["en", "hi", "ur"]] = Field(min_length=1)
    services: list[Literal["general", "dental"]] = Field(min_length=1)
    times: list[Annotated[str, Field(pattern=TIME)]] = Field(min_length=1, max_length=20)


@app.exception_handler(auth.AuthError)
def auth_stopped(request, error):
    return JSONResponse({"detail": error.code}, status_code=error.status)


@app.exception_handler(Exception)
def went_wrong(request, error):
    """Never a technical page. The kind of error is logged, but not its text, which could quote a worker."""
    logging.getLogger("wusul").error("%s at %s", type(error).__name__, request.scope.get("route") and request.scope["route"].path)
    return JSONResponse({"detail": "problem"}, status_code=500)


@app.exception_handler(tools.ToolError)
def rule_stopped(request, error):
    return JSONResponse({"detail": str(error)}, status_code=409)


def signed_in(request, role):
    return auth.who(request.cookies.get(f"wusul_{role}"), role)


def need(role):
    """Only this role may pass. In Practice, a guest worker may also open the clinic and employer pages."""
    def check(request: Request):
        me = signed_in(request, role)
        if not me and role in ("clinic", "employer"):
            worker = signed_in(request, "worker")
            me = worker if worker and worker["guest"] else None
        if me:
            return me
        others = any(signed_in(request, r) for r in auth.ROLES if r != role)
        raise HTTPException(403 if others else 401, "not_allowed" if others else "sign_in")
    return Depends(check)


Worker, Clinic, Employer, Admin = (Annotated[dict, need(role)] for role in ("worker", "clinic", "employer", "admin"))


def find(token, me):
    """The worker's own case. Someone else's case looks exactly like no case."""
    case = db.find_case(token)
    if not case or case["account_id"] != me["id"]:
        raise HTTPException(404, "No such case")
    return case


def limit(me, what, most):
    """A polite daily stop, so one login or one busy day cannot run up the bill."""
    if db.used_today("ai") >= int(os.environ.get("DAILY_AI_CALLS") or 1500) or db.used_today(what, me["id"]) >= most:
        raise HTTPException(429, "limit")
    db.count_use(what, me["id"])


STOPS = (("Clinics said no", "clinics_no"), ("No covered", "none_left"), ("Has a referral", "has_letter"), ("Safety check failed", "unchecked"))


def stop_code(reason):
    """Why Wusul stopped, so the worker is told the true reason."""
    return next((code for start, code in STOPS if str(reason).startswith(start)), "other")


MOST_CORRECTIONS = 2  # after that, only "I am safe now" is left


def why_stopped(case):
    """What the red screen explains. Words about self harm are never repeated back, and that stop cannot be talked away."""
    stop = case["stop"]
    if not stop:
        return None
    private = stop["sign"] == "self_harm"
    return {"sign": stop["sign"], "by": stop["by"], "text": None if private else stop["text"], "question": None if private else stop["question"],
            "can_correct": not private and case["corrected"] < MOST_CORRECTIONS}


def state(case_id):
    found = db.snapshot(case_id)
    if not found:
        raise HTTPException(404, "No such case")
    case, messages, offers, activity = found
    offer = lambda offer_id: next((o for o in offers if o["id"] == offer_id), None)
    requested = [o for o in offers if o["status"] == "requested"]
    return {
        **{k: case[k] for k in ("language", "name", "status", "escalated", "shift_start", "shift_end",
                                "card_pending", "rx_pending", "visit_pack", "leave_request", "med_schedule")},
        "card": {k: case[k] for k in ("plan_name", "network", "copay", "expiry")} if case["network"] else None,
        "messages": [{"id": m["id"], "from": m["role"], "text": m["content"]}
                     for m in messages if m["role"] in ("worker", "wusul")],
        "refusals": case["refusals"],
        # True only when the safety check itself saw danger; other stops go to a person without the red screen.
        "emergency": bool(case["escalated"] and str(case["escalation_reason"]).startswith(("Emergency words", "Safety check: danger"))),
        "stopped": stop_code(case["escalation_reason"]) if case["escalated"] else None,
        "stop": why_stopped(case) if case["escalated"] else None,
        "question": case["followup"]["question"] if case["followup"] else None,
        "gp_first": case["gp_first"], "no_clinics": case["no_clinics"],
        "options": [o for o in offers[-3:] if o["status"] in ("found", "shown", "approved", "requested", "accepted")],
        "offer": requested[0] if requested else offer(case["shown_offer_id"]),
        "booked": offer(case["booked_offer_id"]),
        "activity": activity,
        "trace": db.list_trace(case_id),
        "reminders": tools.reminders(case),
        "now": db.now().isoformat(timespec="seconds"),  # UAE time, so the page never uses its own clock
    }


def auto_clinic(case_id):
    """Practice only, for this worker's own requests: refuse the first request of a case, accept the next."""
    case = db.get_case(case_id)
    if not auth.practice() or not case or not db.auto_on(case["account_id"]) or not db.list_offers(case_id, "requested"):
        return
    time.sleep(AUTO["delay"])
    for _ in range(AUTO["patience"]):  # someone is looking at the clinic desk, so let them answer first
        if time.time() - AT_DESK.get(case["account_id"], 0) > 5 or not db.list_offers(case_id, "requested"):
            break
        time.sleep(1)
    for offer in db.list_offers(case_id, "requested"):
        case = db.get_case(case_id)
        try:
            agent.clinic_reply(offer["id"], "time_gone" if case and case["requests"] <= 1 else "accept")
        except (tools.ToolError, KeyError):
            pass  # someone at the desk answered first, or the worker deleted the case


@app.get("/config")
def config():
    demo = agent.demo_mode()
    return {"ai": "demo" if demo else agent.provider(), "model": None if demo else agent.model(), "used_up": agent.used_up(),
            "voice": media.listener(), "photos": media.reader(), "speaks": bool(media.groq_key())}


# Accounts

def enter(request, role, token):
    response = JSONResponse({"ok": True})
    secure = request.url.scheme == "https" or os.environ.get("SECURE_COOKIES") == "1"
    response.set_cookie(f"wusul_{role}", token, max_age=auth.STAY[role] * 3600, httponly=True, samesite="lax", secure=secure)
    return response


def address(request):
    return request.client.host if request.client else "unknown"


@app.get("/me")
def me_now(request: Request, role: Literal["worker", "clinic", "employer", "admin"] = "worker"):
    """Who is signed in on this page, and a worker's newest case."""
    me = signed_in(request, role)
    if not me and role in ("clinic", "employer"):
        worker = signed_in(request, "worker")
        me = worker if worker and worker["guest"] else None
    out = {"practice": auth.practice(), "role": role if me else None}
    if me:
        cases = db.cases_of(me["id"]) if me["role"] == "worker" else []
        out |= {"guest": bool(me["guest"]), "auto": bool(me["auto"]), "name": me["name"], "username": "" if me["guest"] else me["username"],
                "case": db.get_case(cases[0])["token"] if cases else None}
    return out


@app.post("/sign-in")
def sign_in(body: SignIn, request: Request):
    auth.slow_down("sign_in", address(request), 40)
    return enter(request, body.role, auth.sign_in(body.role, body.username, body.secret))


@app.post("/join")
def join(body: Join, request: Request):
    auth.slow_down("join", address(request), 30)
    return enter(request, body.role, auth.join(body.role, body.username, body.secret, body.name, body.invite))


@app.post("/guest")
def guest(request: Request):
    if signed_in(request, "worker"):
        return {"ok": True}
    auth.slow_down("guest", address(request), 60, minutes=60)
    return enter(request, "worker", auth.guest())


@app.post("/sign-out")
def sign_out(body: SignOut, request: Request):
    auth.sign_out(request.cookies.get(f"wusul_{body.role}"))
    response = JSONResponse({"ok": True})
    response.delete_cookie(f"wusul_{body.role}")
    return response


@app.delete("/me")
def delete_me(me: Worker):
    """Delete my data: the account and everything that belongs to it."""
    for case_id in db.cases_of(me["id"]):
        with agent.run_lock(case_id):
            db.delete_case(case_id)
    auth.remove(me["id"])
    response = JSONResponse({"deleted": True})
    response.delete_cookie("wusul_worker")
    return response


# A worker's own cases

@app.post("/cases")
def create_case(body: NewCase, me: Worker):
    if not body.consent:
        raise HTTPException(400, "Consent is needed to start")
    limit(me, "case", 20)
    token = secrets.token_urlsafe(16)
    case = db.create_case(token=token, account_id=me["id"], **{**body.model_dump(), "name": body.name.strip()})
    return {"token": token, "state": state(case["id"])}


@app.get("/cases/{token}")
def get_case(token: str, me: Worker):
    case = find(token, me)
    if case["status"] == "booked" and not (case["visit_pack"] and case["leave_request"]):
        agent.finish_booking(case["id"])
    return state(case["id"])


@app.delete("/cases/{token}")
def delete_case(token: str, me: Worker):
    case_id = find(token, me)["id"]
    with agent.run_lock(case_id):
        db.delete_case(case_id)
    return {"deleted": True}


@app.post("/cases/{token}/message")
def message(token: str, me: Worker, body: Message, tasks: BackgroundTasks):
    case_id = find(token, me)["id"]
    if not body.text.strip():
        raise HTTPException(422, "Empty message")
    if not tools.check_danger(body.text):  # an emergency is always answered, limit or not
        limit(me, "message", int(os.environ.get("MESSAGES_PER_DAY") or 60))
    agent.handle_message(case_id, body.text.strip())
    tasks.add_task(auto_clinic, case_id)
    return state(case_id)


@app.post("/cases/{token}/correct")
def correct(token: str, me: Worker, body: Message, tasks: BackgroundTasks):
    """"You misunderstood me": a new case with the same details. The stopped case stays with a person."""
    old = find(token, me)
    if not old["escalated"] or not old["stop"] or not why_stopped(old)["can_correct"]:
        raise HTTPException(409, "This stop cannot be corrected")
    if not body.text.strip():
        raise HTTPException(422, "Empty message")
    if not tools.check_danger(body.text):
        limit(me, "message", int(os.environ.get("MESSAGES_PER_DAY") or 60))
    keep = ("consent", "language", "name", "shift_start", "shift_end", "plan_name", "network", "copay", "expiry", "visit_kind")
    token = secrets.token_urlsafe(16)
    case = db.create_case(token=token, account_id=me["id"], corrected=old["corrected"] + 1, **{k: old[k] for k in keep})
    agent.correct_stop(old["id"], case["id"], body.text.strip())
    tasks.add_task(auto_clinic, case["id"])
    return {"token": token, "state": state(case["id"])}


@app.post("/cases/{token}/approve")
def approve(token: str, me: Worker, body: OfferChoice, tasks: BackgroundTasks):
    case_id = find(token, me)["id"]
    agent.approve(case_id, body.offer_id)
    tasks.add_task(auto_clinic, case_id)
    return state(case_id)


@app.post("/cases/{token}/decline")
def decline(token: str, me: Worker, body: OfferChoice):
    case_id = find(token, me)["id"]
    agent.decline(case_id, body.offer_id)
    return state(case_id)


@app.post("/cases/{token}/choose")
def choose(token: str, me: Worker, body: OfferChoice):
    """The worker looks at another of the offers already found. It still needs a yes."""
    case_id = find(token, me)["id"]
    with agent.run_lock(case_id):
        offer = tools.make_offer(case_id, body.offer_id)
        db.log_activity(case_id, "make_offer", f"worker chose: {offer['clinic']} {offer['slot'].replace('T', ' ')}")
    return state(case_id)


@app.post("/cases/{token}/referral")
def referral(token: str, me: Worker):
    case_id = find(token, me)["id"]
    agent.has_referral(case_id)
    return state(case_id)


async def read_photo(reader, image, media_type, sample):
    """(result, scripted). Without a working AI only the invented sample in Practice gets a scripted answer, never a real photo."""
    sample = sample and auth.practice()
    if media.reader():
        try:
            return await run_in_threadpool(reader, image, media_type), False
        except media.CannotRead:
            pass
    if not sample:
        raise HTTPException(503, "no_photos")
    return await run_in_threadpool(reader, image, media_type, True), True


async def upload(request, allowed, most):
    """The raw request body, kept in memory only."""
    media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if media_type not in allowed:
        raise HTTPException(415, "This file type is not supported")
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > most:
            raise HTTPException(413, "The file is too big")
    if not data:
        raise HTTPException(400, "The file is empty")
    return bytes(data), media_type


@app.post("/cases/{token}/transcribe")
async def transcribe(token: str, me: Worker, request: Request):
    """Text for the worker to check and then send to /message. Nothing is sent to the agent here."""
    case = find(token, me)
    if media.listener() == "browser":
        return {"text": "", "use_browser": True}
    limit(me, "voice", 60)
    audio, media_type = await upload(request, media.AUDIO_TYPES, MAX_AUDIO)
    text = await run_in_threadpool(media.transcribe, audio, media_type, case["language"])
    if text is None:
        return {"text": "", "use_browser": True, "error": "Voice to text failed. Please type your message."}
    return {"text": text, "use_browser": False}


@app.post("/speak")
def speak(body: Speech, request: Request):
    """English in one voice. The app's own sentences are saved after the first time, so they need no sign in and no new request."""
    fixed = media.is_fixed(body.text)
    if fixed:
        auth.slow_down("speech", address(request), 300)
    else:
        me = signed_in(request, "worker")
        if not me:
            raise HTTPException(401, "sign_in")
        limit(me, "speech", 60)
    sound = media.speak(body.text, keep=fixed)
    if not sound:
        raise HTTPException(503, "no_speech")
    return Response(sound, media_type="audio/wav")


@app.post("/cases/{token}/card")
async def card_photo(token: str, me: Worker, request: Request, sample: bool = False):
    case = find(token, me)
    image, media_type = await upload(request, media.IMAGE_TYPES, MAX_IMAGE)
    limit(me, "photo", 30)
    begun = time.monotonic()
    card, scripted = await read_photo(media.read_card, image, media_type, sample)
    find(token, me)  # deleted while the photo was being read
    problem = card["problem"]
    db.trace(case["id"], "ai", "read", what="card", problem=problem, text="" if problem else f"{card['plan_name']}, {card['network']}", seconds=round(time.monotonic() - begun, 1))
    db.update_case(case["id"], card_pending=None if problem else card)
    key = {"unreadable": "unreadable_card", "unknown_network": "unknown_practice" if auth.practice() else problem}.get(problem, problem)
    return {"card": card, "message": agent.text_for(case, key) if problem else None, "sample": scripted}


@app.post("/cases/{token}/card/confirm")
def card_confirm(token: str, me: Worker, tasks: BackgroundTasks):
    case_id = find(token, me)["id"]
    with agent.run_lock(case_id):
        card = db.get_case(case_id)["card_pending"]
        if not card:
            raise HTTPException(409, "There is no card to confirm")
        db.update_case(case_id, card_pending=None, **{k: card[k] for k in ("plan_name", "network", "copay", "expiry")})
        agent.card_confirmed(case_id)
    return state(case_id)


@app.post("/cases/{token}/prescription")
async def prescription_photo(token: str, me: Worker, request: Request, sample: bool = False):
    case = find(token, me)
    image, media_type = await upload(request, media.IMAGE_TYPES, MAX_IMAGE)
    limit(me, "photo", 30)
    begun = time.monotonic()
    rx, scripted = await read_photo(media.read_prescription, image, media_type, sample)
    find(token, me)  # deleted while the photo was being read
    db.trace(case["id"], "ai", "read", what="rx", problem="unreadable" if rx["unreadable"] else None, text=", ".join(m["name"] for m in rx["medicines"]), seconds=round(time.monotonic() - begun, 1))
    db.update_case(case["id"], rx_pending=None if rx["unreadable"] else rx)
    message = agent.text_for(case, "unreadable_rx") if rx["unreadable"] else None
    return {"prescription": rx, "message": message, "sample": scripted}


@app.post("/cases/{token}/prescription/confirm")
def prescription_confirm(token: str, me: Worker):
    case_id = find(token, me)["id"]
    with agent.run_lock(case_id):
        rx = db.get_case(case_id)["rx_pending"]
        if not rx:
            raise HTTPException(409, "There is no prescription to confirm")
        db.update_case(case_id, rx=rx, rx_pending=None, med_schedule=None)
        agent.prescription_confirmed(case_id)
    return state(case_id)


@app.post("/cases/{token}/complete")
def complete(token: str, me: Worker):
    case = find(token, me)
    with agent.run_lock(case["id"]):
        tools.complete_visit(case["id"], count=not me["guest"])
        agent.show(case["id"], agent.text_for(case, "completed"))
    return state(case["id"])


# The clinic desk

def may_answer(me, offer, case):
    """A practice guest answers only their own requests. A clinic answers only requests sent to it."""
    if me["role"] == "worker":
        return case["account_id"] == me["id"]
    if db.is_guest(case["account_id"]):
        return False
    return me["clinic_id"] == offer["clinic_id"] or (me["clinic_id"] is None and auth.practice())


@app.get("/clinic/requests")
def clinic_requests(me: Clinic):
    """Only what a clinic needs: no messages and no symptom."""
    if me["role"] == "worker":
        AT_DESK[me["id"]] = time.time()
    requests = []
    for o in db.list_offers(status="requested"):
        case = db.get_case(o["case_id"])
        if case and may_answer(me, o, case):
            requests.append({"offer_id": o["id"], "clinic": o["clinic"], "area": o["area"], "slot": o["slot"],
                             "worker_name": case["name"], "language": case["language"], "plan_name": case["plan_name"],
                             "network": case["network"], "copay": o["copay"]})
    return {"requests": requests}


@app.post("/clinic/requests/{offer_id}/reply")
def clinic_answer(offer_id: int, body: ClinicAnswer, me: Clinic):
    offer = db.get_offer(offer_id)
    case = db.get_case(offer["case_id"]) if offer else None
    if not case or not may_answer(me, offer, case):
        raise HTTPException(404, "No such request")
    agent.clinic_reply(offer_id, body.reply)
    return clinic_requests(me)


@app.post("/clinic/auto")
def clinic_auto(body: Switch, me: Worker, tasks: BackgroundTasks):
    """Practice only: the invented clinic answers this worker's own requests by itself."""
    if not auth.practice():
        raise HTTPException(403, "not_allowed")
    db.set_auto(me["id"], body.on)
    for case_id in db.cases_of(me["id"]):
        tasks.add_task(auto_clinic, case_id)
    return {"auto": body.on}


# The employer

def totals_for(me, month=None):
    totals = tools.employer_totals(month)
    if me["guest"]:  # a practice guest sees the sample year, never anyone else's visits
        return {**totals, "completed_visits": dict(zip(db.finished_months(), db.SAMPLE_YEAR))[totals["month"]]}
    return totals


@app.get("/employer/totals")
def employer(me: Employer):
    return totals_for(me)


@app.get("/employer/history")
def employer_history(me: Employer):
    """The last 12 finished months, each with the same three fields and the same rule for small numbers."""
    return [totals_for(me, month) for month in db.finished_months()]


# The admin

REASONS = (("Emergency", "Emergency"), ("Safety check: danger", "Emergency"), ("Safety check failed", "Safety check did not work"),
           ("Clinics said no", "Clinics kept saying no"), ("No covered", "No covered times left"), ("No clinics", "No clinics added yet"), ("Has a referral", "Has a referral letter"),
           ("Tool limit", "Took too many steps"))


def plain_reason(reason):
    """The kind of reason only. The saved text could hint at someone's illness."""
    return next((words for start, words in REASONS if str(reason).startswith(start)), "Needs a person")


@app.get("/admin/overview")
def overview(me: Admin):
    return {"practice": auth.practice(), "ai": "demo" if agent.demo_mode() else agent.provider(),
            "clinics": [{k: c[k] for k in ("id", "name", "area", "networks", "times")} for c in db.list_clinics()],
            "invented": len(tools.load_clinics()) if auth.practice() else 0,
            "waiting": [{"case": c["id"], "at": c["at"], "reason": plain_reason(c["reason"])} for c in db.escalated_cases()],
            "ai_calls_today": db.used_today("ai"), "ai_limit": int(os.environ.get("DAILY_AI_CALLS") or 1500)}


@app.post("/admin/invites")
def make_invite(body: Invite, me: Admin):
    known = {c["id"] for c in db.list_clinics()}
    if body.role == "clinic" and body.clinic_id not in known and not (body.clinic_id is None and auth.practice()):
        raise HTTPException(409, "pick_clinic")
    return {"code": auth.invite(body.role, body.clinic_id if body.role == "clinic" else None), "days": auth.INVITE_DAYS}


@app.post("/admin/clinics")
def new_clinic(body: NewClinic, me: Admin):
    db.add_clinic(body.model_dump())
    return overview(me)


@app.delete("/admin/clinics/{clinic_id}")
def drop_clinic(clinic_id: str, me: Admin):
    if not clinic_id[1:].isdigit() or not db.remove_clinic(clinic_id):
        raise HTTPException(404, "No such clinic")
    return overview(me)


@app.get("/health")
def health():
    db.init_db()
    return {"ok": True}


# Screens

STATIC = Path(__file__).parent / "static"


POLICY = ("default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; "
          "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


@app.middleware("http")
async def guard(request, call_next):
    """Changes must come from our own page, and nothing is cached on the phone."""
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD") and origin and urlsplit(origin).netloc != request.headers.get("host"):
        return JSONResponse({"detail": "not_allowed"}, status_code=403)
    response = await call_next(request)
    response.headers.update({"Cache-Control": "no-store", "Content-Security-Policy": POLICY, "X-Content-Type-Options": "nosniff",
                             "Referrer-Policy": "no-referrer", "Permissions-Policy": "microphone=(self), camera=(self), geolocation=()"})
    return response


def screen(role):
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    return HTMLResponse(html.replace("<html ", f'<html data-role="{role}" ', 1))


@app.get("/")
def home():
    return RedirectResponse("/worker")


def add_screen(role):
    app.get(f"/{role}")(lambda: screen(role))
    app.get(f"/{role}.html")(lambda: RedirectResponse(f"/{role}"))


for name in auth.ROLES:
    add_screen(name)


app.mount("/", StaticFiles(directory=STATIC))  # last, so it never hides an API route
