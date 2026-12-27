# EAA Free Compliance Scanner — MVP

Scans one live web page for three accessibility problems and writes a JSON report.

| Check | What it flags | Severity |
|---|---|---|
| `missing_alt_text` | `<img>` with no `alt` attribute, or `alt=""` (unless `role="presentation"` / `aria-hidden="true"` / `role="none"`) | high |
| `low_contrast` | text whose measured colour contrast is below WCAG AA — 4.5:1 normal text, 3:1 large text (24px+, or 18.66px+ bold) | medium |
| `form_label_missing` | `<input>`, `<select>`, `<textarea>` with no `<label for>`, wrapping label, `aria-label`, `aria-labelledby` or `title` | high |

Hidden elements (display none, visibility hidden, opacity 0, zero size, inside `aria-hidden="true"`) are skipped.
`input type=hidden|submit|button|reset|image` are skipped.
Contrast is skipped where the background is an image or semi-transparent (it cannot be measured reliably).

## Install

```
pip install -r requirements.txt
```

Playwright is installed with the Python package list. The scanner uses your
installed Google Chrome (channel `chrome`); if Chrome is missing it falls back
to Playwright's bundled Chromium (`python -m playwright install chromium`).

## Run

```
python eaa_scan.py https://example.com
python eaa_scan.py https://example.com --out report.json
python eaa_scan.py https://example.com --max 200 --timeout 45
```

Options: `--out` report path (default `eaa-scan-<host>-<date-time>.json`), `--max` max violations listed per type (default 50), `--timeout` page load seconds (default 30), `--quiet` print only the file path.

## Output

```json
{
  "url_scanned": "https://example.com",
  "timestamp": "2026-12-27T13:50:00Z",
  "score": 75,
  "summary": {
    "total_violations": 3,
    "by_type": {"missing_alt_text": 1, "low_contrast": 1, "form_label_missing": 1},
    "by_severity": {"high": 2, "medium": 1, "low": 0},
    "max_listed_per_type": 50
  },
  "violations": [
    {
      "type": "missing_alt_text",
      "element": "<img src=\"product.jpg\" width=\"200\" height=\"120\">",
      "severity": "high",
      "ai_fix_suggestion": "Add alt text: a short description ...",
      "detail": {"src": "https://example.com/product.jpg", "alt_attr": "missing"}
    }
  ]
}
```

Score: starts at 100; each high violation −10, medium −5, low −2; floor 0.
`ai_fix_suggestion` is a template for MVP (no AI model is called) — it names the exact
element, colour pair, contrast ratio and a suggested replacement colour.

## Test

```
python eaa_scan.py file:///C:/Users/Amber/projects/eaa-scan/test/fixture.html --out test/out.json
```

The fixture plants one of each violation (plus a late-loaded image added by
JavaScript) and some correct elements that must NOT be flagged.

## API server (main.py)

```
export GEMINI_API_KEY="your-key"
uvicorn main:app --reload --port 8000
```

- `GET /health` → `{"ok": true, "ai": true, "model": "gemini-3.5-flash-lite"}`
- `POST /api/scan` with `{"url": "https://example.com"}` → the same JSON report, plus `ai` stats; missing-alt suggestions become `Add alt="..."` written by Gemini Vision (concurrent, per-image timeout `GEMINI_TIMEOUT_S`, default 5 s; template fallback on any failure).

Env: `GEMINI_VISION_MODEL` (default `gemini-3.5-flash-lite`), `GEMINI_TIMEOUT_S` (5), `EAA_MAX_AI_IMAGES` (12), `EAA_AI_CONCURRENCY` (6), `EAA_SCAN_TIMEOUT_S` (30), `EAA_CORS_ORIGINS` (`*`).

## Landing page (index.html)

Open `index.html` in a browser (double-click, or file:///C:/Users/Amber/projects/eaa-scan/index.html)
with the API running (`uvicorn main:app --reload --port 8000`). Type a URL and press "Scan My Website".

Change `API_BASE` at the top of the script block in index.html when the API is deployed.
Tested 27 Dec 2026 at 1440 px and 390 px: score card, chips, violation cards with "AI-written fix"
badges, the plugin upsell + waitlist reveal, the 100/100 state and the unreachable-URL error message.

## Deploy + ads

See DEPLOY-AND-ADS.md (Render Docker backend, Vercel frontend, Google Ads setup).
