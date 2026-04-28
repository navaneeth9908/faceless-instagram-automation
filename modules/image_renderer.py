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
    candidates = [
        config.FONTS_DIR / preferred,
        Path("C:/Windows/Fonts/impact.ttf"),
        Path("C:/Windows/Fonts/arialbd.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("/usr/share/fonts/truetype/lato/Lato-Bold.ttf"),
        Path("/usr/share/fonts/truetype/lato/Lato-Regular.ttf"),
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
    log.warning("No TTF found for %s — using PIL default", preferred)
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
    while size > 40:
        font = loader(size)
        if all(_tw(font, ln) <= max_w for ln in lines):
            return font
        size -= 4
    return loader(size)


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
        "ABSOLUTE TEXT PROHIBITION: Zero text anywhere. No screens or text-bearing surfaces."
    )


def _fetch_dalle3(query: str, topic: str) -> Optional[bytes]:
    if not config.OPENAI_API_KEY:
        return None
    try:
        from openai import OpenAI
        client  = OpenAI(api_key=config.OPENAI_API_KEY)
        prompt  = (
            f"Dramatic editorial news photography: {query}. "
            "Cinematic lighting, photorealistic, shallow depth of field, "
            "dark moody background with subject in sharp focus. "
            "ABSOLUTE TEXT PROHIBITION: Zero text of any kind. "
            "No screens, monitors, newspapers, or text-bearing surfaces. "
            "Photorealistic only."
        )
        resp    = client.images.generate(
            model="gpt-image-1",
            prompt=prompt,
            size="1024x1024",
            quality="standard",
            n=1,
        )
        b64 = resp.data[0].b64_json
        return base64.b64decode(b64) if b64 else None
    except Exception as exc:
        log.warning("gpt-image-1 failed (%s)", exc)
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


_used_ids_lock = threading.Lock()


def _load_image(query: str, topic: str, used_ids: set,
                tw: int = W, th: int = H) -> Image.Image:
    """Real photos first (Unsplash → Pexels), AI generation as last resort."""
    raw = None
    with _used_ids_lock:
        raw = _fetch_unsplash(query, used_ids) or _fetch_pexels(query, used_ids)
    if not raw:
        raw = _fetch_dalle3(query, topic)
    if raw:
        try:
            return _fill_crop(Image.open(io.BytesIO(raw)).convert("RGB"), tw, th)
        except Exception as exc:
            log.warning("Image decode failed (%s)", exc)
    return _gradient_bg(tw, th)


def _prefetch_images(slides: list, topic: str,
                     used_ids: set) -> Dict[int, Image.Image]:
    def fetch_one(idx_slide):
        idx, slide = idx_slide
        query = slide.get("image_search_query", topic)
        img   = _load_image(query, topic, used_ids)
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
    """Cover: gradient overlay, solid header strip, topic badge, large headline."""
    img  = _gradient_overlay(img, top_alpha=40, bottom_alpha=235)
    draw = ImageDraw.Draw(img)

    brand_font = _anton(32)
    badge_font = _oswald(22)

    # Solid black header strip
    draw.rectangle([(0, 0), (W, HUD_H)], fill=BLACK)
    draw.rectangle([(0, HUD_H - 4), (W, HUD_H)], fill=BLUE)

    # Brand name left
    draw.text((28, (HUD_H - brand_font.size) // 2),
              BRAND_TEXT, font=brand_font, fill=WHITE)

    # Topic badge right
    badge_text = topic.upper()[:20]
    badge_w    = _tw(badge_font, badge_text) + 24
    badge_x    = W - badge_w - 20
    badge_y    = (HUD_H - 34) // 2
    draw.rectangle([(badge_x, badge_y), (badge_x + badge_w, badge_y + 34)], fill=BLUE)
    draw.text((badge_x + 12, badge_y + 6), badge_text, font=badge_font, fill=WHITE)

    # Headline — large, centered, lower 45% of frame
    lines  = _parse_headline(slide["headline"])
    h_font = _fit_font(lines, _anton, max_size=160, max_w=W - 60)
    line_h = h_font.size + 16
    block_h = len(lines) * line_h
    text_y  = max(int(H * 0.42), int(H * 0.70) - block_h // 2)

    for line in lines:
        x = (W - _tw(h_font, line)) // 2
        _shadow_text(draw, (x, text_y), line, h_font, WHITE)
        text_y += h_font.size + 16

    # Swipe footer
    draw.rectangle([(0, H - 88), (W, H)], fill=BLACK)
    draw.rectangle([(0, H - 88), (W, H - 84)], fill=BLUE)
    footer_font = _oswald(40)
    ft = "SWIPE FOR MORE >"
    draw.text(((W - _tw(footer_font, ft)) // 2, H - 68),
              ft, font=footer_font, fill=BLUE)

    return img


def _build_content(slide: dict, img: Image.Image,
                   slide_num: int, total: int) -> Image.Image:
    """Body slide: full-bleed photo, dark overlay, brand top-left, large headline, body."""
    img  = _uniform_overlay(img, alpha=165)
    draw = ImageDraw.Draw(img)

    # Brand watermark — top left
    brand_font = _anton(28)
    bx, by     = 28, 22
    draw.text((bx, by), BRAND_TEXT, font=brand_font, fill=WHITE)
    # Underline accent
    line_y = by + brand_font.size + 6
    draw.rectangle([(bx, line_y), (bx + _tw(brand_font, BRAND_TEXT), line_y + 4)], fill=BLUE)

    # Slide counter — top right
    num_font = _oswald(28)
    num_txt  = f"{slide_num} / {total - 1}"
    draw.text((W - _tw(num_font, num_txt) - 28, by + (brand_font.size - num_font.size) // 2),
              num_txt, font=num_font, fill=GREY)

    # Headline — centered, middle-to-lower area
    lines  = _parse_headline(slide["headline"])
    h_font = _fit_font(lines, _anton, max_size=118, max_w=W - 80)
    line_h = h_font.size + 14
    block_h = len(lines) * line_h
    text_y  = max(int(H * 0.38), int(H * 0.60) - block_h // 2)

    for line in lines:
        x = (W - _tw(h_font, line)) // 2
        _shadow_text(draw, (x, text_y), line, h_font, WHITE)
        text_y += h_font.size + 14

    # Accent separator
    sep_y = text_y + 18
    draw.rectangle([(80, sep_y), (W - 80, sep_y + 4)], fill=BLUE)
    sep_y += 18

    # Body text
    body = slide.get("body", "").strip()
    if body:
        body_font = _oswald(30)
        max_lines = min(4, (H - 60 - sep_y) // (body_font.size + 8))
        for line in _wrap_body(body, body_font, W - 100)[:max_lines]:
            x = (W - _tw(body_font, line)) // 2
            draw.text((x, sep_y), line, font=body_font, fill=GREY)
            sep_y += body_font.size + 8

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
    brand_font = _anton(30)
    bw = _tw(brand_font, BRAND_TEXT)
    draw.text((W - bw - 24, 24), BRAND_TEXT, font=brand_font, fill=WHITE)
    draw.rectangle([(W - bw - 24, 24 + brand_font.size + 6),
                    (W - 24, 24 + brand_font.size + 10)], fill=BLUE)

    # Rotating CTA text — centered
    cta_lines = random.choice(_CTA_VARIANTS)
    h_font    = _fit_font(cta_lines, _anton, max_size=116, max_w=W - 60)
    line_h    = h_font.size + 16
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
    handle_font = _oswald(44)
    hw = _tw(handle_font, config.CHANNEL_HANDLE)
    draw.text(((W - hw) // 2, H - 110),
              config.CHANNEL_HANDLE, font=handle_font, fill=BLUE)

    return img


# ── Public API ────────────────────────────────────────────────────────────────

def render_carousel(post: dict, story: dict, output_dir: Path) -> List[Path]:
    slides     = post["slides"]
    total      = len(slides)
    topic      = story["topic"]
    output_dir.mkdir(parents=True, exist_ok=True)
    used_ids   = set()

    log.info("Fetching %d background images in parallel...", total)
    bg_images = _prefetch_images(slides, topic, used_ids)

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
