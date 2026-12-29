"""Groq and Cloudflare, with every answer faked. Nothing leaves this computer and no key is needed."""
import threading
import time
import io
import json
import wave
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

import agent
import app as web
import auth
import check
import cloudflare
import db
import media
import start

PNG, WEBM = {"content-type": "image/png"}, {"content-type": "audio/webm"}
CARD = {"plan_name": "Sandline Basic", "network": "sandnet", "copay": 20, "expiry": "2028-12-31"}


@pytest.fixture(autouse=True)
def clean(tmp_path, monkeypatch):
    for name, value in {"WUSUL_DB": str(tmp_path / "t.db"), "WUSUL_MOCK": "", "PRACTICE": "1", "ANTHROPIC_API_KEY": "", "GROQ_API_KEY": "",
                        "CLOUDFLARE_API_TOKEN": "", "CLOUDFLARE_AUTH_TOKEN": "", "CLOUDFLARE_ACCOUNT_ID": "", "CLOUDFLARE_MODEL": "", "DAILY_AI_CALLS": ""}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setitem(web.AUTO, "delay", 0)
    monkeypatch.setattr(cloudflare.time, "sleep", lambda s: None)
    cloudflare._state.update(used_up_until=None, account=None)
    media._spoken.clear()
    auth._recent.clear()


@pytest.fixture
def cloud(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", " SECRETTOKEN ")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acc1")


class Web:
    """Stands in for the internet: takes the answers in order and remembers every request."""

    def __init__(self, monkeypatch, *answers):
        self.answers, self.sent = list(answers), []
        monkeypatch.setattr(httpx, "post", self.post)

    def post(self, url, **request):
        self.sent.append({"url": url, **request})
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        status, body = answer if isinstance(answer, tuple) else (200, answer)
        kind = {"content": body} if isinstance(body, bytes) else {"json": body}
        return httpx.Response(status, request=httpx.Request("POST", url), **kind)


def said(text="", *calls, finish="stop", wrap=False):
    message = {"role": "assistant", "content": text or None}
    if calls:
        message["tool_calls"] = [{"id": f"x{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}} for i, (n, a) in enumerate(calls)]
    body = {"choices": [{"message": message, "finish_reason": "tool_calls" if calls else finish}]}
    return {"result": body, "success": True} if wrap else body


def verdict(word="ok", question=""):
    return said(json.dumps({"verdict": word, "question": question}))


def worker():
    c = TestClient(web.app)
    c.post("/guest")
    c.post("/clinic/auto", json={"on": False})
    token = c.post("/cases", json={"consent": True, "language": "en", "name": "Ravi"}).json()["token"]
    return c, token


def with_card():
    c, token = worker()
    db.update_case(db.find_case(token)["id"], plan_name="Sandline Basic", network="SandNet", copay=20, expiry="2028-12-31")
    return c, token


# Which AI

def test_the_right_ai_is_used_for_the_keys_that_exist(monkeypatch, cloud):
    assert agent.provider() == "cloudflare" and not agent.demo_mode() and agent.model() == cloudflare.FIRST
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    assert agent.provider() == "claude"
    monkeypatch.setenv("WUSUL_MOCK", "1")
    assert agent.provider() is None and agent.demo_mode()


def test_a_whole_journey_on_cloudflare(monkeypatch, cloud):
    c, token = with_card()
    net = Web(monkeypatch, verdict(), said("", ("get_case", {})), said("", ("search_clinics", {"kind": "general"})), said("I found one."))
    state = c.post(f"/cases/{token}/message", json={"text": "I have a cough"}).json()
    assert state["status"] == "offered"  # the AI forgot to show the offer it found, so the code did
    assert {s["url"] for s in net.sent} == {"https://api.cloudflare.com/client/v4/accounts/acc1/ai/v1/chat/completions"}
    assert net.sent[0]["headers"] == {"Authorization": "Bearer SECRETTOKEN"}
    last = net.sent[-1]["json"]
    assert last["model"] == cloudflare.FIRST and last["max_tokens"] >= 1500 and {t["function"]["name"] for t in last["tools"]} == {t["name"] for t in agent.TOOLS}
    calls = [m for m in last["messages"] if m.get("tool_calls")]
    results = [m for m in last["messages"] if m["role"] == "tool"]
    assert [m["tool_calls"][0]["id"] for m in calls] == [m["tool_call_id"] for m in results] and len(results) == 2
    Web(monkeypatch, said("", ("request_booking", {"offer_id": state["offer"]["id"]}), wrap=True))
    assert c.post(f"/cases/{token}/approve", json={"offer_id": state["offer"]["id"]}).json()["status"] == "requested"
    Web(monkeypatch, said("Sorry about that."))  # after a no the AI only talks, so the code looks for the next clinic
    c.post(f"/clinic/requests/{state['offer']['id']}/reply", json={"reply": "time_gone"})
    state = c.get(f"/cases/{token}").json()
    assert state["status"] == "offered" and len(state["refusals"]) == 1


def test_the_ai_can_never_book_without_a_yes(monkeypatch, cloud):
    c, token = with_card()
    Web(monkeypatch, verdict(), said("", ("search_clinics", {"kind": "general"})), said("", ("request_booking", {"offer_id": 1})), said("Booked!"))
    state = c.post(f"/cases/{token}/message", json={"text": "I have a cough"}).json()
    assert state["status"] == "offered" and not state["booked"] and not db.list_offers(status="requested")


def test_the_second_model_steps_in_and_bad_answers_are_not_trusted(monkeypatch, cloud):
    net = Web(monkeypatch, said("I think it is fine"), said('Sure! {"verdict": "danger", "question": ""} Take care.'))
    found = agent.safety_call({"language": "en", "followup": None}, "x")
    assert found["verdict"] == "danger" and found["sign"] == "other"  # no reason given: it still stops, with a general reason
    assert [s["json"]["model"] for s in net.sent] == [cloudflare.FIRST, cloudflare.SECOND]
    Web(monkeypatch, said('{"verdict": "maybe", "question": ""}'))
    assert agent.safety_call({"language": "en", "followup": None}, "x") is None  # and then a person takes over
    Web(monkeypatch, said("", ("delete_everything", {})))
    with pytest.raises(cloudflare.Problem):
        agent.get_client().messages.create(system="s", messages=[{"role": "user", "content": "x"}], max_tokens=10, tools=agent.TOOLS)


def test_when_the_free_amount_is_used_up_practice_goes_on_and_says_so(monkeypatch, cloud):
    c, token = with_card()
    net = Web(monkeypatch, (429, {"errors": [{"code": 3036, "message": "Account limited"}]}))
    assert c.post(f"/cases/{token}/message", json={"text": "I have a cough"}).json()["status"] == "offered"
    assert len(net.sent) == 1  # it does not keep knocking
    assert c.get("/config").json()["used_up"] and c.get("/config").json()["ai"] == "demo"
    assert cloudflare._state["used_up_until"] <= datetime.now(timezone.utc) + timedelta(days=1)
    monkeypatch.setenv("PRACTICE", "0")  # with real use, a script must never answer a worker
    assert not agent.demo_mode() and agent.safety_call({"language": "en", "followup": None}, "x") is None


def test_a_busy_cloudflare_is_tried_again_and_a_missing_account_is_looked_up(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "t")
    monkeypatch.setattr(httpx, "get", lambda url, **k: httpx.Response(200, json={"result": [{"id": "found1"}]}, request=httpx.Request("GET", url)))
    net = Web(monkeypatch, (429, {"errors": [{"code": 3040}]}), verdict())
    assert agent.safety_call({"language": "en", "followup": None}, "x")["verdict"] == "ok"
    assert len(net.sent) == 2 and "/accounts/found1/" in net.sent[0]["url"]


def test_no_key_and_no_words_in_the_log(monkeypatch, cloud, caplog):
    monkeypatch.setenv("GROQ_API_KEY", "SECRETGROQ")
    Web(monkeypatch, (400, {"error": {"code": "model_terms_required", "message": "SECRETWORDS"}}))
    assert media.speak("SECRETWORDS") is None and media.transcribe(b"a", "audio/webm", "en") is None
    assert "model_terms_required" in caplog.text and "SECRET" not in caplog.text


# Photos

@pytest.mark.parametrize("who", ["cloudflare", "groq"])
def test_a_photo_is_really_read(monkeypatch, who):
    monkeypatch.setenv("GROQ_API_KEY" if who == "groq" else "CLOUDFLARE_API_TOKEN", "k")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a")
    c, token = worker()
    net = Web(monkeypatch, said(json.dumps(CARD)))
    answer = c.post(f"/cases/{token}/card", content=b"photo", headers=PNG).json()
    assert answer["card"]["network"] == "SandNet" and answer["sample"] is False and c.get("/config").json()["photos"] == who
    picture = net.sent[0]["json"]["messages"][-1]["content"]
    assert [p for p in picture if p["type"] == "image_url"][0]["image_url"]["url"].startswith("data:image/png;base64,")


def test_a_photo_that_cannot_be_read_and_a_service_that_is_down_are_different(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k")
    c, token = worker()
    Web(monkeypatch, said("no idea"))
    assert "could not read the card" in c.post(f"/cases/{token}/card", content=b"photo", headers=PNG).json()["message"]
    Web(monkeypatch, (500, {}))
    assert c.post(f"/cases/{token}/card", content=b"photo", headers=PNG).json() == {"detail": "no_photos"}
    sample = c.post(f"/cases/{token}/card?sample=1", content=b"photo", headers=PNG).json()  # the sample always works, and says it is scripted
    assert sample["sample"] is True and sample["card"]["plan_name"] == "Sandline Basic"
    Web(monkeypatch, said(json.dumps({**CARD, "network": "Real Insurer"})))
    assert "sample card" in c.post(f"/cases/{token}/card", content=b"photo", headers=PNG).json()["message"]


def test_without_any_key_only_the_sample_works():
    c, token = worker()
    assert c.post(f"/cases/{token}/card", content=b"photo", headers=PNG).status_code == 503
    assert c.post(f"/cases/{token}/card?sample=1", content=b"photo", headers=PNG).json()["sample"] is True


# Listening and reading aloud

def test_cloudflare_listens_when_groq_does_not(monkeypatch, cloud):
    monkeypatch.setenv("GROQ_API_KEY", "k")
    c, token = worker()
    net = Web(monkeypatch, (429, {"error": {"code": "rate_limit_exceeded"}}), {"result": {"text": " tooth pain "}})
    assert c.post(f"/cases/{token}/transcribe", content=b"sound", headers=WEBM).json() == {"text": "tooth pain", "use_browser": False}
    assert "groq.com" in net.sent[0]["url"] and net.sent[1]["url"].endswith(cloudflare.LISTENER)


def wav(samples, broken=False):
    out = io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setnchannels(1), f.setsampwidth(2), f.setframerate(24000), f.writeframes(b"\1\0" * samples)
    sound = bytearray(out.getvalue())
    if broken:  # a streamed WAV does not know its own length
        sound[4:8] = sound[40:44] = b"\xff\xff\xff\xff"
    return bytes(sound)


def test_long_text_is_spoken_in_pieces_and_joined(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k")
    c, _ = worker()
    net = Web(monkeypatch, wav(100, broken=True))
    text = "This is one quite long sentence that a worker might hear from the app when they ask. " * 5
    answer = c.post("/speak", json={"text": text})
    assert answer.status_code == 200 and answer.headers["content-type"] == "audio/wav"
    pieces = [s["json"]["input"] for s in net.sent]
    assert len(pieces) > 1 and max(map(len, pieces)) <= 200 and " ".join(pieces) == text.strip()
    with wave.open(io.BytesIO(answer.content)) as f:
        assert (f.getframerate(), f.getnframes()) == (24000, 100 * len(pieces))
    c.post("/speak", json={"text": text})
    assert len(net.sent) == len(pieces)  # the second time comes from memory
    assert TestClient(web.app).post("/speak", json={"text": "x"}).status_code == 401


def test_the_apps_own_sentences_are_saved_but_never_a_workers_words(monkeypatch, tmp_path):
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setenv("WUSUL_DB", str(tmp_path / "a.db"))
    c = TestClient(web.app)  # not signed in yet, as on the first screens
    net = Web(monkeypatch, wav(100))
    text = "What is your first name? The clinic will call this name."
    assert c.post("/speak", json={"text": text}).status_code == 200
    assert len(list((tmp_path / "voice_cache").glob("*.wav"))) == 1
    media._spoken.clear()  # as after a restart
    assert c.post("/speak", json={"text": text}).status_code == 200 and len(net.sent) == 1
    for private in ("I have tooth pain", "Is this right? I have tooth pain", "Tonight. 7:30 PM. 20 dirhams."):
        assert not media.is_fixed(private) and c.post("/speak", json={"text": private}).status_code == 401
    w, _ = worker()
    assert w.post("/speak", json={"text": "I have tooth pain"}).status_code == 200
    assert len(list((tmp_path / "voice_cache").glob("*.wav"))) == 1
    media.speak("Call 998.")
    assert net.sent[-1]["json"]["input"] == "Call nine nine eight."


def test_every_fixed_sentence_has_a_recording():
    folder = check.ROOT / "static" / "voice"
    words = (check.ROOT / "static" / "js" / "words.js").read_text(encoding="utf-8")
    for language in ("en", "hi", "ur"):
        names = json.loads((folder / language / "list.json").read_text(encoding="utf-8"))
        assert all((folder / language / f"{i}.mp3").stat().st_size > 800 for i in names.values())
        assert sum(key in words for key in names) >= 40  # recordings made from the words on screen now
        assert {c["name"] for c in json.loads((check.ROOT / "data" / "clinics.json").read_text(encoding="utf-8"))} <= set(names)
        assert {f"H{h}." for h in range(24)} | {f"AED{n}" for n in range(61)} <= set(names)


# Settings

def test_an_old_env_file_gets_only_the_missing_lines(tmp_path, monkeypatch):
    monkeypatch.setattr(start, "ROOT", tmp_path)
    (tmp_path / ".env").write_text("GROQ_API_KEY=abc\n# PRACTICE=0\nADMIN_PASSWORD=mine", encoding="utf-8")
    start.fill_in()
    assert (tmp_path / ".env").read_text(encoding="utf-8") == "GROQ_API_KEY=abc\n# PRACTICE=0\nADMIN_PASSWORD=mine\nPRACTICE=1\n"


def test_practice_is_on_unless_it_is_switched_off(monkeypatch):
    monkeypatch.delenv("PRACTICE")
    assert auth.practice() and db.practice()
    monkeypatch.setenv("PRACTICE", "0")
    assert not auth.practice() and not db.practice()


def test_the_checker_says_what_is_wrong_in_plain_words(monkeypatch, capsys, cloud):
    monkeypatch.setenv("GROQ_API_KEY", "SECRETGROQ")
    Web(monkeypatch, (403, {"errors": [{"code": 10000}]}))
    assert check.main() == 1
    out = capsys.readouterr().out
    assert "did not accept the token" in out and "SECRET" not in out
    Web(monkeypatch, verdict(), said(json.dumps(CARD)), {"text": "What is your first name?"}, wav(10))
    assert check.main() == 0 and "PROBLEM" not in capsys.readouterr().out


def test_the_red_screen_voice_is_prepared_once_and_only_from_fixed_sentences(monkeypatch, tmp_path):
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setenv("WUSUL_DB", str(tmp_path / "a.db"))
    texts = media.emergency_readings()
    assert texts[0].startswith("This may be an emergency. Call 998.") and all(media.is_fixed(t) and len(t) < 190 for t in texts)
    net = Web(monkeypatch, wav(100))
    media.prepare_voice(pause=0)
    media.prepare_voice(pause=0)
    assert len(net.sent) == len(texts) < 40


def test_a_stalled_model_does_not_keep_the_worker_waiting(monkeypatch, cloud):
    monkeypatch.setattr(cloudflare, "PATIENCE", 0.1)

    def slow(path, body, timeout=40):
        if body["model"] == cloudflare.FIRST:
            threading.Event().wait(1.5)  # time.sleep is switched off here
            return verdict("ok")
        return verdict("danger")

    monkeypatch.setattr(cloudflare, "call", slow)
    begun = time.time()
    assert agent.safety_call({"language": "en", "followup": None}, "x")["verdict"] == "danger" and time.time() - begun < 1


def test_no_ai_is_asked_when_there_is_nothing_to_decide(monkeypatch, cloud):
    c, token = worker()
    net = Web(monkeypatch, verdict())
    state = c.post(f"/cases/{token}/message", json={"text": "I have a cough"}).json()
    assert len(net.sent) == 1 and state["messages"][-1]["text"] == agent.TEXT["en"]["card"]  # the safety check only
    c, token = with_card()
    Web(monkeypatch, verdict(), said("", ("search_clinics", {"kind": "general"})), said("I found one."))
    offer = c.post(f"/cases/{token}/message", json={"text": "I have a cough"}).json()["offer"]
    net = Web(monkeypatch)
    assert c.post(f"/cases/{token}/approve", json={"offer_id": offer["id"]}).json()["status"] == "requested" and not net.sent
