"""Tool functions, ranking and the word-list safety check. No AI calls here."""
import itertools
import json
import re
import unicodedata
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path

import db

DATA = Path(__file__).parent / "data"
VISIT_MIN = 45
LEAVE_EARLY_MIN = 10  # so he is there before his time, and the lost pay rule counts it too
LOST_PAY = 60
LANGUAGE_PENALTY = 15
MAX_CLINIC_NOS = 4  # after this many clinics say no, a person takes over
CLINIC_REPLIES = ("accept", "time_gone", "plan_not_accepted")


class ToolError(ValueError):
    """A rule stopped the action. The message is safe to show to the agent."""


def _read(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def load_plans():
    return _read("plans.json")


def load_clinics(today=None):
    """Clinics with their relative slots (day offset + time) turned into dates."""
    today = today or db.now().date()
    if db.practice():
        clinics = _read("clinics.json")
    else:  # the normal app knows only the clinics the admin added
        clinics = [{**c, "slots": [{"day": d, "time": t} for d in range(4) for t in c["times"]]} for c in db.list_clinics()]
    for c in clinics:
        c["slots"] = sorted(f"{today + timedelta(days=s['day'])}T{s['time']}" for s in c["slots"])
    return clinics


# Ranking

def visit_window(slot, travel_min):
    """(leave, back): the time away for a visit, travel both ways and ten minutes to spare included."""
    start = datetime.fromisoformat(slot) if isinstance(slot, str) else slot
    travel = timedelta(minutes=travel_min)
    return start - travel - timedelta(minutes=LEAVE_EARLY_MIN), start + timedelta(minutes=VISIT_MIN) + travel


def lost_pay(shift_start, shift_end, slot, travel_min):
    """AED 60 if the time away overlaps any shift, else 0. Shift times are "HH:MM", repeated daily."""
    if not shift_start or not shift_end:
        return 0
    leave, back = visit_window(slot, travel_min)
    begin, end = time.fromisoformat(shift_start), time.fromisoformat(shift_end)
    day = leave.date() - timedelta(days=1)  # yesterday's night shift may still be running
    while day <= back.date():
        on = datetime.combine(day, begin)
        off = datetime.combine(day + timedelta(days=1) if end <= begin else day, end)
        if leave < off and on < back:
            return LOST_PAY
        day += timedelta(days=1)
    return 0


def _offer(clinic, slot, language, shift_start, shift_end):
    speaks = language in clinic["languages"]
    cost = {
        "copay": clinic["copay"],
        "fare": clinic["fare"],
        "lost_pay": lost_pay(shift_start, shift_end, slot, clinic["travel_min"]),
        "language_penalty": 0 if speaks else LANGUAGE_PENALTY,
        "travel_penalty": round(0.2 * clinic["travel_min"], 2),
    }
    cost["score"] = round(sum(cost.values()), 2)
    reason = (f"AED {clinic['copay'] + clinic['fare']} to pay (co-pay + fare), {clinic['travel_min']} min away, "
              f"{'no lost pay' if not cost['lost_pay'] else 'overlaps your shift'}, "
              f"{'speaks your language' if speaks else 'does not speak your language'}.")
    return {"clinic_id": clinic["id"], "clinic": clinic["name"], "area": clinic["area"], "slot": slot,
            "travel_min": clinic["travel_min"], "copay": clinic["copay"], "fare": clinic["fare"],
            "speaks_language": speaks, "cost": cost, "reason": reason}


def rank_offers(clinics, network, language, shift_start=None, shift_end=None,
                refused_clinics=(), refused_slots=(), now=None, limit=3):
    """Best slot per covered clinic, lowest score first. refused_slots holds (clinic_id, slot) pairs."""
    now = now or db.now()
    best = []
    for c in clinics:
        if network.casefold() not in (n.casefold() for n in c["networks"]) or c["id"] in refused_clinics:
            continue
        options = [_offer(c, s, language, shift_start, shift_end) for s in c["slots"]
                   if (c["id"], s) not in refused_slots and visit_window(s, c["travel_min"])[0] > now]
        if options:
            best.append(min(options, key=lambda o: (o["cost"]["score"], o["slot"])))
    return sorted(best, key=lambda o: (o["cost"]["score"], o["slot"], str(o["clinic_id"])))[:limit]


# Case tools

def _case(case_id):
    case = db.get_case(case_id)
    if not case:
        raise ToolError("No such case")
    return case


def _open_case(case_id):
    case = _case(case_id)
    if case["escalated"]:
        raise ToolError("This case is with a human; booking is blocked")
    if case["status"] in ("requested", "booked", "completed"):
        raise ToolError(f"Not possible while the case is {case['status']}")
    return case


def _excluded(case):
    clinics = {r["clinic_id"] for r in case["refusals"] if r["reply"] in ("plan_not_accepted", "declined")}
    slots = {(r["clinic_id"], r["slot"]) for r in case["refusals"] if r["reply"] == "time_gone"}
    return clinics, slots


def _usable_offer(case, offer_id, now=None):
    """The offer, if it belongs to this case, was not refused and can still be reached."""
    offer = db.get_offer(offer_id)
    if not offer or offer["case_id"] != case["id"]:
        raise ToolError("No such offer for this case")
    clinics, slots = _excluded(case)
    if offer["clinic_id"] in clinics or (offer["clinic_id"], offer["slot"]) in slots:
        raise ToolError("That clinic or time was refused")
    if visit_window(offer["slot"], offer["travel_min"])[0] <= (now or db.now()):
        raise ToolError("That time has passed; search again")
    return offer


KINDS = ("general", "dental", "specialist")


@lru_cache
def _visit_words():
    words = _read("visit_words.json")
    return {kind: [normalise(term).split() for term in words[kind]] for kind in ("dental", "specialist")}


def asked_kind(text):
    """What kind of doctor the worker named, or None. Two word terms may have one word between them."""
    words = normalise(text or "").split()
    for kind in ("specialist", "dental"):
        for term in _visit_words()[kind]:
            for i in range(len(words)):
                near = words[i:i + len(term) + (len(term) > 1)]
                if near and near[0] == term[0] and all(w in near for w in term):
                    return kind
    return None


def unclear(text):
    """Too little to act on: a bare call for help, one or two words, or a known vague sentence. Scripted mode uses this."""
    said = normalise(text or "")
    words = [w for w in said.split() if w not in _vague()[0]]
    return any(f" {v} " in f" {said} " for v in _vague()[1]) or (len(words) <= 2 and not asked_kind(text))


@lru_cache
def _vague():
    words = _read("visit_words.json")
    return frozenset(normalise(w) for w in words["filler"]), [normalise(v) for v in words["unclear"]]


def search_clinics(case_id, now=None, kind=None):
    """Save and return the top 3 offers. Escalates and returns [] if nothing is left.
    General doctor first: basic plans do not pay for a specialist without a referral from one."""
    case = _open_case(case_id)
    if case["visit_kind"] != "general" or kind not in KINDS:
        kind = case["visit_kind"]
    first = kind == "specialist"
    case = db.update_case(case_id, visit_kind=kind, gp_first=first)
    service = "general" if first else kind
    if not case["network"]:
        raise ToolError("The insurance network is not confirmed yet")
    now = now or db.now()
    clinics, slots = _excluded(case)
    known = load_clinics(now.date())
    if not known:
        db.update_case(case_id, no_clinics=True)
        escalate_to_human(case_id, "No clinics have been added yet")
        return []
    offers = rank_offers([c for c in known if service in c.get("services", ["general"])], case["network"], case["language"],
                         case["shift_start"], case["shift_end"], clinics, slots, now, limit=None)
    # A clinic that has just said no goes behind the others, so the worker is not refused twice by the same place.
    said_no = {r["clinic_id"] for r in case["refusals"]}
    offers = sorted(offers, key=lambda o: o["clinic_id"] in said_no)[:3]
    if not offers:
        escalate_to_human(case_id, "No covered clinic times are left")
        return []
    if case["refusals"]:
        last = case["refusals"][-1]
        why = {"time_gone": f"{last['clinic']} said that time is gone.",
               "plan_not_accepted": f"{last['clinic']} did not accept your plan.",
               "declined": f"You said no to {last['clinic']}."}[last["reply"]]
        for o in offers:
            o["reason"] = f"{why} {o['reason']}"
    return [db.save_offer(case_id, o) for o in offers]


def make_offer(case_id, offer_id, now=None):
    """Show one offer to the worker and wait for a yes. Any earlier approval is dropped."""
    case = _open_case(case_id)
    offer = _usable_offer(case, offer_id, now)
    for old in db.list_offers(case_id):
        if old["status"] in ("shown", "approved"):
            db.set_offer_status(old["id"], "found")
    db.set_offer_status(offer["id"], "shown")
    db.update_case(case_id, shown_offer_id=offer["id"], approved_offer_id=None, status="offered")
    return db.get_offer(offer["id"])


def approve_offer(case_id, offer_id, now=None):
    """The worker's yes. Call this only from the worker's own action, never as an AI tool."""
    case = _open_case(case_id)
    offer = _usable_offer(case, offer_id, now)
    if case["shown_offer_id"] != offer["id"] or not db.set_offer_status(offer["id"], "approved", "shown"):
        raise ToolError("Only the offer on screen can be approved")
    db.update_case(case_id, approved_offer_id=offer["id"])
    return db.get_offer(offer["id"])


def request_booking(case_id, offer_id, now=None):
    """Send the approved offer to the clinic desk."""
    case = _open_case(case_id)
    offer = _usable_offer(case, offer_id, now)
    if case["approved_offer_id"] != offer["id"] or not db.set_offer_status(offer["id"], "requested", "approved"):
        raise ToolError("The worker has not approved this offer")
    db.update_case(case_id, status="requested", requests=case["requests"] + 1)
    return db.get_offer(offer["id"])


def decline_offer(case_id, offer_id):
    """The worker's no. Call this only from the worker's own action. That clinic is not offered again."""
    case = _open_case(case_id)
    offer = db.get_offer(offer_id)
    if not offer or offer["case_id"] != case["id"] or case["shown_offer_id"] != offer["id"] \
            or not db.set_offer_status(offer["id"], "refused", "shown"):
        raise ToolError("Only the offer on screen can be declined")
    refusal = {"clinic_id": offer["clinic_id"], "clinic": offer["clinic"], "slot": offer["slot"], "reply": "declined"}
    db.update_case(case_id, status="open", refusals=case["refusals"] + [refusal],
                   shown_offer_id=None, approved_offer_id=None)
    return offer


# After booking

DOSE_TIMES = {1: ["08:00"], 2: ["08:00", "20:00"], 3: ["08:00", "14:00", "20:00"],
              4: ["07:00", "12:00", "17:00", "22:00"]}
LANGUAGE_NAMES = {"en": {"en": "English"}, "hi": {"en": "Hindi", "own": "हिंदी"}, "ur": {"en": "Urdu", "own": "اردو"}}
PHRASES = {
    "en": ["Hello, I have a booking at {time}. My name is {name}.", "Here is my insurance card.",
           "Please speak slowly. My language is {language}."],
    "hi": ["नमस्ते, मेरी {time} बजे की बुकिंग है। मेरा नाम {name} है।", "यह मेरा बीमा कार्ड है।",
           "कृपया धीरे बोलिए। मेरी भाषा {language} है।"],
    "ur": ["السلام علیکم، میری {time} بجے کی بکنگ ہے۔ میرا نام {name} ہے۔", "یہ میرا انشورنس کارڈ ہے۔",
           "براہ کرم آہستہ بولیں۔ میری زبان {language} ہے۔"],
}
BRING = {
    "en": ["Your insurance card", "Your ID card", "AED {money} for the co-pay and fare"],
    "hi": ["अपना बीमा कार्ड", "अपना पहचान पत्र", "को-पे और किराए के लिए AED {money}"],
    "ur": ["اپنا انشورنس کارڈ", "اپنا شناختی کارڈ", "کو-پے اور کرائے کے لیے AED {money}"],
}


def _booked(case_id):
    case = _case(case_id)
    if case["status"] not in ("booked", "completed") or not case["booked_offer_id"]:
        raise ToolError("The clinic has not accepted a booking yet")
    offer = db.get_offer(case["booked_offer_id"])
    leave, back = visit_window(offer["slot"], offer["travel_min"])
    return case, offer, leave, back


def make_visit_pack(case_id):
    case, offer, leave, _ = _booked(case_id)
    lang = case["language"]
    values = {"time": offer["slot"][11:16], "name": case["name"], "money": offer["copay"] + offer["fare"]}
    own = {**values, "language": LANGUAGE_NAMES[lang].get("own", LANGUAGE_NAMES[lang]["en"])}
    english = {**values, "language": LANGUAGE_NAMES[lang]["en"]}

    def both(table):
        return [{"own": a.format(**own), "en": b.format(**english)} for a, b in zip(table[lang], table["en"])]

    pack = {"clinic": offer["clinic"], "area": offer["area"], "slot": offer["slot"],
            "leave_by": leave.isoformat(timespec="minutes"), "bring": both(BRING), "phrases": both(PHRASES)}
    db.update_case(case_id, visit_pack=pack)
    return pack


def draft_leave_request(case_id):
    """Only name, date and time away. Never the clinic, symptom or reason."""
    case, _, leave, back = _booked(case_id)
    request = {"name": case["name"], "date": leave.date().isoformat(),
               "from": leave.strftime("%H:%M"), "to": back.strftime("%H:%M")}
    request["text"] = ("Leave request\nName: {name}\nDate: {date}\nTime away: {from} to {to}").format(**request)
    db.update_case(case_id, leave_request=request)
    return request


def make_med_schedule(case_id):
    """Only from prescription data the worker confirmed. Names and doses are copied as they are."""
    case = _case(case_id)
    rx = case["rx"]
    if case["med_schedule"]:  # confirming a new prescription clears it first
        return case["med_schedule"]
    if not rx:
        raise ToolError("There is no confirmed prescription")
    if not readable_prescription(rx):
        raise ToolError("The prescription is not fully readable; ask the pharmacist")
    today = db.now().date()
    days = [m["days"] for m in rx["medicines"] if m["days"] > 0]
    schedule = {
        "start_date": today.isoformat(),
        "created": db.now().isoformat(timespec="minutes"),
        "items": [{"name": m["name"], "dose": m["dose"], "times": DOSE_TIMES[m["times_per_day"]],
                   "instructions": m["instructions"], "days": m["days"]} for m in rx["medicines"]],
        "last_day": (today + timedelta(days=max(days) - 1)).isoformat() if days else None,
        "follow_up_date": rx["follow_up_date"] or None,
    }
    db.update_case(case_id, med_schedule=schedule)
    return schedule


def complete_visit(case_id, count=True):
    """The worker says they were seen. Call this only from the worker's own action."""
    if not db.complete_visit(case_id, count):
        raise ToolError("Only a booked visit can be marked as completed")


DATE_REMINDER_TIME = "09:00"
DAYS_IF_NOT_PRINTED = 7


def reminders(case, now=None):
    """Upcoming and just-due reminders in time order, worked out from saved data only."""
    now = now or db.now()
    found = []
    if case["status"] == "booked" and case["visit_pack"]:
        found.append({"kind": "leave", "at": case["visit_pack"]["leave_by"]})
    schedule = case["med_schedule"]
    if schedule:
        start = date.fromisoformat(schedule["start_date"])
        dated = []
        for item in schedule["items"]:
            for day in range(min(item["days"] or DAYS_IF_NOT_PRINTED, 90)):
                dated += [{"kind": "dose", "at": f"{start + timedelta(days=day)}T{t}", "name": item["name"],
                           "dose": item["dose"]} for t in item["times"]]
        for kind, key in (("last_day", "last_day"), ("follow_up", "follow_up_date")):
            if schedule.get(key):
                dated.append({"kind": kind, "at": f"{schedule[key]}T{DATE_REMINDER_TIME}"})
        found += [r for r in dated if r["at"] >= schedule["created"]]  # nothing from before the worker confirmed
    for number, r in enumerate(found):
        r["id"] = f"{r['kind']}|{r['at']}|{number}"  # numbered before old ones drop off, so ids never change
    recent = (now - timedelta(hours=1)).isoformat(timespec="minutes")
    return sorted((r for r in found if r["at"] >= recent), key=lambda r: r["at"])[:100]


def readable_prescription(rx):
    return bool(not rx.get("unreadable") and rx.get("medicines") and all(
        m["name"].strip() and m["dose"].strip() and m["times_per_day"] in DOSE_TIMES for m in rx["medicines"]))


def clinic_nos(case):
    """How often a clinic said no. The worker's own no is not counted."""
    return sum(r["reply"] != "declined" for r in case["refusals"])


def clinic_reply(offer_id, reply):
    """reply: accept, time_gone or plan_not_accepted."""
    if reply not in CLINIC_REPLIES:
        raise ToolError("Unknown clinic reply")
    offer = db.get_offer(offer_id)
    if not offer or _case(offer["case_id"])["escalated"]:
        raise ToolError("No open request for this offer")
    status = "accepted" if reply == "accept" else "refused"
    if not db.set_offer_status(offer["id"], status, "requested"):
        raise ToolError("No open request for this offer")
    case = _case(offer["case_id"])
    if reply == "accept":
        db.update_case(case["id"], status="booked", booked_offer_id=offer["id"])
    else:
        refusal = {"clinic_id": offer["clinic_id"], "clinic": offer["clinic"], "slot": offer["slot"], "reply": reply}
        db.update_case(case["id"], status="open", refusals=case["refusals"] + [refusal],
                       shown_offer_id=None, approved_offer_id=None)
    return db.get_offer(offer["id"])


def escalate_to_human(case_id, reason):
    """Stop the agent, flag the case and withdraw anything not yet accepted."""
    _case(case_id)
    for offer in db.list_offers(case_id):
        if offer["status"] in ("found", "shown", "approved", "requested"):
            db.set_offer_status(offer["id"], "cancelled")
    return db.update_case(case_id, escalated=True, escalation_reason=reason, escalated_at=db.now().isoformat(timespec="minutes"), status="escalated",
                          shown_offer_id=None, approved_offer_id=None)


# Safety word list

_MARKS = re.compile("[\u0610-\u061a\u0640\u064b-\u065f\u0670\u06d6-\u06ed\u093c\u200b-\u200f'\u2019`]")
_LETTERS = str.maketrans({
    "ي": "ی", "ى": "ی", "ك": "ک", "ه": "ہ", "ة": "ہ", "ۃ": "ہ", "ھ": "ہ", "ں": "ن", "ء": None,
    "\u0901": "\u0902",  # chandrabindu -> anusvara
})
_SAME_WORD = {w: "nahi" for w in ("nahin", "nahen", "nahe", "nhi", "nhin", "nai", "nhai")} | {"नहीं": "नही"}


def normalise(text):
    """Lower case, no punctuation or vowel marks, one form per Arabic/Devanagari letter."""
    text = _MARKS.sub("", unicodedata.normalize("NFKD", text).casefold()).translate(_LETTERS)
    text = "".join(" " if unicodedata.category(ch)[0] in "PSCZ" else ch for ch in text)
    text = re.sub(r"([a-z])\1+", r"\1", text)  # saans = sans, seene = sene
    return " ".join(_SAME_WORD.get(w, w) for w in text.split())


@lru_cache
def _rules():
    """Each rule is a list of word groups; every group must appear close together, in any order."""
    flags = _read("red_flags.json")
    rules = []
    for category, languages in flags["categories"].items():
        for entry in itertools.chain.from_iterable(languages.values()):
            groups = [entry] if isinstance(entry, str) else entry
            rules.append((category, [[normalise(t).split() for t in g.split("|")] for g in groups]))
    return rules, flags["window"]


def check_danger(text):
    """The danger category the word list finds in the text, or None."""
    words = normalise(text or "").split()
    rules, window = _rules()
    for category, groups in rules:
        spots = [[(i, i + len(term) - 1) for term in group for i in range(len(words))
                  if words[i:i + len(term)] == term] for group in groups]
        if all(spots) and any(max(e for _, e in pick) - min(s for s, _ in pick) < max(window, _longest(pick))
                              for pick in itertools.product(*spots)):
            return category
    return None


def _longest(pick):
    return max(end - start + 1 for start, end in pick)


def emergency_message(language):
    messages = _read("red_flags.json")["message"]
    return messages.get(language, messages["en"])


def safety_check(case_id, text):
    """If the word list finds danger: escalate and return the 998 message, else None."""
    category = check_danger(text)
    if not category:
        return None
    case = escalate_to_human(case_id, f"Emergency words: {category}")
    return emergency_message(case["language"])


# Employer

def employer_totals(month=None):
    """Group totals of a finished month only, read from monthly_totals and nothing else.
    A running month would move by one just after a worker took leave, and point at that worker."""
    if month and month >= db.current_month():
        raise ToolError("This month is not finished yet")
    row = db.get_monthly_totals(month)
    visits = row["completed_visits"]
    return {"month": row["month"],
            "completed_visits": visits if visits >= 10 else "Not enough visits to report",
            "workers_covered": row["workers_covered"]}
