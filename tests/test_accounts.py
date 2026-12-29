"""Who may see what. Every private route is tried with every wrong role."""
import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

import agent
import app as web
import auth
import db
import media
import tools

PIN, PASSWORD = "482915", "a long password"
PNG = {"content-type": "image/png"}


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch):
    for name, value in {"WUSUL_DB": str(tmp_path / "t.db"), "WUSUL_MOCK": "1", "PRACTICE": "1", "ANTHROPIC_API_KEY": "", "GROQ_API_KEY": "",
                        "ADMIN_PASSWORD": "the admin password", "DAILY_AI_CALLS": "", "MESSAGES_PER_DAY": ""}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setitem(web.AUTO, "delay", 0)
    auth._recent.clear()


def person(role=None, name="person.one", **invite):
    c = TestClient(web.app, raise_server_exceptions=False)
    if role == "admin":
        assert c.post("/sign-in", json={"role": "admin", "secret": "the admin password"}).status_code == 200
    elif role == "guest":
        assert c.post("/guest").status_code == 200
    elif role:
        body = {"role": role, "username": name, "secret": PIN if role == "worker" else PASSWORD}
        if role != "worker":
            body["invite"] = auth.invite(role, invite.get("clinic_id"))
        assert c.post("/join", json=body).status_code == 200
    return c


def case(c, name="Ravi", language="en", text="I have a cough"):
    token = c.post("/cases", json={"consent": True, "language": language, "name": name}).json()["token"]
    c.post(f"/cases/{token}/card?sample=1", content=b"x", headers=PNG)
    c.post(f"/cases/{token}/card/confirm")
    return token, c.post(f"/cases/{token}/message", json={"text": text}).json()


def private_routes():
    """Read from the app itself, so a new route cannot be forgotten. /speak checks by itself: test_the_apps_own_sentences_are_saved."""
    open_to_all = {"/config", "/me", "/sign-in", "/join", "/guest", "/sign-out", "/health", "/speak", "/", "/worker", "/clinic", "/employer", "/admin"}
    for route in web.app.routes:
        for method in getattr(route, "methods", None) or ():
            if method != "HEAD" and not route.path.endswith(".html") and (route.path not in open_to_all or (method, route.path) == ("DELETE", "/me")):
                yield method, route.path


ROUTES = sorted(set(private_routes()))


def owner(path):
    return next((r for r in ("clinic", "employer", "admin") if path.startswith(f"/{r}")), "worker") if path != "/clinic/auto" else "worker"


def test_the_route_list_is_real():
    assert len(ROUTES) >= 20 and ("GET", "/employer/history") in ROUTES and ("POST", "/cases/{token}/approve") in ROUTES


@pytest.mark.parametrize("method, path", ROUTES)
def test_wrong_role_is_refused_everywhere(method, path):
    url = path.replace("{token}", "x").replace("{offer_id}", "1").replace("{clinic_id}", "a1")
    assert person().request(method, url, json={}).status_code == 401
    for role in ("worker", "clinic", "employer", "admin"):
        if role != owner(path):
            assert person(role, f"{role}.wrong").request(method, url, json={}).status_code == 403, role


def test_two_workers_cannot_open_each_others_cases():
    one, two = person("worker", "one.w"), person("worker", "two.w")
    token, state = case(one)
    offer = {"offer_id": state["offer"]["id"]}
    for method, path in [r for r in ROUTES if "{token}" in r[1]]:
        body = {"content": b"x", "headers": PNG} if path.endswith(("/card", "/prescription", "/transcribe")) else {"json": {**offer, "text": "hello"}}
        assert two.request(method, path.replace("{token}", token), **body).status_code == 404, path
    assert one.get(f"/cases/{token}").json()["offer"]["id"] == state["offer"]["id"]


def test_employer_gets_three_fields_and_no_case_data():
    worker, boss = person("worker"), person("employer", "boss.one")
    case(worker, name="Secretname")
    for path in ("/employer/totals", "/employer/history"):
        answer = boss.get(path)
        assert "Secretname" not in answer.text
        for row in answer.json() if isinstance(answer.json(), list) else [answer.json()]:
            assert set(row) == {"month", "completed_visits", "workers_covered"}


def test_clinic_sees_only_its_own_requests():
    worker = person("worker")
    token, state = case(worker)
    worker.post(f"/cases/{token}/approve", json={"offer_id": state["offer"]["id"]})
    right, wrong = person("clinic", "right.c", clinic_id=state["offer"]["clinic_id"]), person("clinic", "wrong.c", clinic_id="c99")
    assert len(right.get("/clinic/requests").json()["requests"]) == 1 and wrong.get("/clinic/requests").json()["requests"] == []
    url = f"/clinic/requests/{state['offer']['id']}/reply"
    assert wrong.post(url, json={"reply": "accept"}).status_code == 404
    assert worker.get(f"/cases/{token}").json()["status"] == "requested"
    assert right.post(url, json={"reply": "accept"}).status_code == 200


def test_guests_are_apart_and_only_in_practice(monkeypatch):
    one, two, desk = person("guest"), person("guest"), person("clinic", "desk.one")
    one.post("/clinic/auto", json={"on": False})
    token, state = case(one)
    one.post(f"/cases/{token}/approve", json={"offer_id": state["offer"]["id"]})
    assert len(one.get("/clinic/requests").json()["requests"]) == 1
    assert two.get("/clinic/requests").json()["requests"] == [] == desk.get("/clinic/requests").json()["requests"]
    assert two.post(f"/clinic/requests/{state['offer']['id']}/reply", json={"reply": "accept"}).status_code == 404
    one.post(f"/clinic/requests/{state['offer']['id']}/reply", json={"reply": "accept"})
    one.post(f"/cases/{token}/complete")
    for c in (one, two):
        assert c.get("/employer/totals").json()["completed_visits"] == 41 and db.current_month() not in c.get("/employer/history").text
    assert db.get_monthly_totals(db.current_month())["completed_visits"] == 37  # a guest never changes the shared numbers
    monkeypatch.setenv("PRACTICE", "0")
    assert one.get("/clinic/requests").status_code == 401 and person().post("/guest").status_code == 403


def test_wrong_pins_are_slowed_down():
    person("worker", "slow.w")
    c = person()
    body = {"role": "worker", "username": "slow.w", "secret": "111112"}
    assert [c.post("/sign-in", json=body).status_code for _ in range(6)] == [401] * 5 + [429]
    assert c.post("/sign-in", json={**body, "secret": PIN}).status_code == 429  # even the right one must wait
    with db.connect() as conn:
        conn.execute("UPDATE accounts SET locked_until = ?", ((auth.utc() - timedelta(seconds=1)).isoformat(),))
    assert c.post("/sign-in", json={**body, "secret": PIN}).status_code == 200


def test_unknown_and_wrong_look_the_same():
    person("worker", "known.w")
    c = person()
    answers = [c.post("/sign-in", json={"role": "worker", "username": u, "secret": "111112"}) for u in ("known.w", "nobody.w")]
    assert answers[0].status_code == answers[1].status_code == 401 and answers[0].json() == answers[1].json()


def test_secrets_are_hashed_and_cookies_are_locked_down(tmp_path):
    c = person()
    answer = c.post("/join", json={"role": "worker", "username": "Hash.W", "secret": PIN})
    cookie = answer.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    raw = (tmp_path / "t.db").read_bytes()
    assert PIN.encode() not in raw and c.cookies["wusul_worker"].encode() not in raw
    secure = TestClient(web.app, base_url="https://testserver").post("/guest").headers["set-cookie"].lower()
    assert "secure" in secure


def test_invite_codes_work_once_for_one_role():
    code = auth.invite("clinic")
    c = person()
    body = {"username": "desk.one", "secret": PASSWORD, "invite": code}
    assert c.post("/join", json={**body, "role": "employer"}).status_code == 403
    assert c.post("/join", json={**body, "role": "clinic", "secret": "short"}).json() == {"detail": "weak_password"}
    assert c.post("/join", json={**body, "role": "clinic", "invite": code.lower()}).status_code == 200
    assert c.post("/join", json={**body, "role": "clinic", "username": "desk.two"}).status_code == 403


@pytest.mark.parametrize("pin, username, problem", [("123456", "a.worker", "weak_pin"), ("777777", "a.worker", "weak_pin"), ("48291", "a.worker", "weak_pin"),
                                                    (PIN, "a b", "bad_username"), (PIN, "admin", "bad_username"), (PIN, "ab", "bad_username")])
def test_bad_joins(pin, username, problem):
    assert person().post("/join", json={"role": "worker", "username": username, "secret": pin}).json() == {"detail": problem}


def test_sign_out_and_other_sites():
    c = person("worker")
    assert c.post("/cases", json={}, headers={"origin": "https://evil.example"}).status_code == 403
    c.post("/sign-out", json={"role": "worker"})
    assert c.post("/cases", json={}).status_code == 401


def test_admin_sees_number_time_and_kind_of_reason_only():
    case(person("worker"), name="Secretname", text="I have chest pain")
    admin = person("admin")
    answer = admin.get("/admin/overview")
    row, = answer.json()["waiting"]
    assert set(row) == {"case", "at", "reason"} and row["reason"] == "Emergency" and row["at"]
    assert "chest" not in answer.text and "Secretname" not in answer.text


def test_no_admin_without_a_password(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "")
    assert person().post("/sign-in", json={"role": "admin", "secret": "x"}).json() == {"detail": "no_admin"}


def test_normal_app_uses_only_added_clinics(monkeypatch):
    monkeypatch.setenv("PRACTICE", "0")
    monkeypatch.setattr(media, "reader", lambda: "claude")  # as if there were a key
    admin, worker, boss = person("admin"), person("worker"), person("employer", "boss.one")
    assert admin.post("/admin/invites", json={"role": "clinic"}).status_code == 409
    assert boss.get("/employer/totals").json()["completed_visits"] == "Not enough visits to report"
    assert all(m["completed_visits"] == "Not enough visits to report" for m in boss.get("/employer/history").json())
    _, state = case(worker)
    assert state["escalated"] and state["no_clinics"] and not state["offer"]
    clinic = {"name": "Added Clinic", "area": "Deira", "networks": ["SandNet"], "copay": 20, "fare": 5, "travel_min": 10,
              "languages": ["en"], "services": ["general"], "times": ["08:30", "23:30"]}
    assert admin.post("/admin/clinics", json=clinic).json()["clinics"][0]["name"] == "Added Clinic"
    _, state = case(worker)
    assert state["offer"]["clinic"] == "Added Clinic" and not state["no_clinics"]


def test_daily_limit_is_polite_but_never_blocks_an_emergency(monkeypatch):
    worker = person("worker")
    token, _ = case(worker)
    monkeypatch.setenv("MESSAGES_PER_DAY", "1")
    answer = worker.post(f"/cases/{token}/message", json={"text": "hello"})
    assert answer.status_code == 429 and answer.json() == {"detail": "limit"}
    assert worker.post(f"/cases/{token}/message", json={"text": "I have chest pain"}).json()["emergency"]


def test_errors_never_show_details(monkeypatch):
    monkeypatch.setattr(web, "state", lambda *a: 1 / 0)
    answer = person("worker").post("/cases", json={"consent": True, "language": "en", "name": "A"})
    assert answer.status_code == 500 and answer.json() == {"detail": "problem"}


# General doctor first

@pytest.mark.parametrize("text, kind", [
    ("I want to see a skin doctor", "specialist"), ("please book a specialist", "specialist"), ("my tooth hurts", "dental"), ("I need a dentist", "dental"),
    ("मुझे त्वचा के डॉक्टर को दिखाना है", "specialist"), ("मुझे स्पेशलिस्ट चाहिए", "specialist"), ("मेरे दाँत में दर्द है", "dental"),
    ("مجھے جلد کے ڈاکٹر کو دکھانا ہے", "specialist"), ("مجھے اسپیشلسٹ چاہیے", "specialist"), ("میرے دانت میں درد ہے", "dental"),
    ("I have a cough", None), ("my skin is itchy", None), ("मुझे बुखार है", None), ("مجھے بخار ہے", None)])
def test_only_the_named_doctor_counts(text, kind):
    assert tools.asked_kind(text) == kind


@pytest.mark.parametrize("language, text", [("en", "I want a skin doctor"), ("hi", "मुझे त्वचा के डॉक्टर को दिखाना है"), ("ur", "مجھے جلد کے ڈاکٹر کو دکھانا ہے")])
def test_specialist_request_gets_a_general_doctor_first(language, text):
    worker = person("worker")
    token, state = case(worker, language=language, text=text)
    assert state["gp_first"] and state["offer"]
    assert any("general doctor first" in a["result"] for a in state["activity"])
    state = worker.post(f"/cases/{token}/referral").json()
    assert state["escalated"] and not state["emergency"] and state["offer"] is None
    assert worker.post(f"/cases/{token}/referral").status_code == 409


def test_dental_request_gets_a_dental_clinic():
    _, state = case(person("worker"), text="I have tooth pain and need a dentist")
    dental = {c["id"] for c in tools.load_clinics() if "dental" in c["services"]}
    assert not state["gp_first"] and {o["clinic_id"] for o in state["options"]} <= dental


def test_claude_cannot_skip_the_rule():
    """Even if the AI asks for something else, a named specialist still means a general doctor first."""
    case_id = db.create_case(language="en", network="SandNet", visit_kind="specialist")["id"]
    result = json.loads(agent.dispatch(case_id, "search_clinics", {"kind": "dental"})[0])
    assert result["general_doctor_first"] and result["offers"]
