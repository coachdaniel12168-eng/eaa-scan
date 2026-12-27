# EAA Shield — 00-START-HERE (master file)

Last updated: 27 Dec 2026 10:25 SGT (Kyly Companion)

## What it is
Free EU Accessibility Act scan for online stores (alt text, low contrast, form labels) with an AI pass on images,
leading to a paid Shopify theme app extension ("EAA Shield Plugin", $49/mo) that auto-fixes the issues.

## Live, proven (27 Dec 2026, raw checks in session)
- Frontend: https://eaa-scan-red.vercel.app (Vercel project `eaa-scan`, deploys from `web/` via Vercel CLI token)
- API: https://eaa-scan-api.onrender.com (Render service `srv-dco7aauk1f9s73ar58s0`, free plan, Frankfurt, Docker)
  - GET /health -> {"ok":true,"ai":true,"model":"gemini-3.5-flash-lite"} (0.2 s)
  - POST /api/scan -> live scan of oneminutemagic.app: score 100, 11.7 s (first call, cold)
  - POST /api/waitlist -> 200 "Added to the waitlist"; repeat -> 200 "Already on the list"
- Database: Supabase project `clnclejekrzrpchhdicb` (eaa-scan, eu-central-1)
  - table public.waitlist(id uuid pk, email text unique not null, created_at timestamptz)
  - RLS on, insert-only policy for anon+authenticated. Row confirmed after live signup (test rows deleted, count 0).
- Keep-awake: Cloudflare Worker `eaa-keepalive` (https://eaa-keepalive.coachdaniel-12168.workers.dev/) fetches
  /health every 10 min (cron */10 * * * *), so the Render free service does not sleep.
- GitHub: https://github.com/coachdaniel12168-eng/eaa-scan (branch master, PUBLIC since Render pulls it by URL
  because the Render account was created by email and GitHub OAuth was blocked by GitHub 2FA).

## Where the keys live (never print)
- Render API key: `C:\Users\Amber\AppData\Local\hermes\profiles\myai\cache\scratch\render_key.txt` (also in Daniel's chat)
- Supabase URL + anon key: `C:\Users\Amber\projects\eaa-scan\.env.local` (gitignored)
- Supabase Management token: WSL `~/.supabase/access-token`; DB password: WSL `~/.eaa-scan-dbpass`
- GEMINI_API_KEY: WSL `~/.hermes/.env`

## How a change ships
1. Edit files in `C:\Users\Amber\projects\eaa-scan` (index.html for local; `web/index.html` has API_BASE=Render URL).
2. git commit + push (WSL, gh logged in as coachdaniel12168-eng) -> Render auto-deploys the API.
3. Frontend: `cd web && npx vercel@latest deploy --prod --yes --project eaa-scan --token $VERCEL_TOKEN` (WSL token).

## Known limits
- Render free: 512 MB RAM, sleeps after 15 min without traffic (keep-awake worker handles it); 750 instance-hours/month.
- Scan on Render: first call ~12 s (Chromium cold start), local ~3.5 s.
- `/api/waitlist/count` returns 0 because the anon key cannot read rows (RLS); use Supabase Management API for counts.
- Vercel Hobby plan is non-commercial by their rules — the paid product's page should move to Cloudflare Pages if we stay free.

## Next step
Google Ads $1/day campaign (plan in DEPLOY-AND-ADS.md) — needs Daniel's word because it is money.
