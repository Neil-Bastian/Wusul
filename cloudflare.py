"""Cloudflare Workers AI in the same shape as the Anthropic client, so the agent does not know the difference.

Free: 10,000 "neurons" (Cloudflare's unit of AI work) a day for the whole account, back at 04:00 Dubai time.
Needs CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN in .env. Only used when there is no Claude key.
"""
import base64
import itertools
import json
import logging
import os
import re
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx

API = os.environ.get("CLOUDFLARE_BASE") or "https://api.cloudflare.com/client/v4"  # CLOUDFLARE_BASE is for tests
FIRST, SECOND = "@cf/google/gemma-4-26b-a4b-it", "@cf/openai/gpt-oss-120b"  # Gemma also reads photos and costs about a quarter
LISTENER = "@cf/openai/whisper-large-v3-turbo"
PATIENCE = 3.5  # seconds before the next one is asked as well
_asking = ThreadPoolExecutor(max_workers=24)
LEAST_TOKENS = 1500  # both models may think before they answer, and that counts too
log = logging.getLogger("wusul")
_ids = itertools.count(1)
_state = {"used_up_until": None, "account": None}


class Problem(RuntimeError):
    """code is short and safe to show: used_up, bad_key, busy, no_account, bad_answer or failed."""

    def __init__(self, code, detail=""):
        super().__init__(f"{code} {detail}".strip())
        self.code = code


def token():
    return (os.environ.get("CLOUDFLARE_API_TOKEN") or os.environ.get("CLOUDFLARE_AUTH_TOKEN") or "").strip() or None


def first_model():
    return os.environ.get("CLOUDFLARE_MODEL") or FIRST


def used_up():
    until = _state["used_up_until"]
    return bool(until and datetime.now(timezone.utc) < until)


def account():
    """The account number from .env, or asked from Cloudflare once if only the token was saved."""
    number = (os.environ.get("CLOUDFLARE_ACCOUNT_ID") or "").strip() or _state["account"]
    if not number:
        answer = httpx.get(f"{API}/accounts", headers={"Authorization": f"Bearer {token()}"}, timeout=15)
        found = answer.json().get("result") if answer.status_code == 200 else None
        if not found:
            raise Problem("no_account")
        number = _state["account"] = found[0]["id"]
    return number


def call(path, body, timeout=40):
    """One request. Raises Problem with a plain code; the worker's words are never logged."""
    if used_up():
        raise Problem("used_up")
    for attempt in (1, 2):
        try:
            response = httpx.post(f"{API}/accounts/{account()}/ai/{path}", json=body, timeout=timeout, headers={"Authorization": f"Bearer {token()}"})
        except httpx.HTTPError as error:
            raise Problem("failed", type(error).__name__) from None
        if response.status_code == 200:
            return response.json()
        number = next(iter(re.findall(r'"code"\s*:\s*"?(\d+)', response.text)), "")
        log.warning("Cloudflare said %s, code %s", response.status_code, number or "none")
        if number in ("3036", "4006"):
            now = datetime.now(timezone.utc)
            _state["used_up_until"] = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
            raise Problem("used_up")
        if response.status_code in (401, 403) or number == "10000":
            raise Problem("bad_key", number)
        if response.status_code not in (408, 429, 500, 502, 503, 504) or attempt == 2:
            raise Problem("busy" if response.status_code == 429 else "failed", f"{response.status_code} {number}")
        time.sleep(1.5)


def transcribe(audio, language):
    """Words from a recording, as a second way when Groq does not answer."""
    answer = call(f"run/{LISTENER}", {"audio": base64.b64encode(audio).decode(), "language": language, "task": "transcribe"})
    return str((answer.get("result") or answer)["text"]).strip()


# Between the two message formats

def to_chat(system, messages):
    out = [{"role": "system", "content": system}]
    for message in messages:
        if isinstance(message["content"], str):
            out.append({"role": message["role"], "content": message["content"]})
            continue
        parts, calls = [], []
        for block in message["content"]:
            if block["type"] == "text":
                parts.append({"type": "text", "text": block["text"]})
            elif block["type"] == "image":
                source = block["source"]
                parts.append({"type": "image_url", "image_url": {"url": f"data:{source['media_type']};base64,{source['data']}"}})
            elif block["type"] == "tool_use":
                calls.append({"id": block["id"], "type": "function",
                              "function": {"name": block["name"], "arguments": json.dumps(block["input"], ensure_ascii=False)}})
            elif block["type"] == "tool_result":
                out.append({"role": "tool", "tool_call_id": block["tool_use_id"], "content": str(block["content"])})
        if calls:
            out.append({"role": "assistant", "content": " ".join(p["text"] for p in parts), "tool_calls": calls})
        elif parts:
            only_text = all(p["type"] == "text" for p in parts)
            out.append({"role": message["role"], "content": " ".join(p["text"] for p in parts) if only_text else parts})
    return out


def pick_json(text, schema):
    """The JSON object in the answer, checked here because these models may add words around it."""
    start, end = text.find("{"), text.rfind("}")
    try:
        found = json.loads(text[start:end + 1])
        for name in schema["required"]:
            allowed = schema["properties"][name].get("enum")
            if name not in found or (allowed and found[name] not in allowed):
                raise ValueError(name)
    except ValueError:
        raise Problem("bad_answer") from None
    return json.dumps({k: found[k] for k in schema["properties"] if k in found}, ensure_ascii=False)


class Client:
    def __init__(self):
        self.messages = self  # so that client.messages.create works

    def with_options(self, **_):
        return self

    def create(self, *, system, messages, max_tokens, tools=None, output_config=None, **_):
        schema = ((output_config or {}).get("format") or {}).get("schema")
        if schema:
            system += f"\nAnswer with one JSON object and nothing else. It must follow this schema:\n{json.dumps(schema)}"
        chat = to_chat(system, messages)
        photo = any(isinstance(m["content"], list) for m in chat if m["role"] == "user")
        names = {t["name"] for t in tools or ()}
        models = [first_model(), SECOND if not photo else first_model(), first_model()]  # only the first model reads photos, so a photo that hangs is sent again
        bodies = []
        for model in models:
            body = {"model": model, "messages": chat, "max_tokens": max(max_tokens, LEAST_TOKENS), "temperature": 0}
            if model == SECOND:
                body["reasoning_effort"] = "low"
            else:
                body["chat_template_kwargs"] = {"enable_thinking": False}
            if schema:
                body["response_format"] = {"type": "json_object"}
            if tools:
                body |= {"tool_choice": "auto", "tools": [{"type": "function", "function": {
                    "name": t["name"], "description": t["description"], "parameters": t["input_schema"]}} for t in tools]}
            bodies.append(body)
        return self._first_good(bodies, schema, names)

    def _first_good(self, bodies, schema, names):
        """Most answers take about a second, but now and then one hangs. Then the next one in the list is asked too, and the first good answer wins."""
        ask = lambda body: _asking.submit(lambda: self._read(call("v1/chat/completions", body), schema, names))
        running, waiting, asked = [ask(bodies[0])], bodies[1:], {}
        asked[running[0]] = bodies[0]
        while True:
            done, _ = wait(running, timeout=PATIENCE if waiting else None, return_when=FIRST_COMPLETED)
            for one in done:
                problem = one.exception()
                if not problem:
                    answer = one.result()
                    answer.model = asked[one]["model"]
                    return answer
                running.remove(one)
                if getattr(problem, "code", "") in ("used_up", "bad_key", "no_account") or not (running or waiting):
                    raise problem
            if waiting:
                body = waiting.pop(0)
                running.append(ask(body))
                asked[running[-1]] = body

    @staticmethod
    def _read(answer, schema, names):
        answer = answer.get("result") or answer
        try:
            choice = answer["choices"][0]
            message = choice["message"]
        except (KeyError, IndexError, TypeError):
            raise Problem("bad_answer") from None
        text, blocks = str(message.get("content") or "").strip(), []
        if schema:
            return SimpleNamespace(content=[SimpleNamespace(type="text", text=pick_json(text, schema))], stop_reason="end_turn")
        for use in message.get("tool_calls") or ():
            given = use["function"].get("arguments") or "{}"
            try:
                given = json.loads(given) if isinstance(given, str) else given
            except ValueError:
                raise Problem("bad_answer") from None
            if use["function"]["name"] not in names or not isinstance(given, dict):
                raise Problem("bad_answer")
            blocks.append(SimpleNamespace(type="tool_use", id=f"call_{int(time.time())}_{next(_ids)}", name=use["function"]["name"], input=given))
        if text:
            blocks.insert(0, SimpleNamespace(type="text", text=text))
        if not blocks:
            raise Problem("bad_answer")
        used = any(b.type == "tool_use" for b in blocks)
        return SimpleNamespace(content=blocks, stop_reason="tool_use" if used else "max_tokens" if choice.get("finish_reason") == "length" else "end_turn")
