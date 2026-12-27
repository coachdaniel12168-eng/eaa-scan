# EAA Free Scanner — deploy + $30/month Google Ads plan

Created 27 Dec 2026. Project folder: C:\Users\Amber\projects\eaa-scan

Files used by the deploy:

```
Dockerfile            Python 3.12 + Chromium (Playwright) + uvicorn on $PORT
render.yaml           Render Blueprint (Docker web service, free plan, /health check)
requirements.txt      fastapi, uvicorn, gunicorn, httpx, playwright
.dockerignore         keeps test files out of the image
main.py               FastAPI: /api/scan, /api/waitlist, /api/waitlist/count, /health
eaa_scan.py           the scanner (uses Playwright Chromium on Linux, Chrome on Windows)
web/index.html        the landing page pointed at https://eaa-scan-api.onrender.com
index.html            the same page, API_BASE = http://127.0.0.1:8000 (local only)
```

---

## Task 1 — Backend on Render.com (free tier)

### Option A — Blueprint (render.yaml)

1. Put this folder in a GitHub repo (private is fine): `git init`, `git add .`, `git commit -m "eaa scan"`,
   then create the repo on GitHub and push.
2. Render dashboard → **New +** → **Blueprint** → pick the repo → Render reads `render.yaml` →
   it shows the service `eaa-scan-api`, plan Free, Runtime Docker.
3. It asks for the value of `GEMINI_API_KEY` (marked `sync: false`). Paste the key here. → **Apply**.
4. Wait for the build (first build ~3–5 min: Chromium + system packages).
5. Open `https://eaa-scan-api.onrender.com/health` → expect `{"ok":true,"ai":true,"model":"gemini-3.5-flash-lite"}`.
6. Test a scan:

```
curl -X POST https://eaa-scan-api.onrender.com/api/scan -H "Content-Type: application/json" -d "{\"url\":\"https://example.com\"}"
```

### Option B — manual web service (same result)

1. Render dashboard → **New +** → **Web Service** → connect the GitHub repo.
2. Name: `eaa-scan-api`. Region: Frankfurt (EU). Runtime: **Docker** (it finds `./Dockerfile`).
3. Instance type: **Free**.
4. Health check path: `/health`.
5. Environment variables → Add:
   - `GEMINI_API_KEY` = the key (leave "Secret" ticked)
   - `GEMINI_VISION_MODEL` = `gemini-3.5-flash-lite`
   - `EAA_CORS_ORIGINS` = `*`
6. **Create Web Service** → wait for the build → copy the URL (`https://eaa-scan-api.onrender.com`).

### Why Docker rather than Render's Python runtime

The scanner drives a real Chromium through Playwright. Render's native Python image has no
Chromium and no system libraries for it, so the Dockerfile installs both with
`playwright install --with-deps chromium`. `eaa_scan.py` now picks the browser by OS:
Google Chrome on Windows, Playwright's Chromium on Linux (override with `EAA_BROWSER_CHANNEL`).

If Docker is not an option, the native equivalent is: build command
`pip install -r requirements.txt && playwright install --with-deps chromium` and start command
`uvicorn main:app --host 0.0.0.0 --port $PORT` (or `gunicorn -k uvicorn.workers.UvicornWorker -w 1 --timeout 120 main:app`).

### Free-tier facts to know

- A free web service sleeps after 15 minutes with no traffic; the next request waits ~30–60 s
  while it wakes. The landing page's fetch has no timeout, so the first scan after a sleep is slow.
  Keep it awake with a free ping every 10 min (cron-job.org or UptimeRobot) on `/health`, or pay
  US$7/month to remove the sleep.
- The disk is ephemeral: `waitlist.jsonl` is lost when the service restarts or redeploys.
  Durable waitlist capture needs a database (Supabase) — next step.
- Free plan: 750 instance hours a month, 512 MB RAM. One scan uses about 250–400 MB while Chromium runs.

---

## Task 2 — Frontend on Vercel (or Cloudflare Pages)

The deploy folder is `web/` and already carries the Render URL. The exact line (line 148):

```javascript
const API_BASE = "https://eaa-scan-api.onrender.com";
```

### Vercel

```
cd C:\Users\Amber\projects\eaa-scan\web
npx vercel login          # once
npx vercel deploy --prod  # answer: set up and deploy = Y, project name eaa-scan, directory ./
```

The live URL is printed at the end (e.g. `https://eaa-scan.vercel.app`).

### Cloudflare Pages (alternative)

```
cd C:\Users\Amber\projects\eaa-scan\web
npx wrangler pages deploy . --project-name=eaa-scan
```

### After the deploy

Open the Vercel URL, scan a live site, confirm the score card appears and that the waitlist
form saves (it POSTs to `/api/waitlist`). If the page cannot reach the API, check that
`API_BASE` matches the Render URL exactly (no trailing slash).

---

## Task 3 — $30/month Google Ads micro-campaign

Created manually in Google Ads (needs the billing account — Daniel's approval, money rule).

### Campaign settings

- Objective: Leads → Campaign type: **Search**
- "Include Google Search Partners" = **OFF**; Display expansion = **OFF** (Search only)
- Budget: **$1.00 per day** (about $30/month)
- Bidding: **Maximize clicks**, tick "Set a maximum cost per click bid limit" = **$0.50**
- Locations: European Union + United Kingdom
- Languages: English
- Schedule: run 24/7 (budget caps the day)
- Final URL: `https://eaa-scan.vercel.app` (the Vercel URL from Task 2)
- Conversion: waitlist signup (can be added later with a gtag event on the form submit)

### Keywords (Exact match, 5)

```
[european accessibility act shopify]
[eaa compliance check]
[website accessibility scan free]
[accessibility plugin shopify]
[european accessibility act website checker]
```

### Negative keywords (phrase/exact)

```
"wordpress plugin"
"job"
"jobs"
"salary"
"course"
"training"
"certification"
"wcag audit"
"accessibility overlay"
"accessibe"
"pdf"
"template"
"download"
```

### RSA 1 — "free scan" angle (headlines max 30 chars, descriptions max 90)

Headlines:
1. Free EAA Website Scan
2. Check Your Store In Seconds
3. EU Accessibility Act Check
4. AI Scans Your Store Free
5. See Your Compliance Score
6. No Sign-Up, No Credit Card
7. Find Missing Alt Text Free
8. EAA Rules Cover Your Store
9. Free Accessibility Report
10. Scan Your Store Now

Descriptions:
1. Scan your store in seconds. See your EU Accessibility Act score and the exact fixes. Free.
2. AI finds missing alt text, low contrast and unlabelled forms, and shows how to fix them.
3. Enter your URL, get a score and a fix list your developer can action today. No sign-up.
4. Check every product page for the three issues most EAA complaints mention. Free scan.

### RSA 2 — "overlay backlash" angle

Headlines:
1. Overlays Don't Fix The Code
2. Real Fixes, Not A Widget
3. Fix Alt Text At The Source
4. Free EAA Store Scan
5. See What Scanners Flag
6. Your Store's EAA Score, Free
7. Check Before A Complaint
8. AI Finds The Real Issues
9. Accessibility Audit, Free
10. Test Your Store In Seconds

Descriptions:
1. An overlay widget doesn't change the code underneath. Find the real issues on your store.
2. Scan for missing alt text, low contrast and unlabelled forms in seconds. Free, no sign-up.
3. See the exact lines to fix, with AI-written alt text for every image that lacks it.
4. Before a customer complains, check your store against the EU Accessibility Act. Free.

All 20 headlines and 8 descriptions were checked: headlines <= 30 characters, descriptions <= 90 characters.

---

## Task 4 — Supabase waitlist (durable storage)

Run this once in the Supabase Dashboard → SQL Editor → New query → Run:

```sql
create extension if not exists "uuid-ossp";

create table if not exists public.waitlist (
  id uuid primary key default uuid_generate_v4(),
  email text not null unique,
  created_at timestamptz not null default now()
);

alter table public.waitlist enable row level security;

drop policy if exists "waitlist_insert_anyone" on public.waitlist;
create policy "waitlist_insert_anyone" on public.waitlist
  for insert to anon, authenticated
  with check (true);
```

There is deliberately NO select/update/delete policy, so the anon key (which is public)
can insert but cannot read the emails. A duplicate email returns "Already on the list".

Get the credentials: Supabase Dashboard → Project Settings → API:
- Project URL → `SUPABASE_URL`
- `anon` public key → `SUPABASE_ANON_KEY`
- optional: `service_role` key → `SUPABASE_SERVICE_ROLE_KEY` (needed only for /api/waitlist/count)

main.py reads SUPABASE_URL and (SERVICE_ROLE_KEY or ANON_KEY). Without them it falls back
to the local waitlist.jsonl file, so local development still works.

---

## Task 5 — Keep Render awake with UptimeRobot (free)

1. Sign up at uptimerobot.com (free plan: 50 monitors, 5-minute checks).
2. Dashboard → **Add New Monitor**.
3. Monitor Type: **HTTP(s)**.
4. Friendly Name: `EAA Scan API`.
5. URL: `https://eaa-scan-api.onrender.com/health`
6. Monitoring Interval: **10 minutes**.
7. Create Monitor. (Alerts: your email.)

/health does no database work and calls no model, so the ping costs nothing and stops
Render's free service from sleeping (it sleeps after 15 idle minutes).

---

## Final 6-step go-live checklist

1. Supabase: create the project → SQL Editor → run the SQL above → copy Project URL + anon key.
2. GitHub: commit the updated main.py, requirements.txt, render.yaml, eaa_scan.py, web/index.html and push.
3. Render: deploy/redeploy; add SUPABASE_URL, SUPABASE_ANON_KEY, GEMINI_API_KEY; open /health → {"ok":true,"ai":true}.
   Then POST /api/waitlist with your own email twice → "Added to the waitlist", then "Already on the list".
4. Vercel: deploy the web/ folder (API_BASE already = https://eaa-scan-api.onrender.com); scan a live site; join the waitlist.
5. UptimeRobot: monitor on /health every 10 minutes.
6. Google Ads: the $1/day Search campaign with the settings, keywords and the two RSAs above — only after steps 1–5 are proven live.
