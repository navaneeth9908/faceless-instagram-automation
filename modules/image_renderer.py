"""
Smart Content Hub – PIL Carousel Renderer
Design: Business Bulls inspired — full-bleed real photos, dark overlay, bold white headlines.

  Slide 1  (Cover)  : Full photo + gradient overlay + header strip + topic badge + headline
  Slides 2-6 (Body) : Full photo + uniform dark overlay + brand watermark + headline + body
  Slide 7   (CTA)   : Full photo + heavy overlay + rotating CTA text + handle

Fonts: Anton-Regular.ttf (headlines), Oswald-Bold.ttf (body)
Image priority: Unsplash → Pexels → gpt-image-1
No emojis. All text ALL CAPS.
"""

import base64
import io
import logging
import random
import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Optional

import requests as http_requests
from PIL import Image, ImageDraw, ImageFont

import config

log = logging.getLogger(__name__)

# ── Design constants ──────────────────────────────────────────────────────────
W, H        = 1080, 1350
BLUE        = (41, 169, 232)     # #29A9E8
WHITE       = (255, 255, 255)
BLACK       = (0,   0,   0)
DARK_PANEL  = (8,   8,   8)
GREY        = (180, 180, 180)
BRAND_TEXT  = "SMART CONTENT HUB"
HUD_H       = 88


# ── Font helpers ──────────────────────────────────────────────────────────────

def _load_font(preferred: str, size: int) -> ImageFont.FreeTypeFont:
    # Only use project fonts — no system font fallbacks to ensure consistent style
    p = config.FONTS_DIR / preferred
    if p.exists():
        try:
            return ImageFont.truetype(str(p), size)
        except Exception as exc:
            log.warning("Failed to load %s: %s", preferred, exc)
    log.warning("Font %s missing from assets/fonts/ — using PIL default", preferred)
    return ImageFont.load_default()


def _anton(size: int) -> ImageFont.FreeTypeFont:
    return _load_font("Anton-Regular.ttf", size)


def _oswald(size: int) -> ImageFont.FreeTypeFont:
    return _load_font("Oswald-Bold.ttf", size)


# ── Drawing helpers ───────────────────────────────────────────────────────────

def _tw(font, text: str) -> int:
    return font.getbbox(text)[2]


def _fit_font(lines: List[str], loader, max_size: int, max_w: int) -> ImageFont.FreeTypeFont:
    size = max_size
    while size > 52:
        font = loader(size)
        if all(_tw(font, ln) <= max_w for ln in lines):
            return font
        size -= 4
    return loader(size)


def _draw_words_alternating(draw: ImageDraw.ImageDraw, lines: list, font,
                            text_y: int, colors: tuple, shadow: bool = True) -> int:
    """Draw headline words alternating colors per word (@technology style). Returns final y."""
    color_idx = 0
    for line in lines:
        words = line.split()
        widths = [_tw(font, w) for w in words]
        space_w = _tw(font, " ")
        line_w = sum(widths) + space_w * (len(words) - 1)
        x = (W - line_w) // 2
        for i, (word, ww) in enumerate(zip(words, widths)):
            color = colors[color_idx % 2]
            if shadow:
                draw.text((x + 3, text_y + 3), word, font=font, fill=BLACK)
            draw.text((x, text_y), word, font=font, fill=color)
            x += ww + space_w
            color_idx += 1
        text_y += font.size + 18
    return text_y


def _shadow_text(draw: ImageDraw.ImageDraw, xy, text: str, font, color, offset: int = 3):
    x, y = xy
    draw.text((x + offset, y + offset), text, font=font, fill=(0, 0, 0))
    draw.text((x, y), text, font=font, fill=color)


def _wrap_body(text: str, font, max_w: int) -> List[str]:
    text = re.sub(r'\{([^}]+)\}', r'\1', text).strip().upper()
    words = text.split()
    lines, cur = [], ""
    for word in words:
        test = (cur + " " + word).strip()
        if _tw(font, test) <= max_w:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def _parse_headline(headline: str) -> List[str]:
    raw = headline.replace("\\n", "\n")
    lines = [
        re.sub(r'\{([^}]+)\}', r'\1', ln).strip().upper()
        for ln in raw.split("\n") if ln.strip()
    ]
    fixed = []
    for ln in lines:
        if ln.endswith("SWIPE >") and len(ln) > len("SWIPE >"):
            before = ln[: -len("SWIPE >")].strip()
            if before:
                fixed.append(before)
            fixed.append("SWIPE >")
        else:
            fixed.append(ln)
    return [l for l in fixed if l != "SWIPE >"][:4]


# ── Overlay helpers ───────────────────────────────────────────────────────────

def _uniform_overlay(img: Image.Image, alpha: int = 170) -> Image.Image:
    """Flat dark overlay — photo still visible through it."""
    ov = Image.new("RGBA", (W, H), (0, 0, 0, alpha))
    return Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")


def _gradient_overlay(img: Image.Image,
                      top_alpha: int = 60, bottom_alpha: int = 230) -> Image.Image:
    """Gradient overlay: lighter at top (photo pops), heavy at bottom (text readable)."""
    ov   = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(ov)
    for y in range(H):
        t = y / H
        a = int(top_alpha + (bottom_alpha - top_alpha) * (t ** 0.65))
        draw.line([(0, y), (W, y)], fill=(0, 0, 0, a))
    return Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")


def _bottom_gradient_overlay(img: Image.Image, text_zone_pct: float = 0.48) -> Image.Image:
    """@technology style: image fully visible at top, dark gradient only behind bottom text zone."""
    ov   = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(ov)
    text_start = int(H * (1 - text_zone_pct))
    for y in range(H):
        if y < text_start:
            a = 0
        else:
            t = (y - text_start) / (H - text_start)
            a = int((t ** 0.55) * 215)
        draw.line([(0, y), (W, y)], fill=(0, 0, 0, a))
    return Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")


# ── Image fetching ────────────────────────────────────────────────────────────

def _fetch_unsplash(query: str, used_ids: set) -> Optional[bytes]:
    if not config.UNSPLASH_ACCESS_KEY:
        return None
    try:
        resp = http_requests.get(
            "https://api.unsplash.com/search/photos",
            params={"query": query, "orientation": "portrait", "per_page": 20},
            headers={"Authorization": f"Client-ID {config.UNSPLASH_ACCESS_KEY}"},
            timeout=15,
        )
        resp.raise_for_status()
        results = [r for r in resp.json().get("results", []) if r["id"] not in used_ids]
        if not results:
            return None
        photo = random.choice(results[:10])
        used_ids.add(photo["id"])
        url = photo["urls"].get("full") or photo["urls"]["regular"]
        return http_requests.get(url, timeout=25).content
    except Exception as exc:
        log.warning("Unsplash failed (%s)", exc)
        return None


def _fetch_pexels(query: str, used_ids: set) -> Optional[bytes]:
    if not config.PEXELS_API_KEY:
        return None
    try:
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
        return http_requests.get(photo["src"]["large2x"], timeout=25).content
    except Exception as exc:
        log.warning("Pexels failed (%s)", exc)
        return None


def _build_image_prompt(query: str, topic: str = "") -> str:
    """Kept for backward-compat with apitemplate_renderer."""
    return (
        f"Editorial news photography: {query}. "
        "Cinematic lighting, photorealistic, shallow depth of field, dark moody background. "
        "No text, signs, or labels anywhere."
    )


def _fetch_replicate_gpt_image(query: str, topic: str) -> Optional[bytes]:
    """openai/gpt-image-2 via Replicate — high-fidelity photorealistic images."""
    if not config.REPLICATE_API_TOKEN:
        return None
    try:
        import replicate
        import os
        os.environ["REPLICATE_API_TOKEN"] = config.REPLICATE_API_TOKEN

        prompt = (
            f"Photorealistic editorial news photograph: {query}. "
            "Cinematic lighting, shallow depth of field, professional magazine quality, "
            "dramatic color grading, dark moody atmosphere. "
            "No text, signs, labels, banners, newspapers, screens, or any readable characters anywhere."
        )
        output = replicate.run(
            "openai/gpt-image-2",
            input={
                "prompt":        prompt,
                "size":          "1024x1536",
                "quality":       "high",
                "output_format": "jpg",
                "n":             1,
            },
        )
        # output is a FileOutput, URL string, or list thereof
        if hasattr(output, "__iter__") and not isinstance(output, (str, bytes)):
            items = list(output)
            raw = items[0].read() if hasattr(items[0], "read") else None
            if raw:
                return raw
            url = str(items[0])
        else:
            url = str(output)
        resp = http_requests.get(url, timeout=60)
        resp.raise_for_status()
        return resp.content
    except Exception as exc:
        log.warning("Replicate gpt-image-2 failed (%s)", exc)
        return None


def _fill_crop(img: Image.Image, tw: int, th: int) -> Image.Image:
    iw, ih = img.size
    scale  = max(tw / iw, th / ih)
    nw, nh = int(iw * scale), int(ih * scale)
    img    = img.resize((nw, nh), Image.LANCZOS)
    left   = (nw - tw) // 2
    top    = (nh - th) // 2
    return img.crop((left, top, left + tw, top + th))


def _gradient_bg(tw: int = W, th: int = H) -> Image.Image:
    img  = Image.new("RGB", (tw, th))
    draw = ImageDraw.Draw(img)
    for y in range(th):
        t = y / th
        draw.line([(0, y), (tw, y)],
                  fill=(int(5 + 20 * t), int(5 + 8 * t), int(15 + 30 * t)))
    return img


_used_ids_lock   = threading.Lock()
_comp_imgs_lock  = threading.Lock()


def _fetch_competitor(pool: list, used_set: set) -> Optional[bytes]:
    """Pick a random unused competitor image from local cache."""
    with _comp_imgs_lock:
        available = [p for p in pool if p not in used_set]
        if not available:
            available = pool[:]  # allow reuse once exhausted
        if not available:
            return None
        path = random.choice(available)
        used_set.add(path)
    try:
        return open(path, "rb").read()
    except Exception:
        return None


def _load_image(query: str, topic: str, used_ids: set,
                competitor_pool: list = None, comp_used: set = None,
                tw: int = W, th: int = H) -> Image.Image:
    """Competitor image first → FLUX 1.1 Pro (Replicate) → Unsplash/Pexels → gradient."""
    raw = None

    # 1. Competitor images from local cache (scraped from viral competitor posts)
    if competitor_pool:
        raw = _fetch_competitor(competitor_pool, comp_used or set())

    # 2. gpt-image-2 via Replicate
    if not raw:
        raw = _fetch_replicate_gpt_image(query, topic)

    # 3. Stock photo fallbacks
    if not raw:
        with _used_ids_lock:
            raw = _fetch_unsplash(query, used_ids) or _fetch_pexels(query, used_ids)

    if raw:
        try:
            return _fill_crop(Image.open(io.BytesIO(raw)).convert("RGB"), tw, th)
        except Exception as exc:
            log.warning("Image decode failed (%s)", exc)
    return _gradient_bg(tw, th)


def _prefetch_images(slides: list, topic: str, used_ids: set,
                     competitor_pool: list = None) -> Dict[int, Image.Image]:
    comp_used: set = set()

    def fetch_one(idx_slide):
        idx, slide = idx_slide
        query = slide.get("image_search_query", topic)
        img   = _load_image(query, topic, used_ids,
                            competitor_pool=competitor_pool, comp_used=comp_used)
        log.info("  Image %d/%d ready", idx + 1, len(slides))
        return idx, img

    images: Dict[int, Image.Image] = {}
    with ThreadPoolExecutor(max_workers=len(slides)) as ex:
        futures = {ex.submit(fetch_one, (i, s)): i for i, s in enumerate(slides)}
        for f in as_completed(futures):
            idx, img = f.result()
            images[idx] = img
    return images


# ── Slide builders ────────────────────────────────────────────────────────────

def _build_cover(slide: dict, topic: str, img: Image.Image) -> Image.Image:
    """Cover: @technology style — bright image, bottom gradient only, word-level blue/white, body text."""
    img  = _bottom_gradient_overlay(img, text_zone_pct=0.50)
    draw = ImageDraw.Draw(img)

    # Badge top-right — small, semi-transparent dark pill
    badge_font = _oswald(26)
    badge_text = topic.upper()
    bw = _tw(badge_font, badge_text) + 20
    draw.rectangle([(W - bw - 14, 14), (W - 14, 14 + 34)], fill=(0, 0, 0))
    draw.text((W - bw - 5, 17), badge_text, font=badge_font, fill=WHITE)

    # Layout: calculate from bottom up
    body      = slide.get("body", "").strip()
    body_font = _oswald(31)
    body_lines = _wrap_body(body, body_font, W - 60)[:4] if body else []
    body_h     = len(body_lines) * (body_font.size + 9) + 14 if body_lines else 0

    swipe_font = _oswald(29)
    swipe_txt  = "SWIPE FOR MORE >"
    swipe_h    = swipe_font.size + 20

    lines   = _parse_headline(slide["headline"])
    h_font  = _fit_font(lines, _anton, max_size=165, max_w=W - 40)
    block_h = len(lines) * (h_font.size + 18)

    total   = block_h + body_h + swipe_h
    text_y  = H - total - 36

    # Headline — alternating blue/white per word
    text_y = _draw_words_alternating(draw, lines, h_font, text_y, (WHITE, BLUE))
    text_y += 10

    # Body text on slide
    if body_lines:
        for line in body_lines:
            x = (W - _tw(body_font, line)) // 2
            draw.text((x + 2, text_y + 2), line, font=body_font, fill=BLACK)
            draw.text((x, text_y), line, font=body_font, fill=WHITE)
            text_y += body_font.size + 9
        text_y += 12

    # Swipe prompt
    draw.text(((W - _tw(swipe_font, swipe_txt)) // 2, text_y),
              swipe_txt, font=swipe_font, fill=BLUE)

    return img


def _build_content(slide: dict, img: Image.Image,
                   slide_num: int, total: int) -> Image.Image:
    """Body slide: bright image, bottom gradient only, word-level blue/white headline."""
    img  = _bottom_gradient_overlay(img, text_zone_pct=0.60)
    draw = ImageDraw.Draw(img)

    # Brand watermark — top left, small dark pill for readability on bright image
    brand_font = _oswald(30)
    bx, by     = 18, 18
    bw = _tw(brand_font, BRAND_TEXT) + 20
    draw.rectangle([(bx - 6, by - 4), (bx + bw, by + brand_font.size + 8)],
                   fill=(0, 0, 0, 180) if hasattr(Image, 'RGBA') else (0, 0, 0))
    draw.text((bx, by), BRAND_TEXT, font=brand_font, fill=WHITE)

    # Slide counter — top right pill
    num_font = _oswald(30)
    num_txt  = f"{slide_num} / {total - 1}"
    nw = _tw(num_font, num_txt) + 20
    nx = W - nw - 12
    draw.rectangle([(nx - 6, by - 4), (nx + nw, by + num_font.size + 8)], fill=BLUE)
    draw.text((nx, by), num_txt, font=num_font, fill=WHITE)

    # Headline — bottom zone, word-level alternating blue/white
    lines   = _parse_headline(slide["headline"])
    h_font  = _fit_font(lines, _anton, max_size=132, max_w=W - 60)
    line_h  = h_font.size + 18
    block_h = len(lines) * line_h

    # Body text
    body = slide.get("body", "").strip()
    body_font  = _oswald(33)
    body_lines = _wrap_body(body, body_font, W - 80)[:4] if body else []
    body_h     = len(body_lines) * (body_font.size + 10) + 16 if body_lines else 0

    total_h = block_h + body_h
    text_y  = H - total_h - 50

    text_y = _draw_words_alternating(draw, lines, h_font, text_y, (WHITE, BLUE))

    if body_lines:
        sep_y = text_y + 14
        draw.rectangle([(80, sep_y), (W - 80, sep_y + 3)], fill=BLUE)
        sep_y += 18
        body_colors = [WHITE, BLUE]
        for idx, line in enumerate(body_lines):
            x = (W - _tw(body_font, line)) // 2
            draw.text((x + 2, sep_y + 2), line, font=body_font, fill=BLACK)
            draw.text((x, sep_y), line, font=body_font, fill=body_colors[idx % 2])
            sep_y += body_font.size + 10

    return img


_CTA_VARIANTS = [
    ["WE SHARE CONTENT", "THAT WILL TEACH YOU", "SOMETHING NEW", "EVERYDAY"],
    ["DAILY AI", "TECH AND", "WORLD NEWS", "IN 60 SECONDS"],
    ["THE STORIES", "BIG MEDIA", "WON'T TELL", "YOU"],
    ["FOLLOW TO STAY", "AHEAD OF", "EVERY TREND", "THAT MATTERS"],
    ["THE WORLD", "IS CHANGING", "FAST. WE", "COVER IT ALL."],
]


def _build_cta(slide: dict, img: Image.Image) -> Image.Image:
    """CTA slide: heavy overlay, centered rotating CTA, channel handle."""
    img  = _uniform_overlay(img, alpha=205)
    draw = ImageDraw.Draw(img)

    # Brand watermark top right
    brand_font = _anton(34)
    bw = _tw(brand_font, BRAND_TEXT)
    draw.text((W - bw - 24, 24), BRAND_TEXT, font=brand_font, fill=WHITE)
    draw.rectangle([(W - bw - 24, 24 + brand_font.size + 6),
                    (W - 24, 24 + brand_font.size + 10)], fill=BLUE)

    # Rotating CTA text — centered
    cta_lines = random.choice(_CTA_VARIANTS)
    h_font    = _fit_font(cta_lines, _anton, max_size=122, max_w=W - 60)
    line_h    = h_font.size + 18
    block_h   = len(cta_lines) * line_h
    text_y    = (H - block_h) // 2 - 30

    colors = [WHITE, BLUE]
    for idx, line in enumerate(cta_lines):
        color = colors[idx % 2]
        x = (W - _tw(h_font, line)) // 2
        _shadow_text(draw, (x, text_y), line, h_font, color)
        text_y += h_font.size + 16

    # Accent line below CTA
    draw.rectangle([(120, text_y + 14), (W - 120, text_y + 18)], fill=BLUE)

    # Channel handle at bottom
    handle_font = _oswald(58)
    hw = _tw(handle_font, config.CHANNEL_HANDLE)
    draw.text(((W - hw) // 2, H - 120),
              config.CHANNEL_HANDLE, font=handle_font, fill=BLUE)

    return img


# ── Public API ────────────────────────────────────────────────────────────────

def render_carousel(post: dict, story: dict, output_dir: Path,
                    competitor_images: list = None) -> List[Path]:
    slides     = post["slides"]
    total      = len(slides)
    topic      = story["topic"]
    output_dir.mkdir(parents=True, exist_ok=True)
    used_ids   = set()

    if competitor_images:
        log.info("Using %d competitor images as backgrounds", len(competitor_images))

    log.info("Fetching %d background images in parallel...", total)
    bg_images = _prefetch_images(slides, topic, used_ids,
                                 competitor_pool=competitor_images or [])

    paths = []
    for i, slide in enumerate(slides):
        is_cover = (i == 0)
        is_cta   = (i == total - 1)
        bg       = bg_images[i]

        if is_cover:
            img = _build_cover(slide, topic, bg)
        elif is_cta:
            img = _build_cta(slide, bg)
        else:
            img = _build_content(slide, bg, slide_num=i + 1, total=total)

        p = output_dir / f"slide_{i+1:02d}.jpg"
        img.save(str(p), "JPEG", quality=92, optimize=True)
        paths.append(p)
        log.info("Slide %d/%d → %s", i + 1, total, p.name)

    return paths
