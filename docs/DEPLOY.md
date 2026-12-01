# Deploy the FreelanceGuard demo (Render + Neon, free, fake data only)

Decision D22. Cost: **₹0**. If any site asks for a card or a payment, **stop** and tell Claude.

The online demo uses **Gemini free tier** instead of Ollama, so it must only ever see **fake
data**. Every page shows a "Demo with fake data" banner. Anyone with the link can switch demo
users (real login is M10), so never put anything real in it.

## Step 1 — A Gemini key that cannot cost money

1. Open <https://aistudio.google.com> → **Get API key**.
2. Use (or create) a Google Cloud project with **no billing account**. To check, open
   <https://console.cloud.google.com/billing/linkedaccount>. It must say the project has no billing
   account. Without billing, abuse of the public link can only use up the free quota.
3. Keep the key private. You will paste it only into Render (Step 4), never into a chat or a file
   in the repo.

## Step 2 — Neon database

1. Sign up at <https://neon.tech> (free plan).
2. Create a project named `freelanceguard`, in the region **Asia Pacific (Singapore)**.
3. On the dashboard, open **Connect**. Turn **Connection pooling off**, because the app and
   migrations need a direct connection. Then copy the connection string. It looks like
   `postgresql://USER:PASSWORD@HOST/neondb?sslmode=require`. It contains a password, so treat it
   like the API key.

## Step 3 — Fill the cloud database from your laptop (once)

Free Render services have no shell, so the first seed runs on your laptop against Neon. In a
terminal, in `backend/`:

```bash
read -rs DATABASE_URL && export DATABASE_URL APP_ENV=demo LLM_PROVIDER=gemini EMBEDDING_PROVIDER=gemini
```

Paste the Neon connection string and press Enter. Nothing is shown, and it is not saved in your
shell history. Do the same for the Gemini key, which the seed needs for the embeddings:

```bash
read -rs GEMINI_API_KEY && export GEMINI_API_KEY
```

First check that Gemini embeddings work with your key. It prints only test results, never the key:

```bash
uv run pytest -m live tests/integration/test_gemini_embeddings_live.py -q
```

It must say `1 passed`. If it says `failed` or `skipped`, stop and send Claude the error lines.
Never send the key. Then:

```bash
uv run alembic upgrade head
```

```bash
uv run python -m app.services.cloud_seed
```

The seed creates the demo users, 50 fake freelancer profiles (with Gemini embeddings), the
Rulebook, and the abandoned "Sakura Ramen order app" demo deal. It is safe to run again: a second
run adds nothing. Close this terminal when you are done.

## Step 4 — Render (both services from `render.yaml`)

1. Sign up at <https://render.com> **with GitHub** (free plan).
2. **New → Blueprint**. Pick the repo `ronak-kumar-sing/FreelanceGuard`. Render reads `render.yaml`
   and shows 2 services: `freelanceguard-api` and `freelanceguard-web`.
3. It asks for the values marked `sync: false`:

   | Service | Key | Value |
   | --- | --- | --- |
   | freelanceguard-api | `DATABASE_URL` | the Neon connection string from Step 2 |
   | freelanceguard-api | `GEMINI_API_KEY` | the key from Step 1 |
   | freelanceguard-api | `CORS_ORIGINS` | `["https://freelanceguard-web.onrender.com"]` |
   | freelanceguard-web | `EXPO_PUBLIC_API_URL` | `https://freelanceguard-api.onrender.com` |

4. Click **Apply**. The first build takes a few minutes.
5. **If Render gives a service a different URL** (because the name is taken), open that service →
   **Environment** and fix the URL:
   - `CORS_ORIGINS` on the API must be the web app's real URL;
   - `EXPO_PUBLIC_API_URL` on the web app must be the API's real URL.

   Then redeploy the web app with **Manual Deploy → Clear build cache & deploy**. Its API URL is
   built into the page at build time.

## Step 5 — Check it

1. Open `https://freelanceguard-api.onrender.com/health`. The first request can take about 1 minute,
   because free services sleep after 15 minutes. You should see `{"status":"ok"}` or similar.
2. Open `https://freelanceguard-web.onrender.com`. You should see the amber banner and the deals list.
3. Send Claude the two URLs. They are public and not secret. Claude will click through the demo
   in the built-in browser.

## Before every demo

- Open the API URL first to wake it up (about 1 minute).
- Gemini free tier has a rate limit. If an AI step fails, wait a minute and try again.
- To reset the demo data, run Step 3's seed again: it only adds what is missing. For a full
  reset, delete and recreate the Neon project, then repeat Steps 3 and 4.
- If `alembic upgrade head` fails with an "interpolation" error, the Neon password contains a `%`.
  Reset the role's password in Neon (Roles → Reset password) and copy the new connection string.
