"""A scripted stand-in for the Anthropic client, for tests and demo mode. It is not Claude.

It has the same messages.create shape and picks the next real tool from the messages and tool results.
Its safety answer does not use the word list. For tests: MockClient(safety="danger"|"unclear"|"ok"|"fail"),
or put "mock:danger" / "mock:fail" in a message.
"""
import itertools
import json
from datetime import timedelta
from types import SimpleNamespace

import db
import tools

_ids = itertools.count(1)

DANGER = ("mock:danger", "emergency", "cannot wake", "not waking up", "आपातकाल", "इमरजेंसी", "ایمرجنسی")
QUESTIONS = {"en": "What hurts, and since when?", "hi": "क्या तकलीफ़ है, और कब से?", "ur": "کیا تکلیف ہے، اور کب سے؟"}
SAY = {
    "en": {"card": "Please take a photo of your insurance card.", "press": "Please press Yes or No on the offer.",
           "wait": "We are waiting for the clinic.", "booked": "You are booked. Your visit details are ready.",
           "schedule": "Your medicine schedule is ready.", "done": "Your visit is completed. This case is closed.", "sorry": "Sorry, I could not do that."},
    "hi": {"card": "कृपया अपने बीमा कार्ड की फ़ोटो लें।", "press": "कृपया ऑफ़र पर हाँ या नहीं दबाएँ।",
           "wait": "हम क्लिनिक के जवाब का इंतज़ार कर रहे हैं।", "booked": "आपकी बुकिंग हो गई है। विज़िट की जानकारी तैयार है।",
           "schedule": "आपकी दवा की समय-सारणी तैयार है।", "done": "आपकी विज़िट पूरी हो चुकी है। यह मामला बंद है।", "sorry": "माफ़ कीजिए, यह नहीं हो सका।"},
    "ur": {"card": "براہ کرم اپنے انشورنس کارڈ کی تصویر لیں۔", "press": "براہ کرم آفر پر ہاں یا نہیں دبائیں۔",
           "wait": "ہم کلینک کے جواب کا انتظار کر رہے ہیں۔", "booked": "آپ کی بکنگ ہو گئی ہے۔ وزٹ کی تفصیل تیار ہے۔",
           "schedule": "آپ کی دوا کا شیڈول تیار ہے۔", "done": "آپ کا وزٹ مکمل ہو چکا ہے۔ یہ معاملہ بند ہے۔", "sorry": "معاف کیجیے، یہ نہیں ہو سکا۔"},
}


def text_response(text, stop_reason="end_turn"):
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason=stop_reason)


def tool_response(*calls):
    """calls are (name, input) pairs."""
    blocks = [SimpleNamespace(type="tool_use", id=f"toolu_mock_{next(_ids)}", name=n, input=i) for n, i in calls]
    return SimpleNamespace(content=blocks, stop_reason="tool_use")


def check_history(messages):
    """Reject what the real API would reject, so tests catch a badly trimmed history."""
    if not messages or messages[0]["role"] != "user" or not isinstance(messages[0]["content"], str):
        raise ValueError("History must start with a plain user message")
    open_ids = set()
    for message in messages:
        blocks = message["content"] if isinstance(message["content"], list) else []
        results = {b["tool_use_id"] for b in blocks if b.get("type") == "tool_result"}
        if results != open_ids:
            raise ValueError("Tool calls and results do not match")
        open_ids = {b["id"] for b in blocks if b.get("type") == "tool_use"}
    if open_ids:
        raise ValueError("Tool call without a result")


class MockClient:
    def __init__(self, safety=None, card=None, rx=None):
        self.safety, self.card, self.rx = safety, card, rx
        self.messages = self  # so that client.messages.create works

    def create(self, **request):
        schema = request.get("output_config", {}).get("format", {}).get("schema")
        if schema:
            fields = schema["properties"]
            if "verdict" in fields:
                return self._safety(request["messages"][-1]["content"])
            answer = self._card() if "plan_name" in fields else self._prescription()
            return text_response(json.dumps(answer, ensure_ascii=False))
        check_history(request["messages"])
        return self._agent(request["system"], request["messages"])

    def _safety(self, content):
        message = content.split("<worker_message>")[-1].split("</worker_message>")[0].casefold()
        language = {"Hindi": "hi", "Urdu": "ur"}.get(content.split("\n")[0].split(": ")[-1], "en")
        if self.safety == "fail" or "mock:fail" in message:
            raise RuntimeError("mock safety failure")
        verdict = self.safety or ("danger" if any(w in message for w in DANGER) else
                                  "unclear" if tools.unclear(message) else "ok")
        question = QUESTIONS[language] if verdict == "unclear" else ""
        return text_response(json.dumps({"verdict": verdict, "question": question, "sign": "other" if verdict == "danger" else "none"}, ensure_ascii=False))

    def _card(self):
        return self.card or {"plan_name": "Sandline Basic", "network": "SandNet", "copay": 15, "expiry": "2028-12-31"}

    def _prescription(self):
        return self.rx or {
            "medicines": [
                {"name": "Samplomed 500", "dose": "500 mg", "times_per_day": 2, "instructions": "after food", "days": 5},
                {"name": "Demovit", "dose": "1 tablet", "times_per_day": 1, "instructions": "in the morning",
                 "days": 10}],
            "follow_up_date": (db.now().date() + timedelta(days=7)).isoformat(), "unreadable": False}

    def _agent(self, system, messages):
        start = max(i for i, m in enumerate(messages) if m["role"] == "user" and isinstance(m["content"], str))
        event = messages[start]["content"]
        calls, results = [], {}
        for message in messages[start + 1:]:
            for block in message["content"] if isinstance(message["content"], list) else []:
                if block["type"] == "tool_use":
                    calls.append(block)
                elif block["type"] == "tool_result":
                    results[block["tool_use_id"]] = block
        done = [c["name"] for c in calls]
        summary = dict(part.split(": ", 1) for part in system.split("Case summary: ")[-1].split("; "))
        say = SAY[summary["language"][:2]]
        if calls and results[calls[-1]["id"]]["is_error"]:
            return text_response(say["sorry"])

        def then(*steps):
            for name, args, text in steps:
                if name not in done:
                    return tool_response((name, args))
            return text_response(steps[-1][2])

        if event.startswith("[App event] The worker pressed Yes"):
            offer_id = int(event.split("offer_id ")[1].split(".")[0])
            return then(("request_booking", {"offer_id": offer_id}, say["wait"]))
        if "reply: accept</clinic_reply>" in event and event.startswith("[App event]"):
            return then(("make_visit_pack", {}, say["booked"]), ("draft_leave_request", {}, say["booked"]))
        if event.startswith("[App event] The worker confirmed a prescription"):
            return then(("make_med_schedule", {}, say["schedule"]))
        if event.startswith("<worker_message>"):
            if summary["status"] == "offered":
                return text_response(say["press"])
            if summary["status"] in ("requested", "booked", "completed"):
                return text_response(say[{"requested": "wait", "booked": "booked", "completed": "done"}[summary["status"]]])
        if summary["network"] == "none":
            return text_response(say["card"])

        if "search_clinics" not in done:
            return tool_response(("get_case", {}) if "get_case" not in done else ("search_clinics", {"kind": "general"}))
        offers = json.loads(results[calls[done.index("search_clinics")]["id"]]["content"])["offers"]
        if offers and "make_offer" not in done:
            return tool_response(("make_offer", {"offer_id": offers[0]["id"]}))
        return text_response(say["sorry"])
