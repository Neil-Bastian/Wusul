# Put Wusul online

For someone who does not code. You will need a hosting account that can run a **Dockerfile**, and about an hour. Nothing here has been put online yet, and the Dockerfile has not been built on a real host.

## The quick free way: Render
`render.yaml` in this folder already holds every setting except your keys.

1. Put this folder in a **private** GitHub repository.
2. On Render, choose **New**, then **Blueprint**, and pick that repository.
3. Type your three keys when Render asks: `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` and `GROQ_API_KEY`. They are in your own `.env`.
4. Press **Apply** and wait until it says Live. Your admin password is on the service page, under Environment.

What free means: the app sleeps after 15 minutes without visitors and takes about a minute to wake, and accounts are erased each time it sleeps or restarts. Practice mode needs no old accounts, so the demo still works. For real use, follow the longer guide below.

## The longer way: before you start
1. Run Wusul on your own computer with your keys, and complete the demo twice.
2. Set a monthly spending limit in your Claude account, if you use Claude. Cloudflare and Groq stop by themselves when their free amount is used up.
3. Put this folder in a **private** GitHub repository. Check that `.env` is not in it.

## On the hosting site
1. Make a new **web service** from your repository and choose **Docker**.
2. Pick a plan that **does not sleep**. A sleeping app makes a judge wait on a blank screen.
3. Add a **disk** of 1 GB, mounted at `/data`. Without it, every restart erases all accounts.
4. Keep it at **one instance**. Two copies would each remember different things.
5. Set the health check path to `/health`.
6. Add these settings. Type the secrets yourself and never paste them into a chat.

| Setting | What to put |
|---|---|
| `ANTHROPIC_API_KEY` | Your Claude key, if you have one |
| `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` | Only if you have no Claude key. Free, but shared with your other projects |
| `GROQ_API_KEY` | Your Groq key |
| `MODEL` | `claude-haiku-5-5` |
| `PRACTICE` | `1` for the competition |
| `ADMIN_PASSWORD` | A new password of at least 10 characters |
| `DAILY_AI_CALLS` | `1500`, or lower to spend less |
| `SECURE_COOKIES` | `1` |

7. Start it and wait until the site says it is live.

## Check it (10 minutes)
1. Open the link on your phone using mobile data. Finish the whole journey with the real microphone.
2. Open `/admin`, sign in, and make one clinic code and one employer code.
3. Join as the clinic in a private window. Join as a worker with a username and PIN on your phone. Book, refuse and accept.
4. Restart the service. Sign in again and check that your case is still there.
5. Type "I have chest pain". You must see the red 998 screen.

## If something is wrong
* **Replies are scripted:** the Practice menu says so when the AI key is missing, or when the free Cloudflare amount for today is used up. It comes back at 04:00 Dubai time.
* **Voice stops working:** the free Groq plan allows about 100 recordings a day. Cloudflare then listens, if its token is set.
* **"Wusul has reached its limit":** raise `DAILY_AI_CALLS`.
* **Accounts vanish after a restart:** the disk is missing or not mounted at `/data`.

## Do not do this yet
Do not set `PRACTICE` to `0` for real patients. Health data hosting in the UAE, legal advice and a real support team come first.
