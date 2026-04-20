"""
Smart Content Hub – Image Renderer
Template: @wealth style — dramatic photo/AI composite + massive yellow headline at bottom.
Image sources (priority order):
  1. Imagen 3 via Gemini API (AI-generated composites, perfectly on-topic)
  2. Pexels (free real photos)
  3. Unsplash (fallback)
  4. Gradient (last resort)
"""

import io
import logging
import random
import re
from pathlib import Path
from typing import List, Optional

import requests as http_requests
from PIL import Image, ImageDraw, ImageFont, ImageEnhance, ImageFilter

import config

log = logging.getLogger(__name__)

# Gold/yellow — matches the @wealth viral template
HEADLINE_COLOR = (255, 215, 0)
WATERMARK_COLOR = (200, 200, 200)


# ── Font Loader ──────────────────────────────────────────────────────────────

def _load_font(name: str, size: int) -> ImageFont.FreeTypeFont:
    candidates = [
        config.FONTS_DIR / name,
        Path("C:/Windows/Fonts/impact.ttf"),
        Path("C:/Windows/Fonts/arialbd.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    for p in candidates:
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size)
            except Exception:
                continue
    return ImageFont.load_default()


# ── Text Helpers ─────────────────────────────────────────────────────────────

def _wrap_text(text: str, font, max_w: int) -> List[str]:
    # Strip curly-brace markup (legacy from old prompts)
    text = re.sub(r'\{([^}]+)\}', r'\1', text)
    words = text.split()
    lines, cur = [], ""
    for word in words:
        test = (cur + " " + word).strip()
        if font.getbbox(test)[2] <= max_w:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def _render_headline(draw, lines: List[str], start_y: int, W: int,
                     font, line_spacing: int = 8, shadow_offset: int = 4) -> int:
    y = start_y
    for line in lines:
        line = re.sub(r'\{([^}]+)\}', r'\1', line.strip())
        if not line:
            y += line_spacing
            continue
        tw = font.getbbox(line)[2]
        sx = (W - tw) // 2

        # Drop shadow
        draw.text((sx + shadow_offset, y + shadow_offset), line,
                  font=font, fill=(0, 0, 0, 200))
        # Yellow headline
        draw.text((sx, y), line, font=font, fill=HEADLINE_COLOR)

        y += font.size + line_spacing
    return y


# ── Image Sources ─────────────────────────────────────────────────────────────

def _fetch_dalle3(query: str, topic: str) -> Optional[bytes]:
    if not config.OPENAI_API_KEY:
        return None
    try:
        from openai import OpenAI
        client = OpenAI(api_key=config.OPENAI_API_KEY)
        prompt = (
            f"Dramatic editorial composite photo for a breaking news post about: {query}. "
            f"Topic: {topic}. "
            "Style: cinematic, high-contrast, dark moody lighting, photorealistic, "
            "news magazine cover quality. Include relevant people, flags, landmarks, or "
            "symbolic objects that make the story instantly recognisable. "
            "No text, no watermarks, no logos. Square format."
        )
        response = client.images.generate(
            model="dall-e-3",
            prompt=prompt,
            size="1024x1024",
            quality="standard",
            style="vivid",
            n=1,
            response_format="url",
        )
        img_url = response.data[0].url
        img_bytes = http_requests.get(img_url, timeout=30).content
        log.info("  DALL-E 3 generated for: %s", query[:50])
        return img_bytes
    except Exception as exc:
        log.warning("DALL-E 3 failed (%s)", exc)
        return None


def _fetch_pexels(query: str, used_ids: set) -> Optional[bytes]:
    if not config.PEXELS_API_KEY:
        return None
    try:
        resp = http_requests.get(
            "https://api.pexels.com/v1/search",
            headers={"Authorization": config.PEXELS_API_KEY},
            params={"query": query, "per_page": 20, "orientation": "square"},
            timeout=15,
        )
        resp.raise_for_status()
        photos = [p for p in resp.json().get("photos", []) if str(p["id"]) not in used_ids]
        if not photos:
            return None
        photo = random.choice(photos[:10])
        used_ids.add(str(photo["id"]))
        img_resp = http_requests.get(photo["src"]["large"], timeout=20)
        log.info("  Pexels photo by %s", photo.get("photographer", "unknown"))
        return img_resp.content
    except Exception as exc:
        log.warning("Pexels failed (%s)", exc)
        return None


def _fetch_unsplash(query: str, used_ids: set) -> Optional[bytes]:
    if not config.UNSPLASH_ACCESS_KEY:
        return None
    try:
        resp = http_requests.get(
            "https://api.unsplash.com/search/photos",
            params={"query": query, "orientation": "squarish",
                    "per_page": 20, "content_filter": "high"},
            headers={"Authorization": f"Client-ID {config.UNSPLASH_ACCESS_KEY}"},
            timeout=15,
        )
        resp.raise_for_status()
        results = [r for r in resp.json().get("results", []) if r["id"] not in used_ids]
        if not results:
            return None
        photo = random.choice(results[:8])
        used_ids.add(photo["id"])
        img_resp = http_requests.get(photo["urls"]["regular"], timeout=20)
        log.info("  Unsplash photo by %s", photo.get("user", {}).get("name", "unknown"))
        return img_resp.content
    except Exception as exc:
        log.warning("Unsplash failed (%s)", exc)
        return None


def fetch_slide_image(query: str, topic: str, output_path: Path, used_ids: set) -> Optional[Path]:
    """Fetch image: DALL-E 3 → Pexels → Unsplash → None (gradient fallback)."""
    raw = (
        _fetch_dalle3(query, topic)
        or _fetch_pexels(query, used_ids)
        or _fetch_unsplash(query, used_ids)
    )
    if not raw:
        return None
    try:
        img = Image.open(io.BytesIO(raw)).convert("RGB")
        img = _resize_crop(img, config.IMAGE_SIZE)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(str(output_path), "PNG")
        return output_path
    except Exception as exc:
        log.warning("Image save failed (%s)", exc)
        return None


def _resize_crop(img: Image.Image, target: tuple) -> Image.Image:
    tw, th = target
    iw, ih = img.size
    scale  = max(tw / iw, th / ih)
    nw, nh = int(iw * scale), int(ih * scale)
    img    = img.resize((nw, nh), Image.LANCZOS)
    left   = (nw - tw) // 2
    top    = (nh - th) // 2
    return img.crop((left, top, left + tw, top + th))


# ── Gradient Background ───────────────────────────────────────────────────────

def _gradient_bg(size=(1080, 1080)) -> Image.Image:
    w, h = size
    img  = Image.new("RGB", size)
    draw = ImageDraw.Draw(img)
    c1, c2 = (5, 5, 15), (15, 8, 5)
    for y in range(h):
        t = y / h
        draw.line([(0, y), (w, y)], fill=(
            int(c1[0] + (c2[0]-c1[0])*t),
            int(c1[1] + (c2[1]-c1[1])*t),
            int(c1[2] + (c2[2]-c1[2])*t),
        ))
    return img


# ── Slide Renderer ────────────────────────────────────────────────────────────

def render_slide(
    slide_index: int,
    total_slides: int,
    headline: str,
    body: str,
    topic: str,
    bg_image_path: Optional[Path] = None,
) -> Image.Image:
    W, H = config.IMAGE_SIZE

    # Large Impact-style headline font
    h_size  = int(W * 0.110) if slide_index == 0 else int(W * 0.095)
    h_font  = _load_font("BebasNeue-Regular.ttf", h_size)
    wm_font = _load_font("BebasNeue-Regular.ttf", int(W * 0.022))

    # Background
    if bg_image_path and bg_image_path.exists():
        img = Image.open(str(bg_image_path)).convert("RGB")
        img = _resize_crop(img, (W, H))
    else:
        img = _gradient_bg()

    # Heavy dark gradient over bottom 55% — makes yellow text pop
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    for y in range(H):
        t = max(0.0, (y - H * 0.38) / (H * 0.62))
        a = int(230 * (t ** 0.55))
        ov.paste((0, 0, 0, a), (0, y, W, y + 1))
    # Subtle top vignette
    for y in range(int(H * 0.12)):
        a = int(120 * (1 - y / (H * 0.12)))
        ov.paste((0, 0, 0, a), (0, y, W, y + 1))
    img = Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")

    draw = ImageDraw.Draw(img)

    # Word-wrap headline from explicit \n splits + wrap overflow
    lines = []
    for raw_line in headline.replace("\\n", "\n").split("\n"):
        cleaned = re.sub(r'\{([^}]+)\}', r'\1', raw_line.strip())
        if cleaned:
            lines.extend(_wrap_text(cleaned, h_font, W - 80))
    lines = lines[:4]

    # Measure total text block height
    line_h     = h_font.size + 8
    block_h    = len(lines) * line_h
    bottom_pad = 60
    block_top  = H - bottom_pad - block_h
    block_top  = max(block_top, int(H * 0.50))  # never above midpoint

    _render_headline(draw, lines, block_top, W, h_font, line_spacing=8)

    # Channel watermark — top-left, subtle
    draw.text((28, 26), config.CHANNEL_HANDLE, font=wm_font, fill=(180, 180, 180, 200))

    # Slide counter — top-right, subtle
    num_txt = f"{slide_index + 1} / {total_slides}"
    nw = wm_font.getbbox(num_txt)[2]
    draw.text((W - nw - 28, 26), num_txt, font=wm_font, fill=(180, 180, 180, 200))

    return img


# ── Public API ────────────────────────────────────────────────────────────────

def render_carousel(post: dict, story: dict, output_dir: Path) -> List[Path]:
    slides    = post["slides"]
    total     = len(slides)
    topic     = story["topic"]
    output_dir.mkdir(parents=True, exist_ok=True)
    paths     = []
    used_ids  = set()

    for i, slide in enumerate(slides):
        bg_path = fetch_slide_image(
            query=slide.get("image_search_query", topic),
            topic=topic,
            output_path=output_dir / f"bg_{i+1:02d}.jpg",
            used_ids=used_ids,
        )
        img = render_slide(
            slide_index=i,
            total_slides=total,
            headline=slide["headline"],
            body=slide.get("body", ""),
            topic=topic,
            bg_image_path=bg_path,
        )
        p = output_dir / f"slide_{i+1:02d}.png"
        img.save(str(p), "PNG", optimize=True)
        paths.append(p)
        log.info("Slide %d/%d → %s", i+1, total, p.name)

    return paths
