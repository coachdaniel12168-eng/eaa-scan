#!/usr/bin/env python3
"""
EAA Compliance Scanner API - FastAPI wrapper around eaa_scan.py, with Gemini
Vision generating real alt-text suggestions for images that have none.

Run:
    export GEMINI_API_KEY="..."
    uvicorn main:app --reload --port 8000

Endpoints:
    GET  /health     -> {"ok": true, "ai": true, "model": "gemini-3.5-flash-lite"}
    POST /api/scan   -> {"url": "https://example.com"}  (JSON report, same shape as the CLI)

Env:
    GEMINI_API_KEY        required for AI alt text (without it the template suggestion is kept)
    GEMINI_VISION_MODEL   default gemini-3.5-flash-lite
    GEMINI_TIMEOUT_S      per-image hard timeout in seconds (default 5)
    EAA_MAX_AI_IMAGES     most images described per scan (default 12)
    EAA_AI_CONCURRENCY    how many image calls at once (default 6)
    EAA_SCAN_TIMEOUT_S    page-load timeout for Playwright (default 30)
    EAA_CORS_ORIGINS      comma list, or "*" (default)
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import time
from typing import Optional

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

import eaa_scan

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.environ.get("GEMINI_VISION_MODEL", "gemini-3.5-flash-lite").strip()
GEMINI_TIMEOUT_S = float(os.environ.get("GEMINI_TIMEOUT_S", "5"))
MAX_AI_IMAGES = int(os.environ.get("EAA_MAX_AI_IMAGES", "12"))
AI_CONCURRENCY = int(os.environ.get("EAA_AI_CONCURRENCY", "6"))
MAX_IMAGE_BYTES = int(os.environ.get("EAA_MAX_IMAGE_BYTES", str(8 * 1024 * 1024)))
SCAN_TIMEOUT_S = int(os.environ.get("EAA_SCAN_TIMEOUT_S", "30"))
CORS_ORIGINS = os.environ.get("EAA_CORS_ORIGINS", "*")
WAITLIST_FILE = os.environ.get("EAA_WAITLIST_FILE") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "waitlist.jsonl")

# Durable waitlist storage (Supabase). When these are empty the endpoint falls back
# to the local JSONL file so local development still works.
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip()
SUPABASE_KEY = (os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or os.environ.get("SUPABASE_ANON_KEY") or "").strip()
SUPABASE_READY = bool(SUPABASE_URL and SUPABASE_KEY)

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
PROMPT = ("Describe this image concisely for web accessibility alt-text, focusing on the main subject "
          "and context. Max 15 words. Reply with the alt text only - no quotes and no 'alt=' prefix.")

app = FastAPI(title="EAA Compliance Scanner API", version="0.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if CORS_ORIGINS.strip() == "*" else [o.strip() for o in CORS_ORIGINS.split(",") if o.strip()],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


class ScanRequest(BaseModel):
    url: str = Field(..., examples=["https://example.com"])
    max_per_type: int = Field(50, ge=1, le=500)
    use_ai: bool = True


# ---------------------------------------------------------------- Gemini ----
def _clean_alt(text: str) -> str:
    t = " ".join((text or "").split())
    t = t.strip('"\'` ')
    t = re.sub(r"^alt\s*=\s*", "", t, flags=re.I).strip('"\'` ')
    words = t.split()
    return " ".join(words[:20])          # hard cap: alt text must stay short


async def _image_bytes(client: httpx.AsyncClient, src: str):
    """Return (bytes, mime_type) for an image URL or data: URI."""
    if src.startswith("data:"):
        head, _, data = src.partition(",")
        mime = (head[5:].split(";")[0] or "image/jpeg").strip() or "image/jpeg"
        return base64.b64decode(data), mime

    r = await client.get(src, timeout=GEMINI_TIMEOUT_S, follow_redirects=True,
                         headers={"User-Agent": "Mozilla/5.0 (compatible; EAA-Scanner/0.2)"})
    r.raise_for_status()
    ctype = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
    if not ctype.startswith("image/"):
        raise ValueError(f"not an image ({ctype or 'unknown content type'})")
    if len(r.content) > MAX_IMAGE_BYTES:
        raise ValueError("image too large")
    if not r.content:
        raise ValueError("empty image")
    return r.content, ctype


async def describe_image(client: httpx.AsyncClient, src: str) -> str:
    """Ask Gemini Vision for a short alt-text description of one image."""
    raw, mime = await _image_bytes(client, src)
    body = {
        "contents": [{"parts": [
            {"text": PROMPT},
            {"inline_data": {"mime_type": mime, "data": base64.b64encode(raw).decode()}},
        ]}],
        "generationConfig": {"maxOutputTokens": 64, "temperature": 0.2},
    }
    r = await client.post(GEMINI_URL.format(model=GEMINI_MODEL),
                          params={"key": GEMINI_API_KEY}, json=body,
                          timeout=GEMINI_TIMEOUT_S)
    if r.status_code != 200:
        raise ValueError(f"gemini HTTP {r.status_code}")
    try:
        txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
    except Exception:
        raise ValueError("gemini returned no text")
    alt = _clean_alt(txt)
    if not alt:
        raise ValueError("empty alt text")
    return alt


async def enrich_alt_text(violations: list, client: Optional[httpx.AsyncClient] = None) -> dict:
    """Replace the template suggestion on missing_alt_text items with Gemini alt text.

    Every image call is wrapped in asyncio.wait_for(GEMINI_TIMEOUT_S) and all images
    run concurrently (semaphore AI_CONCURRENCY). Any failure -> template stays put.
    """
    targets = [v for v in violations if v.get("type") == "missing_alt_text"]
    stats = {"enabled": bool(GEMINI_API_KEY), "model": GEMINI_MODEL,
             "images_found": len(targets), "images_attempted": 0,
             "images_described": 0, "images_failed": 0, "seconds": 0.0}
    if not targets or not GEMINI_API_KEY:
        return stats

    todo = targets[:MAX_AI_IMAGES]
    stats["images_attempted"] = len(todo)
    stats["images_skipped_over_cap"] = max(0, len(targets) - len(todo))
    sem = asyncio.Semaphore(max(1, AI_CONCURRENCY))
    t0 = time.time()
    own_client = client is None
    if own_client:
        client = httpx.AsyncClient()

    async def one(v):
        detail = v.setdefault("detail", {})
        src = detail.get("src") or ""
        async with sem:
            try:
                alt = await asyncio.wait_for(describe_image(client, src), timeout=GEMINI_TIMEOUT_S)
                v["ai_fix_suggestion"] = f'Add alt="{alt}"'
                detail["ai_alt_text"] = alt
                detail["ai_status"] = "gemini"
                stats["images_described"] += 1
            except Exception as e:  # noqa: BLE001 - fallback is the point
                detail["ai_status"] = "fallback"
                detail["ai_error"] = f"{type(e).__name__}: {str(e)[:120]}"
                stats["images_failed"] += 1

    try:
        await asyncio.gather(*(one(v) for v in todo))
    finally:
        if own_client:
            await client.aclose()
    stats["seconds"] = round(time.time() - t0, 2)
    return stats


# ---------------------------------------------------------------- routes ----
@app.get("/health")
def health():
    return {"ok": True, "ai": bool(GEMINI_API_KEY), "model": GEMINI_MODEL if GEMINI_API_KEY else None}


@app.post("/api/scan")
async def api_scan(req: ScanRequest):
    url = req.url.strip()
    if not url:
        raise HTTPException(status_code=400, detail="url is required")
    if not url.startswith(("http://", "https://", "file://")):
        url = "https://" + url

    t0 = time.time()
    try:
        data = await asyncio.to_thread(eaa_scan.scan, url, SCAN_TIMEOUT_S)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Could not load the page: {type(e).__name__}: {str(e)[:200]}")

    violations, counts = eaa_scan.build_violations(data, req.max_per_type)
    ai_stats = {"enabled": bool(GEMINI_API_KEY), "model": GEMINI_MODEL, "images_described": 0,
                "images_failed": 0, "images_attempted": 0, "seconds": 0.0}
    if req.use_ai:
        ai_stats = await enrich_alt_text(violations)

    report = {
        "url_scanned": url,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "score": eaa_scan.score_for(counts),
        "page": data.get("scanned", {}),
        "summary": {
            "total_violations": sum(counts.values()),
            "by_type": {t: counts.get(t, 0) for t in eaa_scan.SEVERITY},
            "by_severity": {
                s: sum(counts.get(t, 0) for t in eaa_scan.SEVERITY if eaa_scan.SEVERITY[t] == s)
                for s in ("high", "medium", "low")
            },
            "max_listed_per_type": req.max_per_type,
        },
        "ai": ai_stats,
        "scan_seconds": round(time.time() - t0, 2),
        "violations": violations,
    }
    return report


# -------------------------------------------------------------- waitlist ----
class WaitlistRequest(BaseModel):
    email: str


def _sb_headers() -> dict:
    return {
        "apikey": SUPABASE_KEY,
        "Authorization": "Bearer " + SUPABASE_KEY,
        "Content-Type": "application/json",
    }


@app.post("/api/waitlist")
async def api_waitlist(req: WaitlistRequest):
    """Save one waitlist email to Supabase (JSONL file fallback when Supabase is not set up)."""
    email = req.email.strip().lower()
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email) or len(email) > 254:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")

    if SUPABASE_READY:
        url = SUPABASE_URL.rstrip("/") + "/rest/v1/waitlist"
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                r = await client.post(url, headers={**_sb_headers(), "Prefer": "return=minimal"},
                                      json={"email": email})
        except Exception:  # noqa: BLE001
            raise HTTPException(status_code=500, detail="Could not save your email. Please try again.")
        if r.status_code in (200, 201):
            return {"ok": True, "message": "Added to the waitlist"}
        if r.status_code == 409 or "23505" in (r.text or ""):
            return {"ok": True, "message": "Already on the list"}
        raise HTTPException(status_code=500, detail="Could not save your email. Please try again.")

    row = {"email": email, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    try:
        with open(WAITLIST_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=500, detail="Could not save your email. Please try again.")
    return {"ok": True, "message": "Added to the waitlist"}


@app.get("/api/waitlist/count")
async def api_waitlist_count():
    if SUPABASE_READY:
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                r = await client.get(SUPABASE_URL.rstrip("/") + "/rest/v1/waitlist",
                                     headers={**_sb_headers(), "Prefer": "count=exact", "Range": "0-0"},
                                     params={"select": "id"})
            cr = r.headers.get("content-range", "")
            if "/" in cr and cr.rsplit("/", 1)[-1].isdigit():
                return {"count": int(cr.rsplit("/", 1)[-1])}
        except Exception:  # noqa: BLE001
            pass
        return {"count": None}
    try:
        with open(WAITLIST_FILE, "r", encoding="utf-8") as f:
            return {"count": sum(1 for line in f if line.strip())}
    except Exception:  # noqa: BLE001
        return {"count": 0}
