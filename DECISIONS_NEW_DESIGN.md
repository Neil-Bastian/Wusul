# Decisions for the new design

* The screens were rebuilt from the journey line idea in APP.md. The agent and its rules were kept.
* After any refusal, that clinic goes behind the others, so the same place does not refuse a worker twice in a row while other covered clinics have times.
* The worker can pick another of the offers already found (`/cases/{token}/choose`). It still needs a yes.
* The case now also sends the page its refusals, its latest offers and whether the safety check saw danger.
* The employer sees 12 finished months and never the running one. A running number would go up just after one worker took leave, and point at that worker. Each month has the same three fields and the same rule for small numbers.
* A case is remembered in the phone's browser, so it is still there after closing the app or restarting the server.
* Medicine names and doses always read left to right, so Urdu cannot scramble "500 mg".
* Sample photos are drawn as real pictures, so live AI truly has to read them.
* Each role has its own sign in cookie, so one computer can be the worker, clinic and employer in different tabs.
* In Practice mode a worker can start without an account. That guest sees the clinic desk and employer page for their own request only, so judges never affect each other.
* PINs and passwords use scrypt. After 5 wrong tries an account waits 1 minute, then 2, 4 and so on up to an hour.
* A specialist request without a referral always gets a general doctor first, even if the AI asks for something else. Someone with a letter goes to a person.
* Practice mode has its own database by default (`practice.db`).
* Daily limits stop new messages politely, but an emergency message is always answered.
* The admin sees only the case number, the time and the kind of reason.
* `build_page.py` puts everything in one file, because sealed frames block separate scripts, fonts and forms.

## After the jury evaluation (28 December)
* The page reads a case, its offers and its log in one single moment. Before, the agent could write in between, and the booked screen waited for news it already had.
* If the app stops just after a clinic says yes, the missing visit details are made the next time the worker looks.
* "I feel worse" replaced "Add to calendar". Call 998 comes first there, because calling does not depend on Wusul understanding the words.
* The emergency word list was tested on sentences it had never seen, and missed many. It is longer now, but it is only the first check. Claude is the second.
* After 4 refusals by clinics a person takes over. The worker's own "no" is not counted.
* Every stop now gives its true reason, instead of always saying "to keep you safe".
* Without a Claude key, and with Practice off, photos are refused. Before, any photo became an invented card.
* One or two vague words, such as "help", get a question first.
* On phones only the chosen clinic has its name on the map. The list under the ticket has the other names.

## After the first test on the builder's own computer (28 December, evening)
* Practice is on unless it is switched off. An older `.env` had no such line, which gave an app with no clinics and no samples. `start.py` now adds missing lines.
* The read aloud button sat inside forms and sent them. It is now a plain button, and a test counts that every form has exactly one button that sends.
* Fixed sentences are recordings. Groq speaks only English and Arabic, and many computers have no Hindi or Urdu voice, so a worker who cannot read would have heard nothing.
* A failing voice service is no longer called silence. The worker is told to type.
* Silence is never sent to the speech model, because it invents words for silence.
* A real photo never gets a scripted answer. Only the sample button does, and it says so.
* Without a Claude key, Cloudflare runs the agent. Gemma goes first, because it reads photos, knows many languages and costs a quarter. GPT OSS 120B steps in when Gemma fails. Every answer is checked in code.
* If the AI finds a clinic but forgets to show it, the code shows it. It still needs the worker's yes.
