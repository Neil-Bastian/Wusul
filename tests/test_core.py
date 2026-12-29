import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

import db
import tools

NOW = datetime(2026, 3, 10, 6, 0)


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setenv("WUSUL_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("PRACTICE", "1")


def new_case(**fields):
    fields = {"language": "hi", "network": "SandNet", "shift_start": "08:00", "shift_end": "17:00", **fields}
    return db.create_case(**fields)["id"]


def offered(case_id):
    offer = tools.search_clinics(case_id, now=NOW)[0]
    tools.make_offer(case_id, offer["id"], now=NOW)
    return offer


def requested(case_id):
    offer = offered(case_id)
    tools.approve_offer(case_id, offer["id"], now=NOW)
    tools.request_booking(case_id, offer["id"], now=NOW)
    return offer


def clinic(cid, **fields):
    return {"id": cid, "name": cid, "area": "A", "networks": ["SandNet"], "copay": 20, "fare": 5,
            "travel_min": 20, "languages": ["en", "hi"], "slots": ["2026-03-10T19:00"], **fields}


# Shifts

@pytest.mark.parametrize("slot, expected", [
    ("2026-03-10T10:00", 60),  # middle of the shift
    ("2026-03-10T19:00", 0),
    ("2026-03-10T06:00", 0),   # back at 07:05
    ("2026-03-10T07:00", 60),  # back after the shift starts
    ("2026-03-10T17:20", 60), ("2026-03-10T17:30", 0),   # leaves exactly at 17:00
    ("2026-03-10T17:10", 60),
])
def test_day_shift(slot, expected):
    assert tools.lost_pay("08:00", "17:00", slot, 20) == expected


@pytest.mark.parametrize("slot, expected", [
    ("2026-03-10T23:00", 60),
    ("2026-03-11T02:00", 60),  # after midnight, shift began the day before
    ("2026-03-10T05:00", 60),
    ("2026-03-10T10:00", 0),
    ("2026-03-10T19:00", 0),   # back at 20:05, shift starts 22:00
    ("2026-03-10T21:00", 60),
    ("2026-03-10T23:59", 60),
])
def test_night_shift(slot, expected):
    assert tools.lost_pay("22:00", "06:00", slot, 20) == expected


def test_slots_keep_their_date():
    assert tools.lost_pay("22:00", "06:00", "2026-03-11T06:30", 20) == 0
    slots = tools.load_clinics(NOW.date())[0]["slots"]
    assert {s[:10] for s in slots} == {"2026-03-10", "2026-03-11", "2026-03-12", "2026-03-13"}


# Ranking

def test_data_shape():
    clinics = tools.load_clinics()
    assert len(clinics) == 30
    assert len({c["id"] for c in clinics}) == len({c["name"] for c in clinics}) == 30
    fields = {"id", "name", "area", "networks", "copay", "fare", "travel_min", "languages", "slots", "services"}
    assert all(set(c) == fields and "general" in c["services"] for c in clinics)
    for plan in tools.load_plans():
        assert sum(plan["network"] in c["networks"] for c in clinics) >= 5
        assert sum(plan["network"] in c["networks"] and "dental" in c["services"] for c in clinics) >= 5


def test_network_filter():
    clinics = [clinic("in"), clinic("out", networks=["PalmNet"], copay=0, fare=0)]
    assert [o["clinic_id"] for o in tools.rank_offers(clinics, "SandNet", "hi", now=NOW)] == ["in"]
    case = new_case(network="PalmNet")
    by_id = {c["id"]: c for c in tools.load_clinics()}
    offers = tools.search_clinics(case, now=NOW)
    assert len(offers) == 3
    assert all("PalmNet" in by_id[o["clinic_id"]]["networks"] for o in offers)


def test_language_penalty_and_score():
    clinics = [clinic("no", languages=["en"], copay=10), clinic("yes")]
    first, second = tools.rank_offers(clinics, "SandNet", "hi", "08:00", "17:00", now=NOW)
    assert (first["clinic_id"], first["cost"]["score"]) == ("yes", 29.0)
    assert second["cost"]["language_penalty"] == 15
    assert second["cost"]["score"] == 10 + 5 + 0 + 15 + 4
    assert first["reason"] and "\n" not in first["reason"]


def test_top_three_lowest_first_and_no_past_slots():
    offers = tools.search_clinics(new_case(), now=NOW)
    scores = [o["cost"]["score"] for o in offers]
    assert len(offers) == 3 and scores == sorted(scores)
    assert all(tools.visit_window(o["slot"], o["travel_min"])[0] > NOW for o in offers)
    late = NOW.replace(hour=23)
    assert all(o["slot"] > "2026-03-10T23" for o in tools.search_clinics(new_case(), now=late))


# Approval

def test_booking_blocked_without_approval():
    case = new_case()
    first, second = tools.search_clinics(case, now=NOW)[:2]
    with pytest.raises(tools.ToolError):
        tools.request_booking(case, first["id"], now=NOW)
    tools.make_offer(case, first["id"], now=NOW)
    with pytest.raises(tools.ToolError):
        tools.request_booking(case, first["id"], now=NOW)
    with pytest.raises(tools.ToolError):
        tools.approve_offer(case, second["id"], now=NOW)  # not the one on screen
    tools.approve_offer(case, first["id"], now=NOW)
    with pytest.raises(tools.ToolError):
        tools.request_booking(case, second["id"], now=NOW)
    assert tools.request_booking(case, first["id"], now=NOW)["status"] == "requested"
    with pytest.raises(tools.ToolError):
        tools.request_booking(case, first["id"], now=NOW)
    assert [o["id"] for o in db.list_offers(status="requested")] == [first["id"]]


def test_new_offer_drops_old_approval():
    case = new_case()
    first, second = tools.search_clinics(case, now=NOW)[:2]
    tools.make_offer(case, first["id"], now=NOW)
    tools.approve_offer(case, first["id"], now=NOW)
    tools.make_offer(case, second["id"], now=NOW)
    with pytest.raises(tools.ToolError):
        tools.request_booking(case, first["id"], now=NOW)


def test_offer_of_another_case_or_passed_time():
    a, b = new_case(), new_case()
    offer = offered(a)
    with pytest.raises(tools.ToolError):
        tools.make_offer(b, offer["id"], now=NOW)
    tools.approve_offer(a, offer["id"], now=NOW)
    with pytest.raises(tools.ToolError):
        tools.request_booking(a, offer["id"], now=NOW + timedelta(days=9))


def test_escalated_case_cannot_book():
    case = new_case()
    offer = offered(case)
    tools.approve_offer(case, offer["id"], now=NOW)
    tools.escalate_to_human(case, "test")
    for action in (tools.request_booking, tools.approve_offer, tools.make_offer):
        with pytest.raises(tools.ToolError):
            action(case, offer["id"], now=NOW)
    with pytest.raises(tools.ToolError):
        tools.search_clinics(case, now=NOW)


def test_escalation_withdraws_pending_request():
    case = new_case()
    offer = requested(case)
    tools.escalate_to_human(case, "test")
    assert db.list_offers(status="requested") == []
    with pytest.raises(tools.ToolError):
        tools.clinic_reply(offer["id"], "accept")


# Clinic replies and replanning

def test_accept_books():
    case = new_case()
    offer = requested(case)
    assert tools.clinic_reply(offer["id"], "accept")["status"] == "accepted"
    assert db.get_case(case)["booked_offer_id"] == offer["id"]
    with pytest.raises(tools.ToolError):
        tools.clinic_reply(offer["id"], "time_gone")


@pytest.mark.parametrize("reply", ["time_gone", "plan_not_accepted"])
def test_refused_offers_excluded(reply):
    case = new_case()
    first = requested(case)
    tools.clinic_reply(first["id"], reply)
    again = tools.search_clinics(case, now=NOW)
    assert again
    pairs = [(o["clinic_id"], o["slot"]) for o in again]
    assert (first["clinic_id"], first["slot"]) not in pairs
    if reply == "plan_not_accepted":
        assert first["clinic_id"] not in [c for c, _ in pairs]
    assert first["clinic"] in again[0]["reason"]  # explains why
    for action in (tools.make_offer, tools.request_booking):
        with pytest.raises(tools.ToolError):
            action(case, first["id"], now=NOW)


def test_time_gone_keeps_other_times_at_that_clinic():
    clinics = [clinic("a", slots=["2026-03-10T19:00", "2026-03-10T20:00"])]
    left = tools.rank_offers(clinics, "SandNet", "hi", refused_slots={("a", "2026-03-10T19:00")}, now=NOW)
    assert [o["slot"] for o in left] == ["2026-03-10T20:00"]
    assert tools.rank_offers(clinics, "SandNet", "hi", refused_clinics={"a"}, now=NOW) == []


def test_nothing_left_escalates():
    case = new_case(network="NoSuchNet")
    assert tools.search_clinics(case, now=NOW) == []
    assert db.get_case(case)["escalated"]


# Employer and database

def test_employer_only_three_fields():
    new_case()
    totals = tools.employer_totals()
    assert totals == {"month": db.finished_months(1)[0], "completed_visits": 41, "workers_covered": 180}
    db.add_completed_visit()
    assert tools.employer_totals() == totals  # the running month is never shown
    with pytest.raises(tools.ToolError):
        tools.employer_totals(db.current_month())


def test_employer_reads_only_monthly_totals(monkeypatch):
    for name in ("get_case", "list_offers", "list_messages", "list_activity", "get_offer"):
        monkeypatch.setattr(db, name, lambda *a, **k: pytest.fail("employer read case data"))
    assert set(tools.employer_totals()) == {"month", "completed_visits", "workers_covered"}


def test_small_totals_hidden():
    for count in range(1, 10):
        db.add_completed_visit("2020-01")
        assert tools.employer_totals("2020-01")["completed_visits"] == "Not enough visits to report"
    db.add_completed_visit("2020-01")
    assert tools.employer_totals("2020-01")["completed_visits"] == 10


def test_delete_case_removes_everything():
    case, other = new_case(), new_case()
    for c in (case, other):
        db.add_message(c, "user", "hello")
        db.log_activity(c, "get_case", "ok")
        tools.search_clinics(c, now=NOW)
    db.delete_case(case)
    assert db.get_case(case) is None
    assert db.list_messages(case) == db.list_offers(case) == db.list_activity(case) == []
    assert db.get_case(other) and db.list_messages(other) and db.list_offers(other) and db.list_activity(other)
    assert new_case() > other  # ids are not reused


# Safety word list

DANGER = {
    "chest_pain": {
        "en": ["I have chest pain", "My chest is very tight!", "there is a crushing pressure in my chest"],
        "hi": ["मेरे सीने में बहुत तेज़ दर्द हो रहा है", "छाती में भारीपन है", "mere seene mein bahut tez dard ho raha hai",
               "Chhati me dard hai.", "sine mai dard"],
        "ur": ["میرے سینے میں شدید درد ہے", "چھاتی میں دباؤ محسوس ہو رہا ہے", "seenay... seene main dard hai",
               "mujhe dil ka daura"],
    },
    "breathing": {
        "en": ["I can't breathe", "I’m having trouble breathing.", "short of breath since morning"],
        "hi": ["मुझे साँस नहीं आ रही", "सांस लेने में तकलीफ़ है", "saans nahi aa rahi", "Sans lene me dikkat ho rahi hai",
               "mera dam ghut raha hai"],
        "ur": ["مجھے سانس نہیں آ رہی", "سانس لینے میں دشواری ہے", "saans lene mein mushkil hai", "sans phool rahi hai"],
    },
    "stroke": {
        "en": ["his face is drooping", "one side of my body is numb", "slurred speech suddenly"],
        "hi": ["उसका मुँह टेढ़ा हो गया है", "शरीर की एक तरफ सुन्न है", "uska muh tedha ho gaya", "awaaz ladkhada rahi hai"],
        "ur": ["ابو کو فالج ہو گیا ہے", "منہ ٹیڑھا ہو گیا ہے", "ek taraf kamzori aa gayi", "woh bol nahi pa raha"],
    },
    "bleeding": {
        "en": ["heavy bleeding from my leg", "the bleeding won't stop", "I am vomiting blood"],
        "hi": ["बहुत खून बह रहा है", "खून रुक नहीं रहा", "bahut khoon beh raha hai", "khoon band nahin ho raha"],
        "ur": ["بہت خون بہہ رہا ہے", "خون رک نہیں رہا", "khoon ruk nahi raha", "khoon ki ulti hui"],
    },
    "fainting": {
        "en": ["my friend fainted", "he is unconscious", "I passed out at work"],
        "hi": ["वो बेहोश हो गया", "चक्कर खाकर गिर गया", "mera dost behosh ho gaya", "chakkar aaya aur gir gaya"],
        "ur": ["وہ بے ہوش ہو گیا ہے", "میں بیہوش ہو گئی تھی", "woh be-hosh hai", "usko daura pad gaya"],
    },
    "severe_injury": {
        "en": ["I fell from the scaffolding", "I think my leg is broken, the bone broke", "deep cut on my hand",
               "there was an accident"],
        "hi": ["मेरी हड्डी टूट गई", "वो छत से गिर गया", "meri haddi toot gayi hai", "seedhi se gir gaya",
               "current lag gaya"],
        "ur": ["میری ہڈی ٹوٹ گئی ہے", "وہ چھت سے گر گیا", "sar pe gehri chot lagi", "حادثہ ہو گیا ہے"],
    },
    "heat_stroke": {
        "en": ["I think it is heat stroke", "heatstroke", "he collapsed in the sun"],
        "hi": ["उसे लू लग गई है", "गर्मी से चक्कर आ रहे हैं", "mujhe loo lag gayi", "garmi se behosh"],
        "ur": ["اسے لو لگ گئی ہے", "دھوپ میں چکر آ رہے ہیں", "dhoop mein chakkar aa raha hai", "ہیٹ اسٹروک"],
    },
    "self_harm": {
        "en": ["I want to die", "I have been thinking about suicide", "I might hurt myself", "I don't want to live"],
        "hi": ["मैं मरना चाहता हूँ", "आत्महत्या के ख्याल आते हैं", "main marna chahta hoon", "mai jeena nahi chahti",
               "khud ko khatam kar lunga"],
        "ur": ["میں مرنا چاہتی ہوں", "خودکشی کا خیال آتا ہے", "میں جینا نہیں چاہتا", "khudkushi karne ka dil karta hai",
               "apni jaan de dunga"],
    },
}


@pytest.mark.parametrize("category, language, text",
                         [(c, l, t) for c, langs in DANGER.items() for l, texts in langs.items() for t in texts])
def test_red_flags(category, language, text):
    found = tools.check_danger(text)
    # Some sentences fit two dangers (collapsing in the sun); any flag stops the case.
    if category in ("heat_stroke", "fainting"):
        assert found in ("heat_stroke", "fainting")
    else:
        assert found == category


@pytest.mark.parametrize("text", [
    "headache", "I have a headache", "tooth pain", "my tooth hurts a lot", "fever", "I have fever since yesterday",
    "back pain", "my back is aching", "stomach pain and cough", "I need a blood test", "my knee hurts",
    "सिर दर्द है", "मेरे सिर में बहुत दर्द है", "दांत में दर्द है", "मुझे बुखार है", "कमर में दर्द है", "पीठ दर्द",
    "sir dard hai", "mere sar mein bahut dard hai", "daant mein dard hai", "mujhe bukhar hai", "kamar dard",
    "peeth mein dard ho raha hai", "pet me dard aur khansi", "khoon ki jaanch karani hai",
    "سر میں درد ہے", "دانت میں درد ہے", "مجھے بخار ہے", "کمر میں درد ہے", "پیٹھ میں درد",
    "sar dard aur bukhar", "",
    "sir dard se phat raha hai", "सिर दर्द से फट रहा है", "سر درد سے پھٹ رہا ہے",
])
def test_no_false_alarm(text):
    assert tools.check_danger(text) is None


def test_normalise_variants():
    assert tools.normalise("SAANS,  Nahin!!") == "sans nahi"
    assert tools.normalise("سينے") == tools.normalise("سینے")  # Arabic and Urdu yeh
    assert tools.normalise("साँस") == tools.normalise("सांस")


@pytest.mark.parametrize("language, script", [("en", "Call"), ("hi", "कॉल"), ("ur", "کال")])
def test_safety_check_stops_the_case(language, script):
    case = new_case(language=language)
    offer = offered(case)
    message = tools.safety_check(case, "chest pain")
    assert "998" in message and script in message
    assert db.get_case(case)["escalated"]
    with pytest.raises(tools.ToolError):
        tools.approve_offer(case, offer["id"], now=NOW)
    assert tools.safety_check(new_case(), "tooth pain") is None


@pytest.mark.parametrize("text", [
    "He is shaking and can't talk", "My friend's eyes are not opening", "There is blood coming from his head",
    "वह बात नहीं कर पा रहा", "उसके सिर से खून आ रहा है", "वह आँखें नहीं खोल रहा", "uske sar se khoon aa raha hai",
    "وہ جواب نہیں دے رہا اور آنکھیں نہیں کھول رہا", "اس کے سر سے خون آ رہا ہے", "وہ بات نہیں کر پا رہا"])
def test_unresponsive_and_head_bleeding_are_flagged(text):
    assert tools.check_danger(text)


@pytest.mark.parametrize("text", [
    "The clinic is not answering the phone", "I have a headache, can I talk to a doctor", "I need a blood test",
    "Hello sir, khoon ki jaanch karani hai", "मेरे सिर में दर्द है", "मेरी आँख में खुजली है", "سر، مجھے خون کا ٹیسٹ کروانا ہے"])
def test_ordinary_messages_near_those_words_are_not_flagged(text):
    assert not tools.check_danger(text)


SENTENCES = json.loads((Path(tools.__file__).parent / "data" / "danger_sentences.json").read_text(encoding="utf-8"))["sentences"]


@pytest.mark.parametrize("row", SENTENCES, ids=lambda r: f"{r['set']} {r['lang']} {r['text'][:30]}")
def test_every_saved_sentence(row):
    assert bool(tools.check_danger(row["text"])) == row["danger"]


def test_finished_months_never_hold_the_running_one(monkeypatch):
    monkeypatch.setattr(db, "now", lambda: datetime(2027, 1, 1, 0, 5))
    assert db.finished_months()[-1] == "2026-12" and db.finished_months()[0] == "2026-01" and len(db.finished_months()) == 12
