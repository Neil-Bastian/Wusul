"""The whole journey in a real browser, against the real server with scripted AI replies."""
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
CHROME = next((p for p in ("/usr/bin/google-chrome", "/usr/bin/chromium") if os.path.exists(p)), None)


ADMIN, STAFF, PIN = "test admin password", "test staff password", "482915"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    practice, mock = "1", "1"

    def __init__(self, folder):
        self.db, self.port = folder / "test.db", free_port()
        self.url = f"http://127.0.0.1:{self.port}"

    def start(self):
        env = {**os.environ, "WUSUL_MOCK": self.mock, "WUSUL_DB": str(self.db), "PRACTICE": self.practice, "ADMIN_PASSWORD": ADMIN, "PREPARE_VOICE": "0"}
        self.process = subprocess.Popen([sys.executable, "-m", "uvicorn", "app:app", "--port", str(self.port), "--log-level", "warning"], cwd=ROOT, env=env)
        for _ in range(100):
            try:
                return urllib.request.urlopen(f"{self.url}/config", timeout=1)
            except OSError:
                time.sleep(0.1)
        raise RuntimeError("The server did not start")

    def stop(self):
        self.process.terminate()
        self.process.wait(10)


@pytest.fixture
def server(tmp_path):
    s = Server(tmp_path)
    s.start()
    yield s
    s.stop()


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        options = {"executable_path": CHROME, "args": ["--no-sandbox"]} if CHROME else {"channel": "chrome"}
        b = p.chromium.launch(**options)
        yield b
        b.close()


@pytest.fixture
def person(browser, server):
    """A separate browser for each person. Any page error fails the test."""
    problems, contexts = [], []

    def make(role="worker", width=390, height=844):
        context = browser.new_context(viewport={"width": width, "height": height})
        contexts.append(context)
        page = context.new_page()
        page.set_default_timeout(15000)
        page.on("pageerror", lambda e: problems.append(str(e)))
        page.on("console", lambda m: problems.append(m.text) if m.type == "error" and "status of 401" not in m.text else None)  # 401 is a wrong PIN
        page.goto(f"{server.url}/{role}")
        return page

    yield make
    for c in contexts:
        c.close()
    assert problems == []


def until(page, script, arg):
    """Checks from outside the page, because the page's own security rules forbid evaluated code."""
    for _ in range(150):
        if page.evaluate(script, arg):
            return
        page.wait_for_timeout(100)
    raise AssertionError(f"Never became true: {script}")


def join_worker(page, username, name, language="en"):
    """A real account, not a practice guest."""
    page.click("[data-act=have]")
    page.click("[data-act=fresh]")
    page.fill("#name", name)
    page.click("form .go")
    page.click("button[data-id=day]")
    page.click("[data-act=agree]")
    page.fill("#username", username)
    page.fill("#pin", PIN)
    page.click("form .go")
    page.wait_for_selector(".mic")


def make_code(admin, role):
    if admin.locator("#secret").count():
        admin.fill("#secret", ADMIN)
        admin.click("form .go")
    before = admin.locator("#code").inner_text() if admin.locator("#code").count() else ""
    admin.click(f"[data-admin={role}]")
    until(admin, "old => { const c = document.querySelector('#code'); return c && c.innerText !== old; }", before)
    return admin.locator("#code").inner_text()


def join_staff(page, code, username):
    page.click("[data-gate-act=switch]")
    page.fill("#invite", code)
    page.fill("#username", username)
    page.fill("#secret", STAFF)
    page.click("form .go")


def begin(page, language="en", name="Ravi", shift="day"):
    page.click(f"button[data-id={language}]")
    page.fill("#name", name)
    page.click("form .go")
    page.click(f"button[data-id={shift}]")
    page.click("[data-act=agree]")
    page.wait_for_selector(".mic")


def tell(page, words):
    page.click("[data-act=type]")
    page.fill("#words", words)
    page.click("form .go")


def to_offer(page, language="en", name="Ravi"):
    begin(page, language, name)
    ask_dentist(page)


def ask_dentist(page):
    tell(page, "I have tooth pain and I need a dentist")
    page.click("[data-act=sample]")
    page.click("[data-act=card-yes]")
    page.wait_for_selector(".ticket")


def fits(page):
    assert page.evaluate("""() => {
      const out = [...document.querySelectorAll('main *, header *')].filter(e => !e.closest('svg') && !e.closest('.sr') && !e.matches('.sr'))
        .filter(e => { const r = e.getBoundingClientRect(); return r.width && (r.right > innerWidth + 1 || r.left < -1); });
      return document.documentElement.scrollWidth > innerWidth ? 'page scrolls sideways' : out.map(e => e.className || e.tagName).join();
    }""") == ""


def test_worker_clinic_and_employer_complete_a_booking_after_one_refusal(person):
    worker, clinic, employer, admin = person(), person("clinic", 1100, 760), person("employer"), person("admin", 1100, 900)
    join_staff(clinic, make_code(admin, "clinic"), "desk.one")
    join_staff(employer, make_code(admin, "employer"), "boss.one")
    expect(employer.locator(".huge")).to_have_text("41")
    expect(clinic.locator(".quiet-board")).to_be_visible()
    join_worker(worker, "ravi.k", "Ravi")
    ask_dentist(worker)
    first = worker.locator(".ticket .where").inner_text()
    worker.click("[data-act=book]")
    expect(clinic.locator(".flight .w b")).to_have_text("Ravi")
    assert "tooth" not in clinic.locator("main").inner_text().lower()  # the desk never sees the symptom
    clinic.click("[data-reply=time_gone]")
    worker.wait_for_selector(".line.refused", state="attached")
    worker.wait_for_selector(".ticket")
    assert worker.locator(".ticket .where").inner_text() != first
    expect(worker.locator("[data-act=seen]")).to_have_count(0)  # not booked before the clinic says yes
    worker.click("[data-act=book]")
    clinic.click("[data-reply=accept]")
    worker.wait_for_selector("[data-act=seen]")
    worker.click("[data-act=leave]")
    slip = worker.locator(".slip").inner_text()
    assert "Ravi" in slip and "tooth" not in slip.lower() and "clinic" not in slip.lower()
    worker.click("#sheet [data-close]")
    worker.click("[data-act=seen]")
    expect(worker.locator(".big-name")).to_be_visible()
    worker.click("[data-act=rx]")
    worker.click("[data-act=sample]")
    worker.click("[data-act=rx-yes]")
    expect(worker.locator(".dose")).to_have_count(2)
    employer.reload()
    expect(employer.locator(".huge")).to_have_text("41")  # a finished month: one visit never moves it
    assert "Ravi" not in employer.locator("main").inner_text()


def test_case_survives_reload_and_server_restart(person, server):
    page = person()
    to_offer(page)
    offer = page.locator(".ticket .where").inner_text()
    server.stop()
    server.start()
    page.reload()
    page.wait_for_selector(".ticket")
    assert page.locator(".ticket .where").inner_text() == offer


@pytest.mark.parametrize("language, words", [("en", "I have chest pain"), ("hi", "मेरे सीने में दर्द है"), ("ur", "میرے سینے میں درد ہے")])
def test_emergency_stops_everything(person, language, words):
    page = person()
    begin(page, language)
    tell(page, words)
    call = page.locator(".call")
    expect(call).to_be_visible()
    assert "998" in call.inner_text() and call.get_attribute("href") == "tel:998"
    assert len(page.locator(".why-stop .means").inner_text()) > 15 and words in page.locator(".why-stop q").last.inner_text()  # it says why
    assert page.locator("main button").count() == 2  # "you misunderstood me", and the quiet way out, which asks once more
    page.reload()
    expect(page.locator(".call")).to_be_visible()
    page.click("[data-act=safe]")
    assert page.locator("#sheet .coral").get_attribute("href") == "tel:998"
    page.click("#sheet [data-close]")
    expect(page.locator(".call")).to_be_visible()  # closing the question keeps the emergency
    page.click("[data-act=safe]")
    page.click("[data-act=safe-yes]")
    page.wait_for_selector(".mic")
    assert "on-coral" not in page.evaluate("document.body.className")
    page.reload()
    page.wait_for_selector(".mic")
    ask_dentist(page)  # and the new request works


def test_misunderstood_goes_on_without_starting_over(person):
    page = person()
    begin(page, "en")
    tell(page, "I have chest pain")
    page.click("[data-act=meant]")
    page.wait_for_selector(".mic")
    assert "on-coral" not in page.evaluate("document.body.className")
    tell(page, "I meant my tooth. I have tooth pain and need a dentist")
    expect(page.locator("#sheet")).to_contain_text("998")  # it still reminds the worker that it can miss things
    page.click("#sheet button[data-close]")
    page.wait_for_selector("[data-act=sample][data-id=card]")


@pytest.mark.parametrize("language", ["en", "hi", "ur"])
def test_small_phone_fits(person, language):
    page = person(width=360, height=640)
    fits(page)
    to_offer(page, language)
    page.wait_for_timeout(700)
    fits(page)
    short = page.evaluate("[...document.querySelectorAll('main button, #menu')].filter(b => b.offsetHeight && b.offsetHeight < 48).map(b => b.className)")
    assert short == []
    assert page.evaluate("document.documentElement.dir") == ("rtl" if language == "ur" else "ltr")


def test_worker_can_choose_another_clinic_and_say_no(person):
    page = person()
    to_offer(page)
    first = page.locator(".ticket .where").inner_text()
    page.click("[data-act=more]")
    page.locator(".slim").first.click()
    until(page, "name => document.querySelector('.ticket .where')?.innerText !== name", first)
    second = page.locator(".ticket .where").inner_text()
    page.wait_for_selector(".ticket")
    page.click("[data-act=other]")
    until(page, "name => { const w = document.querySelector('.ticket .where'); return w && w.innerText !== name; }", second)


def test_reasons_and_real_log(person):
    page = person()
    to_offer(page)
    page.click(".track [data-stop=covered]")
    expect(page.locator("#sheet")).to_contain_text("SandNet")
    page.click("[data-act=log]")
    expect(page.locator(".steps li").first).to_contain_text("Checked for danger")


def test_delete_my_data(person):
    page = person()
    to_offer(page)
    page.click("#menu")
    page.click("[data-act=remove-yes]")
    page.wait_for_selector(".names")
    page.reload()
    page.wait_for_selector(".names")


def test_worker_signs_in_on_another_phone(person):
    first, second = person(), person()
    join_worker(first, "asha.w", "Asha")
    ask_dentist(first)
    offer = first.locator(".ticket .where").inner_text()
    second.click("[data-act=have]")
    second.fill("#username", "asha.w")
    second.fill("#pin", "000001")
    second.click("form .go")
    expect(second.locator("#toast")).to_contain_text("not right")
    second.fill("#pin", PIN)
    second.click("form .go")
    second.wait_for_selector(".ticket")
    assert second.locator(".ticket .where").inner_text() == offer


def test_general_doctor_first(person):
    page = person()
    begin(page)
    tell(page, "I want to see a skin doctor")
    page.click("[data-act=sample]")
    page.click("[data-act=card-yes]")
    expect(page.locator("h1")).to_have_text("First, a general doctor")
    page.click("[data-act=gp-yes]")
    page.wait_for_selector(".ticket")


def test_referral_letter_goes_to_a_person(person):
    page = person()
    begin(page)
    tell(page, "I need a specialist")
    page.click("[data-act=sample]")
    page.click("[data-act=card-yes]")
    page.click("[data-act=letter]")
    expect(page.locator("h1")).to_have_text("A person will help you")


def test_practice_guest_plays_all_three_sides_of_their_own_request(person):
    page, other = person(), person()
    to_offer(page)
    to_offer(other, name="Someone")
    for p in (page, other):
        p.click("[data-act=book]")
        p.wait_for_timeout(300)
    page.click("#menu")
    assert page.locator("#auto").count() == 0  # there is no switch: whoever looks at the clinic desk answers
    page.click("#sheet [data-role=clinic]")
    expect(page.locator(".flight")).to_have_count(1)  # never another guest's request
    expect(page.locator(".flight .w b")).to_have_text("Ravi")
    page.wait_for_timeout(4000)
    expect(page.locator(".flight")).to_have_count(1)  # it waits for the person at the desk
    page.click(".flight [data-reply=accept]")
    page.click("#menu")
    page.click("#sheet [data-role=worker]")
    page.wait_for_selector("[data-act=seen]")  # accepted by hand, at the first request


def test_automatic_clinic_refuses_then_accepts(person):
    page = person()
    to_offer(page)
    page.click("[data-act=book]")
    page.wait_for_selector(".line.refused", state="attached")
    page.wait_for_selector(".ticket")
    page.click("[data-act=book]")
    page.wait_for_selector("[data-act=seen]")


def test_unclear_message_asks_one_question(person):
    page = person()
    begin(page)
    tell(page, "I am not feeling well")
    expect(page.locator(".voice h1")).to_have_text(re.compile("hurts"))


def test_two_workers_at_once(person):
    one, two = person(), person()
    join_worker(one, "ravi.k", "Ravi")
    join_worker(two, "asha.w", "Asha")
    ask_dentist(one)
    ask_dentist(two)
    clinic = person("clinic", 1100, 760)
    join_staff(clinic, make_code(person("admin", 1100, 900), "clinic"), "desk.one")
    one.click("[data-act=book]")
    two.click("[data-act=book]")
    expect(clinic.locator(".flight")).to_have_count(2)


def test_reduced_motion_still_works(browser, server):
    context = browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    page = context.new_page()
    page.goto(f"{server.url}/worker")
    to_offer(page)
    context.close()


def test_practice_off_invents_nothing(tmp_path, browser):
    server = Server(tmp_path)
    server.practice = "0"
    server.start()
    try:
        context = browser.new_context(viewport={"width": 390, "height": 844})
        page = context.new_page()
        page.goto(f"{server.url}/worker")
        page.wait_for_selector(".names")
        assert "Practice" not in page.locator("body").inner_text()
        page.click("[data-act=have]")
        page.click("[data-act=fresh]")
        assert page.input_value("#name") == ""
        page.fill("#name", "Ravi")
        page.click("form .go")
        page.click("button[data-id=day]")
        page.click("[data-act=agree]")
        page.fill("#username", "ravi.k")
        page.fill("#pin", PIN)
        page.click("form .go")
        page.click("[data-act=type]")
        assert page.locator(".tries").count() == 0
        page.fill("#words", "I have a cough")
        page.click("form .go")
        expect(page.locator("h1")).to_have_text("Show me your insurance card")
        assert page.locator("[data-act=sample]").count() == 0
        page.set_input_files("#photo-card", str(ROOT / "static" / "icon-192.png"))
        expect(page.locator("#toast")).to_contain_text("I cannot read photos now")  # never an invented card
        assert page.locator(".plastic b").count() == 0
        context.close()
    finally:
        server.stop()


def test_slow_agent_after_a_refusal_is_waited_for(person, server):
    """The phone may look at the exact moment between the refusal and the next offer."""
    page = person()
    to_offer(page)
    held = {"left": 3}

    def hold(route):
        answer = route.fetch()
        state = answer.json()
        if state.get("refusals") and state["status"] == "offered" and held["left"]:
            held["left"] -= 1
            state |= {"status": "open", "offer": None, "options": []}
        route.fulfill(response=answer, json=state)

    page.route(re.compile(r"/cases/[^/]+$"), hold)
    page.click("[data-act=book]")
    page.wait_for_selector(".line.refused", state="attached")
    page.wait_for_selector(".ticket")
    assert held["left"] == 0 and page.locator("h1").inner_text() == "I found a new way"


def test_i_feel_worse(person):
    page = person()
    to_offer(page)
    offer = page.locator(".ticket .where").inner_text()
    page.click("#worse")
    assert page.locator("#sheet .coral").get_attribute("href") == "tel:998"  # calling comes first
    page.click("[data-act=changed]")
    page.click("[data-act=calm]")
    assert page.locator(".ticket .where").inner_text() == offer
    page.click("#worse")
    page.click("[data-act=changed]")
    tell(page, "The pain is stronger than before")
    expect(page.locator("#sheet")).to_contain_text("I can miss things")
    page.click("#sheet .alt")
    assert page.locator(".ticket .where").inner_text() == offer
    page.click("#worse")
    page.click("[data-act=changed]")
    tell(page, "I feel like I will pass out")
    expect(page.locator(".call")).to_be_visible()
    expect(page.locator("#worse")).to_be_hidden()


def test_a_clinic_reply_never_pulls_the_worker_away_from_telling(person):
    page = person()
    to_offer(page)
    page.click("[data-act=book]")
    page.click("#worse")
    page.click("[data-act=changed]")
    page.wait_for_timeout(4500)  # the automatic clinic says no meanwhile
    expect(page.locator(".voice h1")).to_have_text("What has changed?")
    page.click("[data-act=calm]")
    page.wait_for_selector(".ticket")


def test_help_gets_a_question_first(person):
    page = person()
    begin(page)
    assert page.locator(".urgent").get_attribute("href") == "tel:998"
    tell(page, "help")
    expect(page.locator(".voice h1")).to_have_text(re.compile("What hurts"))


def test_four_clinic_nos_say_why(person):
    page, desk = person(), person("clinic", 1100, 760)
    join_staff(desk, make_code(person("admin", 1100, 900), "clinic"), "desk.one")
    join_worker(page, "ravi.k", "Ravi")
    ask_dentist(page)
    for turn in range(4):
        page.wait_for_selector(".ticket")
        page.wait_for_timeout(700)
        page.click("[data-act=book]")
        desk.click(".flight:not(.left) [data-reply=time_gone]")
    expect(page.locator("main .note")).to_contain_text("Clinics said no 4 times")


@pytest.mark.parametrize("missing", ["visit_pack", "leave_request"])
def test_booked_screen_waits_for_the_visit_details(person, missing):
    """The freeze: the details arrived without any new line in the log, and the page kept waiting."""
    page = person()
    to_offer(page)
    held = {"left": 2}

    def hold(route):
        answer = route.fetch()
        state = answer.json()
        if state["status"] == "booked" and held["left"]:
            held["left"] -= 1
            state[missing] = None
        route.fulfill(response=answer, json=state)

    page.route(re.compile(r"/cases/[^/]+$"), hold)
    page.click("[data-act=book]")
    page.wait_for_selector(".line.refused", state="attached")
    page.wait_for_selector(".ticket")
    page.wait_for_timeout(700)
    page.click("[data-act=book]")
    page.wait_for_selector("[data-act=seen]")
    assert held["left"] == 0


def test_page_version_uses_the_same_word_list(browser):
    """The page without a server must stop for the same sentences."""
    import json
    rows = json.loads((ROOT / "data" / "danger_sentences.json").read_text(encoding="utf-8"))["sentences"]
    subprocess.run([sys.executable, str(ROOT / "build_page.py")], check=True, capture_output=True)
    code = (ROOT / "static" / "js" / "practice.js").read_text(encoding="utf-8").replace("export class", "class")
    page = browser.new_page()
    answers = page.evaluate("([code, flags, texts]) => new Function('flags', 'texts', code + '; return texts.map(t => !!danger(t, flags));')(flags, texts)",
                            [code, json.loads((ROOT / "data" / "red_flags.json").read_text(encoding="utf-8")), [r["text"] for r in rows]])
    page.close()
    assert [r["text"] for r, a in zip(rows, answers) if a != r["danger"]] == []


# With keys: the real live path, against stand ins for Groq and Cloudflare

class FakeCloud:
    """Answers like Groq and Cloudflare, and remembers what the app sent."""

    def __init__(self):
        import http.server
        import io
        import json
        import threading
        import wave
        out = io.BytesIO()
        with wave.open(out, "wb") as f:
            f.setnchannels(1), f.setsampwidth(2), f.setframerate(24000), f.writeframes(b"\x10\x00" * 4800)
        self.seen, self.heard, self.down, me = [], "I have tooth pain and I need a dentist", False, self
        card = {"plan_name": "Sandline Basic", "network": "SandNet", "copay": 20, "expiry": "2028-12-31"}

        def think(body):
            words = json.dumps(body)
            if "insurance card" in words:
                return {"content": json.dumps(card)}
            if "safety check" in words:
                return {"content": '{"verdict": "ok", "question": ""}'}
            event = [m for m in body["messages"] if m["role"] == "user"][-1]["content"]
            done = [c["function"]["name"] for m in body["messages"][body["messages"].index([m for m in body["messages"] if m["role"] == "user"][-1]):] for c in m.get("tool_calls", ())]
            if "pressed Yes" in event and not done:
                name, args = "request_booking", {"offer_id": int(event.split("offer_id ")[1].split(".")[0])}
            elif "reply: accept" in event and len(done) < 2:
                name, args = ("make_visit_pack", "draft_leave_request")[len(done)], {}
            elif "search_clinics" not in done and "reply: accept" not in event and "pressed Yes" not in event and "network: none" not in words:
                name, args = "search_clinics", {"kind": "dental"}
            else:
                return {"content": "Please take a photo of your insurance card."}
            return {"content": None, "tool_calls": [{"id": "c1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                me.seen.append((self.path, body))
                if me.down:
                    status, answer = 500, b"{}"
                elif self.path.endswith("transcriptions"):
                    status, answer = 200, json.dumps({"text": me.heard}).encode()
                elif self.path.endswith("speech"):
                    status, answer = 200, out.getvalue()
                else:
                    status, answer = 200, json.dumps({"choices": [{"message": think(json.loads(body)), "finish_reason": "stop"}]}).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(answer)))
                self.end_headers()
                self.wfile.write(answer)

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def paths(self):
        return [p.split("/")[-1] for p, _ in self.seen]


@pytest.fixture
def live(tmp_path):
    """The app with (fake) keys for Groq and Cloudflare, and a browser with a microphone that hears a tone."""
    cloud, server = FakeCloud(), Server(tmp_path)
    keys = {"GROQ_API_KEY": "g", "CLOUDFLARE_API_TOKEN": "c", "CLOUDFLARE_ACCOUNT_ID": "a", "GROQ_BASE": cloud.url, "CLOUDFLARE_BASE": cloud.url, "ANTHROPIC_API_KEY": ""}
    old = {k: os.environ.get(k) for k in keys}
    os.environ.update(keys)
    server.mock = ""
    server.start()
    yield cloud, server
    server.stop()
    for k, v in old.items():
        os.environ.pop(k) if v is None else os.environ.update({k: v})


@pytest.fixture(scope="module")
def talking_browser(browser):
    options = {"executable_path": CHROME} if CHROME else {"channel": "chrome"}
    b = browser.browser_type.launch(args=["--no-sandbox", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"], **options)
    yield b
    b.close()


def live_page(talking_browser, server):
    page = talking_browser.new_context(viewport={"width": 390, "height": 844}, permissions=["microphone"]).new_page()
    page.set_default_timeout(15000)
    page.goto(f"{server.url}/worker")
    return page


def test_live_journey_with_a_real_microphone_and_a_real_photo(live, talking_browser):
    cloud, server = live
    page = live_page(talking_browser, server)
    begin(page)
    page.click(".mic")
    page.wait_for_selector(".mic.live")
    page.wait_for_timeout(1500)
    page.click(".mic", force=True)  # it moves with the voice
    page.wait_for_selector("#words")
    assert page.input_value("#words") == cloud.heard and cloud.paths() == ["transcriptions"]  # Groq listened, not the browser
    assert b"whisper-large-v3" in cloud.seen[0][1] and len(cloud.seen[0][1]) > 3000
    page.click("form .go")
    expect(page.locator("#photo-card")).to_have_count(1)
    expect(page.locator("[data-act=sample]")).to_be_visible()  # both ways are there
    page.set_input_files("#photo-card", str(ROOT / "data" / "sample_card.png"))
    page.wait_for_selector("[data-act=card-yes]")
    assert "Sample reading" not in page.locator("main").inner_text()  # it was really read
    page.click("[data-act=card-yes]")
    page.wait_for_selector(".ticket")
    page.click("[data-act=book]")
    page.wait_for_selector(".line.refused", state="attached")
    page.wait_for_selector(".ticket")
    page.wait_for_timeout(700)
    page.click("[data-act=book]")
    page.wait_for_selector("[data-act=seen]")


def test_voice_service_down_is_not_called_silence(live, talking_browser):
    cloud, server = live
    page = live_page(talking_browser, server)
    begin(page)
    cloud.down = True
    page.click(".mic")
    page.wait_for_selector(".mic.live")
    page.wait_for_timeout(1200)
    page.click(".mic", force=True)
    expect(page.locator("#toast")).to_contain_text("Voice is not working now")
    expect(page.locator("#words")).to_be_visible()


def test_reading_aloud_in_english_is_one_voice_and_can_be_stopped(live, talking_browser):
    cloud, server = live
    page = live_page(talking_browser, server)
    wanted = []
    page.on("request", lambda r: wanted.append(r.url.split("/voice/")[1]) if "/voice/" in r.url else None)
    page.click("button[data-id=hi]")
    page.click("[data-act=listen]")
    expect(page.locator("[data-act=listen]")).to_have_class(re.compile("talking"))
    page.wait_for_timeout(600)
    assert "hi/list.json" in wanted and sum(w.endswith(".mp3") for w in wanted) == 2 and "speech" not in cloud.paths()
    page.click("[data-act=listen]")
    expect(page.locator("[data-act=listen]")).not_to_have_class(re.compile("talking"))
    page.reload()
    begin(page)
    page.click("[data-act=type]")
    page.fill("#words", "My ear has been sore for two days")
    page.click("[data-act=listen]")
    page.wait_for_timeout(300)
    assert page.locator("#words").count() == 1
    page.click("[data-act=back], [data-act=again]")
    page.click(".mic")
    page.wait_for_selector(".mic.live")
    page.wait_for_timeout(1200)
    page.click(".mic", force=True)
    page.wait_for_selector("#words")
    wanted.clear()
    page.click("[data-act=listen]")
    page.wait_for_timeout(1500)
    assert cloud.paths().count("speech") >= 2 and not [w for w in wanted if w.endswith(".mp3")]  # the question and the worker's words, both by Groq
    cloud.down = True
    page.click("[data-act=again]")
    page.click("[data-act=listen]")
    page.wait_for_timeout(1500)
    assert [w for w in wanted if w.endswith(".mp3")]  # Groq is gone: the recordings still speak


@pytest.mark.parametrize("where", ["name", "words"])
def test_read_aloud_never_sends_a_form(person, where):
    page = person()
    page.click("button[data-id=en]")
    if where == "words":
        page.fill("#name", "Ravi")
        page.click("form .go")
        page.click("button[data-id=day]")
        page.click("[data-act=agree]")
        page.click("[data-act=type]")
        page.fill("#words", "I have a cough")
    for _ in range(3):
        page.click("[data-act=listen]")
        page.wait_for_timeout(250)
    expect(page.locator("#name" if where == "name" else "#words")).to_be_visible()
    assert page.evaluate("[...document.querySelectorAll('form button')].filter(b => b.type === 'submit').length") == 1
    page.locator("#name").press("Enter") if where == "name" else page.click("form .go")
    page.wait_for_selector("button[data-id=day]" if where == "name" else "[data-act=sample]")


def test_the_best_voice_is_chosen_not_the_first(browser):
    code = (ROOT / "static" / "js" / "ui.js").read_text(encoding="utf-8")
    code = code[code.index("export function bestVoice"):code.index("async function phoneVoice")].replace("export ", "")
    page = browser.new_page()
    pick = lambda names, lang: page.evaluate("([code, names, lang]) => { const LANGS = {en: {voice: 'en-GB'}, hi: {voice: 'hi-IN'}, ur: {voice: 'ur-PK'}};"
                                            " return new Function('LANGS', 'v', 'l', code + '; return bestVoice(v, l)?.name || null')(LANGS, names.map(n => ({name: n[0], lang: n[1]})), lang); }", [code, names, lang])
    windows = [["Microsoft David", "en-US"], ["Microsoft Zira", "en-US"], ["Google UK English Female", "en-GB"], ["Microsoft Swara Online (Natural)", "hi-IN"]]
    assert pick(windows, "en") == "Google UK English Female" and pick(windows, "hi") == "Microsoft Swara Online (Natural)"
    assert pick(windows, "ur") is None  # an English voice must never read Urdu
    page.close()


def test_viewers_can_switch_between_phone_and_full_screen(person):
    page = person(width=1280, height=800)
    size = lambda: page.evaluate("(({width, height}) => [Math.round(width), Math.round(height)])(document.querySelector('#stage').getBoundingClientRect())")
    assert size() == [390, 756]  # a wide screen starts with the phone
    to_offer(page)
    offer = page.locator(".ticket .where").inner_text()
    page.click("#steps")  # the panel beside the app is closed first
    page.click("#view[data-next=wide]")
    assert size() == [1280, 800] and page.locator(".ticket .where").inner_text() == offer  # the same case goes on
    page.reload()
    page.wait_for_selector(".ticket")
    assert size() == [1280, 800]  # remembered
    page.click("#view[data-next=phone]")
    page.wait_for_timeout(900)
    box = page.locator(".ticket").bounding_box()
    assert 445 <= box["x"] and box["x"] + box["width"] <= 835  # inside the phone
    small = person()
    expect(small.locator("#view")).to_be_hidden()  # a real phone needs no switch


def test_agent_steps_show_every_decision_and_can_be_switched_off(person):
    page = person(width=1440, height=900)
    expect(page.locator("#trace")).to_be_visible()
    to_offer(page)
    steps = page.locator("#trace")
    for text in ("I have tooth pain", "Word list: no danger words", "Emergency? No", "search_clinics(", "Clinics compared", "Offer shown"):
        expect(steps).to_contain_text(text)
    assert page.locator("#trace .rank").last.locator("li").count() == 3
    page.click("[data-act=book]")
    expect(steps).to_contain_text("Said no: that time is gone", timeout=15000)
    page.wait_for_selector(".ticket")
    page.click("#view")
    expect(steps).to_be_visible()  # also in full screen, beside the app and not over it
    a, b = steps.bounding_box(), page.locator("#stage").bounding_box()
    assert a["x"] + a["width"] <= b["x"]
    page.click("#steps")
    expect(steps).to_be_hidden()
    page.reload()
    page.wait_for_selector(".ticket")
    expect(steps).to_be_hidden()  # remembered
    small = person()
    expect(small.locator("#trace")).to_be_hidden()  # on a real phone it is closed until asked for
    small.click("#steps")
    expect(small.locator("#trace")).to_be_visible()
