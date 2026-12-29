# Wusul (competition prototype, new design)

Wusul turns a worker's basic insurance into a completed clinic visit. The worker speaks, Wusul finds a covered clinic, books it only after a yes, and finds another way if the clinic refuses. **Every person, clinic, plan, price and medicine is invented. It is not medical advice. Never enter real health details.**

## Start it
You need Python 3.11 or newer and Google Chrome. Open this folder and run `python start.py`. The app opens in your browser. Press Ctrl+C to stop. The other pages are `/clinic`, `/employer` and `/admin`.

**Use real AI.** The first run makes a file called `.env`. Open it in Notepad, fill in your keys, save it and start again. Never paste a key into a chat.

| What | Setting in `.env` | Without it |
|---|---|---|
| The AI agent | `ANTHROPIC_API_KEY` (Claude), **or** `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` (free) | Replies follow a script, and the Practice menu says so |
| Listening | `GROQ_API_KEY` | Cloudflare listens, or else the browser (Chrome or Edge) |
| Reading photos | The same AI as the agent, or Groq if that is the only key | Only the sample card and sample prescription work |
| Reading aloud | Nothing. Every fixed sentence is a recording, in all three languages | Groq adds new English sentences |

Each time you start, Wusul tries every key once and says in plain words what works. You can also run that alone: `.venv\Scripts\python.exe check.py`.

**Cloudflare is free, with a limit.** The whole account shares 10,000 units a day, also with your other projects, and they come back at 04:00 Dubai time. One full journey takes roughly 100 to 200. When they run out, Practice goes on with the script and says so. Outside Practice, a person takes over instead.

**Practice mode** is on unless `.env` says `PRACTICE=0`. It uses invented clinics and always shows a "Practice" tag. Without it there are no clinics and no samples. No account is needed, and one person can play the worker, the clinic and the employer.

**Phone or full screen.** On a computer the app opens as a phone. The switch in the corner shows it full screen. On a real phone there is no switch.

## The 2 minute demo
1. Choose English, Next, Day shift, Yes start.
2. Tap the microphone and say "I have tooth pain and I need a dentist". Tap again, then "Yes, that is right".
3. "Use the sample card", then "Yes, this is my card".
4. "Yes, book it". The automatic clinic says no. The line turns coral, pulls back and finds a new way.
5. "Yes, book it" again. The second clinic accepts.
6. Open "Show at reception" and "Time off request". Point out that no clinic or illness is named.
7. "I was seen". Tap **Practice**, then **Employer**. The number is for last month and has **not** moved. That is the point: an employer who sees a time off request cannot match it to a visit.
8. Start again and type "I have chest pain" to show the emergency stop. **I feel worse** is on every screen after the first message, and Call 998 comes first there.

To answer as the clinic yourself, turn off Automatic clinic in the Practice menu.

## Separate logins
Your admin password is in `.env`. Open `/admin`, make a clinic code and an employer code, and use them on `/clinic` and `/employer` under "I have an invite code". Workers choose "I have an account", then "I am new here", and pick a username and 6 digit PIN.

## What is real
| Part | Status |
|---|---|
| Ranking, approval rule, replanning, emergency word list, privacy rules | Real code with automated tests |
| Sign in, roles, invite codes, slowing down wrong PINs | Real code. Every private route is tested with every wrong role |
| General doctor before a specialist | Real rule. It acts only on the kind of doctor the worker names, and never guesses an illness |
| Every stop on the line and every line in "See how Wusul decided" | Comes from the saved case, never from a timer |
| Clinics, plans, prices, employer numbers | Invented sample data |
| Emergency word list | Real, but a word list can never be complete. On sentences it had never seen, it caught 4 of 29, then 15 of 26, then 7 of 23. Those are now added. The AI must check every message too, and Call 998 is always one tap away |
| Cloudflare, Groq and Claude | The connection is real code, tested with stand ins for all of them. **Not tried with real keys by the builder.** `check.py` does that on your computer. See also "Test the real AI" |
| The recordings | Made with Kokoro 82M, an open voice model (Apache 2.0). Hindi and Urdu were checked by a speech recogniser, **not by a native speaker** |
| A real phone, a real microphone, Hindi and Urdu wording | **Not tested.** A native reader must check the wording, emergency messages first |

## Not built yet
* An offline page. The app has an icon and can be added to a home screen.
* Reading referral letters. Those cases go to a person.
* A real support team. Cases for a person are only listed on the admin page.
* More than one employer. Every employer login sees the same totals.
* Changing a forgotten PIN.

To put it online, read `DEPLOY.md`. `JUDGES.md` is a guide you can send to judges.

## Files
`static/js/scene.js` draws the line. `static/js/worker.js` is the worker's journey. `static/js/desks.js` is the clinic and employer. `static/js/staff.js` is staff sign in and the admin page. `static/js/words.js` holds all wording. `auth.py` holds accounts and sign in. `static/wusul.css` is the look. The agent is still `agent.py`, `tools.py`, `app.py` and `db.py`. `cloudflare.py` talks to Cloudflare, `media.py` does photos and voice, `check.py` tries your keys. `static/voice` holds the recordings. `build_page.py` makes a version without a server.

## Test the real AI
Do this once your AI key is in `.env`. It takes roughly 2,000 of the 10,000 free Cloudflare units, so do not start it just before showing the app. Run `python start.py` once first, then:
* Windows: `.venv\Scripts\python.exe eval.py`
* Mac: `.venv/bin/python eval.py`

It asks the AI about every sentence in `data/danger_sentences.json` and plays 15 full cases. Everything, also each failure, is written to `RESULTS_LIVE.md`. Show that file to judges as it is. Until then there is only `RESULTS_SCRIPTED.md`, which tests the rules in the code and not the AI.

## Checks
`python -m pip install -r requirements-dev.txt`, then `python -m pytest -q`.

Fonts: Baloo 2 and Baloo Bhaijaan 2, SIL Open Font License (see `static/fonts/LICENSE.txt`).
