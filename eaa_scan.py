#!/usr/bin/env python3
"""
EAA Free Compliance Scanner — MVP (command-line).

Scans one live web page for three European Accessibility Act / WCAG 2.1 AA
problems and writes a structured JSON report:

  1. missing_alt_text    - <img> with no alt, or alt="" (decorative images should
                            use role="presentation" / aria-hidden instead)
  2. low_contrast        - text whose measured colour contrast is below WCAG AA
                            (4.5:1 normal text, 3:1 for large text)
  3. form_label_missing  - <input>/<select>/<textarea> with no label, aria-label,
                            aria-labelledby or title

The page is rendered in a real (headless) Chrome first, so content added by
JavaScript is scanned too.

Usage:
    python eaa_scan.py https://example.com
    python eaa_scan.py https://example.com --out report.json
    python eaa_scan.py https://example.com --max 200 --timeout 45
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import sys
import urllib.parse

SEVERITY = {
    "missing_alt_text": "high",
    "form_label_missing": "high",
    "low_contrast": "medium",
}
PENALTY = {"high": 10, "medium": 5, "low": 2}

# ---- JavaScript run inside the page -------------------------------------
COLLECT_JS = r"""
() => {
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) return false;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.display === 'none' || parseFloat(cs.opacity) === 0) return false;
    return true;
  };
  const hiddenForA11y = (el) => el.closest('[aria-hidden="true"]') !== null;
  const snip = (el) => {
    let h = el.outerHTML || '';
    return h.length > 300 ? h.slice(0, 300) + '...' : h;
  };
  const abs = (u) => { try { return new URL(u, document.baseURI).href; } catch (e) { return u || ''; } };

  // 1. Images without alt text
  const imgs = [];
  document.querySelectorAll('img').forEach((img) => {
    const role = (img.getAttribute('role') || '').toLowerCase();
    if (role === 'presentation' || role === 'none') return;
    if (!visible(img) || hiddenForA11y(img)) return;
    const alt = img.getAttribute('alt');
    if (alt === null || alt.trim() === '') {
      imgs.push({
        src: abs(img.currentSrc || img.src || ''),
        html: snip(img),
        alt_attr: alt === null ? 'missing' : 'empty'
      });
    }
  });

  // 2. Form fields without a label
  const fields = [];
  document.querySelectorAll('input, select, textarea').forEach((el) => {
    if (!visible(el) || hiddenForA11y(el)) return;
    const tag = el.tagName.toLowerCase();
    if (tag === 'input') {
      const t = (el.getAttribute('type') || 'text').toLowerCase();
      if (['hidden', 'submit', 'button', 'reset', 'image'].includes(t)) return;
    }
    let labelled = false;
    if ((el.getAttribute('aria-label') || '').trim()) labelled = true;
    if ((el.getAttribute('aria-labelledby') || '').trim()) labelled = true;
    if ((el.getAttribute('title') || '').trim()) labelled = true;
    if (el.id && document.querySelector('label[for="' + CSS.escape(el.id) + '"]')) labelled = true;
    if (el.closest('label')) labelled = true;
    if (!labelled) {
      fields.push({
        tag: tag,
        type: el.getAttribute('type') || '',
        id: el.id || '',
        name: el.getAttribute('name') || '',
        html: snip(el)
      });
    }
  });

  // 3. Low text contrast (WCAG AA)
  const parseColor = (s) => {
    const m = s && s.match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const p = m[1].split(',').map((x) => parseFloat(x.trim()));
    return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
  };
  const lum = (c) => {
    const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b);
  };
  const blend = (fg, bg) => {
    const a = fg.a;
    return { r: fg.r * a + bg.r * (1 - a), g: fg.g * a + bg.g * (1 - a), b: fg.b * a + bg.b * (1 - a), a: 1 };
  };
  const hex = (c) => '#' + [c.r, c.g, c.b].map((v) => Math.round(v).toString(16).padStart(2, '0')).join('');

  const bgOf = (el) => {
    let node = el;
    while (node && node.nodeType === 1) {
      const cs = getComputedStyle(node);
      if (cs.backgroundImage && cs.backgroundImage !== 'none') return { unknown: true };
      const c = parseColor(cs.backgroundColor);
      if (c && c.a > 0) return c.a >= 1 ? c : { unknown: true };
      node = node.parentElement;
    }
    return { r: 255, g: 255, b: 255, a: 1 };
  };

  const contrasts = [];
  let textChecked = 0;
  document.body.querySelectorAll('*').forEach((el) => {
    if (!visible(el) || hiddenForA11y(el)) return;
    let text = '';
    for (const n of el.childNodes) if (n.nodeType === 3) text += n.nodeValue;
    text = text.replace(/\s+/g, ' ').trim();
    if (!text) return;
    textChecked++;
    const cs = getComputedStyle(el);
    const fg = parseColor(cs.color);
    if (!fg) return;
    const bg = bgOf(el);
    if (!bg || bg.unknown) return;
    const fgEff = fg.a < 1 ? blend(fg, bg) : fg;
    const L1 = lum(fgEff);
    const L2 = lum(bg);
    const ratio = (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05);
    const fs = parseFloat(cs.fontSize) || 16;
    const fw = cs.fontWeight === 'bold' ? 700 : (parseInt(cs.fontWeight, 10) || 400);
    const large = fs >= 24 || (fs >= 18.66 && fw >= 700);
    const need = large ? 3.0 : 4.5;
    if (ratio + 0.005 < need) {
      contrasts.push({
        text: text.slice(0, 80),
        html: snip(el),
        fg: hex(fgEff),
        bg: hex(bg),
        ratio: Math.round(ratio * 100) / 100,
        need: need,
        font_size: fs,
        font_weight: fw,
        large: large
      });
    }
  });

  return {
    images: imgs,
    fields: fields,
    contrast: contrasts,
    scanned: {
      title: document.title,
      img_elements: document.images.length,
      form_fields: document.querySelectorAll('input,select,textarea').length,
      text_elements_checked: textChecked
    }
  };
}
"""


def best_text_colour(bg_hex: str):
    """Pick black or white, whichever contrasts more with the background."""
    try:
        r = int(bg_hex[1:3], 16)
        g = int(bg_hex[3:5], 16)
        b = int(bg_hex[5:7], 16)
    except Exception:
        return "#000000"

    def lum(rr, gg, bb):
        def f(v):
            v /= 255
            return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

        return 0.2126 * f(rr) + 0.7152 * f(gg) + 0.0722 * f(bb)

    lb = lum(r, g, b)
    lw = lum(255, 255, 255)
    lbk = lum(0, 0, 0)
    cw = (max(lw, lb) + 0.05) / (min(lw, lb) + 0.05)
    cb = (max(lbk, lb) + 0.05) / (min(lbk, lb) + 0.05)
    return "#FFFFFF" if cw >= cb else "#000000"


def build_violations(data: dict, max_per_type: int):
    out = []

    for im in data.get("images", []):
        name = im["src"].rstrip("/").split("/")[-1].split("?")[0][:60] or "image"
        out.append({
            "type": "missing_alt_text",
            "element": im["html"],
            "severity": SEVERITY["missing_alt_text"],
            "ai_fix_suggestion": (
                f'Add alt text: a short description of what the picture shows and why it matters '
                f'(e.g. alt="Blue cotton t-shirt, front view"). File: {name}. '
                f'If the image is purely decorative use role="presentation" and alt="".'
            ),
            "detail": {"src": im["src"], "alt_attr": im["alt_attr"]},
        })

    for f in data.get("fields", []):
        ident = f.get("id") or f.get("name") or "field"
        out.append({
            "type": "form_label_missing",
            "element": f["html"],
            "severity": SEVERITY["form_label_missing"],
            "ai_fix_suggestion": (
                f'Add <label for="{f.get("id") or "..."}">...</label> next to this field, or '
                f'aria-label="..." naming what to type (e.g. "Email address").'
            ),
            "detail": {"tag": f["tag"], "type": f["type"], "id": f["id"], "name": f["name"]},
        })

    for c in data.get("contrast", []):
        pick = best_text_colour(c["bg"])
        out.append({
            "type": "low_contrast",
            "element": c["html"],
            "severity": SEVERITY["low_contrast"],
            "ai_fix_suggestion": (
                f'Text {c["fg"]} on {c["bg"]} measures {c["ratio"]}:1; WCAG AA needs {c["need"]}:1. '
                f'Change the text colour to {pick} (or darken the background). Text: "{c["text"]}"'
            ),
            "detail": {
                "text": c["text"],
                "foreground": c["fg"],
                "background": c["bg"],
                "ratio": c["ratio"],
                "needed": c["need"],
                "font_size_px": c["font_size"],
                "large_text": c["large"],
            },
        })

    # cap each type (counts stay complete in the summary)
    counts = {}
    capped = []
    for v in out:
        t = v["type"]
        counts[t] = counts.get(t, 0) + 1
        if counts[t] <= max_per_type:
            capped.append(v)
    return capped, counts


def scan(url: str, timeout: int = 30) -> dict:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        # Windows dev: use the installed Google Chrome; Linux/Render: use Playwright's own Chromium.
        channel = os.environ.get("EAA_BROWSER_CHANNEL") or ("chrome" if os.name == "nt" else None)
        try:
            browser = p.chromium.launch(channel=channel, headless=True) if channel else p.chromium.launch(headless=True)
        except Exception:
            browser = p.chromium.launch(headless=True)
        try:
            ctx = browser.new_context(viewport={"width": 1366, "height": 900},
                                      user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                                                  "Chrome/124.0 Safari/537.36"))
            page = ctx.new_page()
            try:
                page.goto(url, wait_until="networkidle", timeout=timeout * 1000)
            except Exception:
                page.goto(url, wait_until="domcontentloaded", timeout=timeout * 1000)
                page.wait_for_timeout(2000)
            page.wait_for_timeout(500)   # let late paint settle
            data = page.evaluate(COLLECT_JS)
        finally:
            browser.close()
    return data


def score_for(counts: dict) -> int:
    penalty = sum(PENALTY[SEVERITY[t]] * n for t, n in counts.items())
    return max(0, 100 - penalty)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="EAA free compliance scanner (MVP)")
    ap.add_argument("url", help="page URL to scan")
    ap.add_argument("--out", help="write the JSON report here (default: eaa-scan-<host>-<time>.json)")
    ap.add_argument("--max", type=int, default=50, help="max violations listed per type (default 50)")
    ap.add_argument("--timeout", type=int, default=30, help="page load timeout in seconds (default 30)")
    ap.add_argument("--quiet", action="store_true", help="print nothing but the file path")
    args = ap.parse_args(argv)

    url = args.url
    if not url.startswith(("http://", "https://", "file://")):
        url = "https://" + url

    data = scan(url, timeout=args.timeout)
    violations, counts = build_violations(data, args.max)
    score = score_for(counts)
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    report = {
        "url_scanned": url,
        "timestamp": now,
        "score": score,
        "page": data.get("scanned", {}),
        "summary": {
            "total_violations": sum(counts.values()),
            "by_type": {t: counts.get(t, 0) for t in SEVERITY},
            "by_severity": {
                s: sum(counts.get(t, 0) for t in SEVERITY if SEVERITY[t] == s)
                for s in ("high", "medium", "low")
            },
            "max_listed_per_type": args.max,
        },
        "violations": violations,
    }

    if args.out:
        out_path = args.out
    else:
        host = urllib.parse.urlparse(url).netloc.replace(":", "_").replace(".", "-") or "local"
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        out_path = f"eaa-scan-{host}-{stamp}.json"

    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2, ensure_ascii=False)

    if args.quiet:
        print(out_path)
        return 0

    s = report["summary"]
    print(f"URL:     {url}")
    print(f"Score:   {score}/100")
    print(f"Found:   {s['total_violations']} violations "
          f"(missing alt {s['by_type']['missing_alt_text']}, "
          f"low contrast {s['by_type']['low_contrast']}, "
          f"missing label {s['by_type']['form_label_missing']})")
    for v in violations[:8]:
        print(f" - [{v['severity']}] {v['type']}: {v['ai_fix_suggestion'][:120]}")
    if len(violations) > 8:
        print(f" ... {len(violations) - 8} more in the JSON")
    print(f"Report:  {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
