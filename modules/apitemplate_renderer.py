"""
Smart Content Hub – APITemplate.io Slide Renderer

Flow per slide:
  1. Generate background image via DALL-E 3 (returns temp URL)
  2. POST to APITemplate with template vars → download_url (PDF)
  3. Convert PDF page → PNG via PyMuPDF
  4. Save PNG to output dir

Templates (all 1080×1350 portrait):
  SCH-01-Hook    — vars: bg_image_url, quote, issue
  SCH-02-Content — vars: bg_image_url, quote, page_number
  SCH-03-CTA     — vars: bg_image_url, quote, eyebrow, subtext
"""

import io
import logging
import re
from pathlib import Path
from typing import List, Optional

import requests as http_requests
from PIL import Image

import config

log = logging.getLogger(__name__)

APITEMPLATE_BASE = "https://rest.apitemplate.io/v2"


# ── DALL-E 3 background image ─────────────────────────────────────────────

def _dalle3_url(query: str, topic: str) -> Optional[str]:
    """Generate a background image via DALL-E 3. Returns temporary URL."""
    if not config.OPENAI_API_KEY:
        return None
    try:
        from openai import OpenAI
        client = OpenAI(api_key=config.OPENAI_API_KEY)
        prompt = (
            f"Dramatic editorial composite photo for a breaking news post about: {query}. "
            f"Topic: {topic}. "
            "Style: cinematic, high-contrast, dark moody lighting, photorealistic, "
            "news magazine cover quality. Include relevant people, flags, landmarks or "
            "symbolic objects. No text, no watermarks. Portrait format."
        )
        resp = client.images.generate(
            model="dall-e-3",
            prompt=prompt,
            size="1024x1024",
            quality="standard",
            style="vivid",
            n=1,
            response_format="url",
        )
        url = resp.data[0].url
        log.info("  DALL-E 3 bg: %s", query[:50])
        return url
    except Exception as exc:
        log.warning("DALL-E 3 failed (%s)", exc)
        return None


def _pexels_url(query: str, used_ids: set) -> Optional[str]:
    """Fallback: fetch a Pexels photo URL."""
    if not config.PEXELS_API_KEY:
        return None
    try:
        import random
        resp = http_requests.get(
            "https://api.pexels.com/v1/search",
            headers={"Authorization": config.PEXELS_API_KEY},
            params={"query": query, "per_page": 15, "orientation": "portrait"},
            timeout=15,
        )
        resp.raise_for_status()
        photos = [p for p in resp.json().get("photos", []) if str(p["id"]) not in used_ids]
        if not photos:
            return None
        photo = random.choice(photos[:8])
        used_ids.add(str(photo["id"]))
        log.info("  Pexels bg: %s", photo.get("photographer", "unknown"))
        return photo["src"]["large2x"]
    except Exception as exc:
        log.warning("Pexels failed (%s)", exc)
        return None


# ── APITemplate PDF renderer ──────────────────────────────────────────────

def _render_pdf_bytes(template_id: str, variables: dict) -> Optional[bytes]:
    """POST to APITemplate, download and return PDF bytes."""
    try:
        resp = http_requests.post(
            f"{APITEMPLATE_BASE}/create-pdf",
            params={"template_id": template_id},
            json=variables,
            headers={"X-API-KEY": config.APITEMPLATE_API_KEY},
            timeout=45,
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("status") != "success":
            log.warning("APITemplate error: %s", data)
            return None
        pdf_url = data["download_url"]
        pdf_resp = http_requests.get(pdf_url, timeout=30)
        pdf_resp.raise_for_status()
        log.info("  APITemplate PDF rendered (%d bytes)", len(pdf_resp.content))
        return pdf_resp.content
    except Exception as exc:
        log.warning("APITemplate render failed (%s)", exc)
        return None


def _pdf_to_png(pdf_bytes: bytes, target_w: int = 1080, target_h: int = 1350) -> Optional[bytes]:
    """Convert first PDF page to PNG bytes at target resolution."""
    try:
        import fitz
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        page = doc[0]
        pw, ph = page.rect.width, page.rect.height
        zoom = max(target_w / pw, target_h / ph)
        mat  = fitz.Matrix(zoom, zoom)
        pix  = page.get_pixmap(matrix=mat, alpha=False)
        raw  = pix.tobytes("png")
        doc.close()

        # Crop/resize to exact target
        img = Image.open(io.BytesIO(raw)).convert("RGB")
        iw, ih = img.size
        left = (iw - target_w) // 2
        top  = (ih - target_h) // 2
        img  = img.crop((left, top, left + target_w, top + target_h))
        buf  = io.BytesIO()
        img.save(buf, "PNG", optimize=True)
        return buf.getvalue()
    except Exception as exc:
        log.warning("PDF→PNG conversion failed (%s)", exc)
        return None


# ── Headline cleaner ──────────────────────────────────────────────────────

def _clean_headline(text: str) -> str:
    """Strip curly braces, collapse newlines to spaces for APITemplate quote field."""
    text = re.sub(r'\{([^}]+)\}', r'\1', text)
    return text.replace("\\n", " ").replace("\n", " ").strip().upper()


# ── Public API ────────────────────────────────────────────────────────────

def render_carousel(post: dict, story: dict, output_dir: Path) -> List[Path]:
    """
    Render all slides using APITemplate + DALL-E 3.
    Returns list of PNG paths. Falls back to empty list on total failure.
    """
    if not config.APITEMPLATE_API_KEY:
        raise RuntimeError("APITEMPLATE_API_KEY not set")

    slides    = post["slides"]
    total     = len(slides)
    topic     = story["topic"]
    output_dir.mkdir(parents=True, exist_ok=True)
    paths: List[Path] = []
    used_ids  = set()

    for i, slide in enumerate(slides):
        query   = slide.get("image_search_query", topic)
        is_hook = (i == 0)
        is_cta  = (i == total - 1)
        headline = _clean_headline(slide["headline"])

        # Background image URL
        bg_url = _dalle3_url(query, topic) or _pexels_url(query, used_ids) or ""

        # Select template + variables
        if is_cta:
            template_id = config.APITEMPLATE_CTA
            variables   = {
                "bg_image_url": bg_url,
                "quote":        headline,
                "eyebrow":      "FOLLOW FOR MORE",
                "subtext":      f"Daily AI, Tech & World News — {config.CHANNEL_HANDLE}",
            }
        elif is_hook:
            template_id = config.APITEMPLATE_HOOK
            variables   = {
                "bg_image_url": bg_url,
                "quote":        headline,
                "issue":        f"01 / {total:02d}",
            }
        else:
            template_id = config.APITEMPLATE_CONTENT
            variables   = {
                "bg_image_url": bg_url,
                "quote":        headline,
                "page_number":  f"{i+1:02d} / {total:02d}",
            }

        # Render PDF → PNG
        pdf_bytes = _render_pdf_bytes(template_id, variables)
        if not pdf_bytes:
            log.error("Slide %d/%d: APITemplate returned no PDF", i+1, total)
            continue

        png_bytes = _pdf_to_png(pdf_bytes)
        if not png_bytes:
            log.error("Slide %d/%d: PDF→PNG conversion failed", i+1, total)
            continue

        p = output_dir / f"slide_{i+1:02d}.png"
        p.write_bytes(png_bytes)
        paths.append(p)
        log.info("Slide %d/%d → %s", i+1, total, p.name)

    return paths
