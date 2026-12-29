"""Tries every key in .env once with invented samples and says in plain words what works: python check.py

It never prints a key. It uses a very small part of the free daily amounts.
"""
import base64
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

import agent
import cloudflare
import db
import media

GOOD, BAD, SKIP = "  works    ", "  PROBLEM  ", "  not set  "
WHY = {"used_up": "Today's free Cloudflare amount is used up. It is back at 04:00 Dubai time.",
       "bad_key": "Cloudflare did not accept the token. Make a new one with the Workers AI template.",
       "no_account": "Add your CLOUDFLARE_ACCOUNT_ID to .env. It has 32 letters and numbers.",
       "busy": "Cloudflare is busy. Try again in a minute."}
GROQ = {401: "Groq did not accept the key. Copy it again from console.groq.com, with no spaces.",
        400: "Groq wants you to accept this voice's terms first. Open the model once in the Groq playground (canopylabs/orpheus-v1-english).",
        403: "Your Groq account may not use this model.", 404: "Groq does not offer this model to your account.",
        413: "The sample was too big.", 429: "Today's free Groq amount is used up. Try again later."}


def reason(error):
    if isinstance(error, cloudflare.Problem):
        return WHY.get(error.code, f"Cloudflare answered in an unexpected way ({error}).")
    status = getattr(getattr(error, "response", None), "status_code", None) or getattr(error, "status_code", None)
    return GROQ.get(status, f"{type(error).__name__} {status or ''}. Check your internet connection.".replace(" .", "."))


def attempt(name, action):
    try:
        note = action()
        print(f"{GOOD}{name}{': ' + note if note else ''}")
        return True
    except Exception as error:
        print(f"{BAD}{name}: {reason(error)}")
        return False


def thinks():
    answer = agent.ask_json(agent.SAFETY_SYSTEM, "Worker's language: English\n<worker_message>I have had a cough for three days</worker_message>",
                            agent.SAFETY_SCHEMA, max_tokens=300)
    return f"{agent.model()} said \"{answer['verdict']}\" to a cough"


def reads():
    photo = (ROOT / "data" / "sample_card.png").read_bytes()
    card = media._read_photo(photo, "image/png", "Read this insurance card. Give expiry as YYYY-MM-DD.", media.CARD_SCHEMA)
    if "sandnet" not in str(card.get("network", "")).casefold():
        raise ValueError("wrong reading")
    return f"{media.reader()} read the sample card correctly"


def groq_listens():
    sound = (ROOT / "static" / "voice" / "en" / "0.mp3").read_bytes()
    words = media._groq("audio/transcriptions", files={"file": ("voice.mp3", sound, "audio/mpeg")},
                        data={"model": "whisper-large-v3", "language": "en", "response_format": "json"}).json()["text"]
    return f"it heard \"{words.strip()}\""


def groq_speaks():
    media._sound(media._groq("audio/speech", timeout=30, json={"model": media.SPEAK_MODEL, "voice": "hannah", "input": "Hello.", "response_format": "wav"}).content)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print("\nChecking your settings:")
    if (ROOT / ".env.txt").exists():
        print(f"{BAD}There is a file called .env.txt. Windows added .txt. Rename it to .env")
    fine = True
    if agent.provider():
        fine &= attempt("AI agent", thinks)
    else:
        print(f"{SKIP}AI agent: replies follow a script. Add a Claude key, or the two Cloudflare values.")
        fine = False
    if media.reader():
        fine &= attempt("Reading photos", reads)
    else:
        print(f"{SKIP}Reading photos: only the sample card works.")
    if media.groq_key():
        fine &= attempt("Listening (Groq)", groq_listens)
        attempt("Speaking new English sentences (Groq)", groq_speaks)  # everything fixed is recorded, so this is a bonus
    else:
        print(f"{SKIP}Listening: {'Cloudflare will be used' if cloudflare.token() else 'the browser will be used, which needs Chrome or Edge'}.")
    print(f"{GOOD if db.practice() else SKIP}Practice mode: {'on, with invented clinics and samples' if db.practice() else 'OFF, so there are no clinics and no samples. For the competition set PRACTICE=1 in .env'}\n", flush=True)
    return 0 if fine else 1


if __name__ == "__main__":
    sys.exit(main())
