"""
Smart Content Hub – PIL Carousel Renderer
Design: Editorial news magazine — split-color (white + #29A9E8 blue) headlines.

  Slide 1  (Cover)  : Full photo + HUD strip + split-color headline + "SWIPE FOR MORE" footer
  Slides 2-6 (Body) : Photo top 58% + solid black panel + 2-line headline + body text
  Slide 7   (CTA)   : Full photo + dark overlay + fixed split-color CTA + handle

Fonts: Anton-Regular.ttf (headlines), Oswald-Bold.ttf (body)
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
BLUE        = (41, 169, 232)    # #29A9E8
WHITE       = (255, 255, 255)
BLACK       = (0,   0,   0)
DARK_PANEL  = (8,   8,   8)
GREY        = (160, 160, 160)
BRAND_TEXT  = "SMART CONTENT HUB"
PHOTO_SPLIT = int(H * 0.58)     # 783 px — photo / panel boundary on body slides
HUD_H       = 80                # height of top HUD strip on cover


# ── Font helpers ──────────────────────────────────────────────────────────────

def _load_font(preferred: str, size: int) -> ImageFont.FreeTypeFont:
    candidates = [
        config.FONTS_DIR / preferred,
        # Windows system fall-backs
        Path("C:/Windows/Fonts/impact.ttf"),
        Path("C:/Windows/Fonts/arialbd.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
        # Linux (Ubuntu / Debian) system fall-backs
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
    log.warning("No TTF found for %s — using PIL default (quality will be low)", preferred)
    return ImageFont.load_default()


def _anton(size: int) -> ImageFont.FreeTypeFont:
    return _load_font("Anton-Regular.ttf", size)


def _oswald(size: int) -> ImageFont.FreeTypeFont:
    return _load_font("Oswald-Bold.ttf", size)


# ── Drawing helpers ───────────────────────────────────────────────────────────

def _tw(font, text: str) -> int:
    return font.getbbox(text)[2]


def _fit_font(lines: List[str], loader, max_size: int, max_w: int) -> ImageFont.FreeTypeFont:
    """Return largest font (using loader(size)) where every line fits within max_w."""
    size = max_size
    while size > 40:
        font = loader(size)
        if all(_tw(font, ln) <= max_w for ln in lines):
            return font
        size -= 4
    return loader(size)


def _accent_line(draw: ImageDraw.ImageDraw, y: int, thickness: int = 4):
    draw.rectangle([(0, y), (W, y + thickness)], fill=BLUE)


def _shadow_text(draw: ImageDraw.ImageDraw, xy, text: str, font, color,
                 offset: int = 3):
    x, y = xy
    draw.text((x + offset, y + offset), text, font=font, fill=(0, 0, 0))
    draw.text((x, y), text, font=font, fill=color)


def _centered_split_block(draw: ImageDraw.ImageDraw, lines: List[str],
                           font, y: int, line_gap: int = 12) -> int:
    """Draw lines centered, alternating WHITE / BLUE. Returns y after last line."""
    colors = [WHITE, BLUE]
    for idx, line in enumerate(lines):
        color = colors[idx % 2]
        x = (W - _tw(font, line)) // 2
        _shadow_text(draw, (x, y), line, font, color)
        y += font.size + line_gap
    return y


def _left_split_block(draw: ImageDraw.ImageDraw, lines: List[str],
                      font, x: int, y: int, line_gap: int = 8) -> int:
    """Draw lines left-aligned, alternating WHITE / BLUE. Returns y after last line."""
    colors = [WHITE, BLUE]
    for idx, line in enumerate(lines):
        color = colors[idx % 2]
        _shadow_text(draw, (x, y), line, font, color)
        y += font.size + line_gap
    return y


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
    # GPT sometimes merges "SWIPE >" onto the last content line — split it off
    fixed = []
    for ln in lines:
        if ln.endswith("SWIPE >") and len(ln) > len("SWIPE >"):
            before = ln[: -len("SWIPE >")].strip()
            if before:
                fixed.append(before)
            fixed.append("SWIPE >")
        else:
            fixed.append(ln)
    return fixed[:4]


# ── Image fetching ────────────────────────────────────────────────────────────

def _build_image_prompt(query: str, topic: str) -> str:
    topic_lower = topic.lower()
    if any(t in topic_lower for t in ["artificial intelligence", "ai", "chatgpt", "claude", "gemini", "openai"]):
        mood = "Electric blue and cyan rim lighting against near-black background. Neural-network bokeh, hyperrealistic editorial technology photography."
    elif any(t in topic_lower for t in ["big tech", "technology", "tesla", "apple", "google", "microsoft", "meta", "amazon", "nvidia"]):
        mood = "Cold white key light, deep shadow, matte product-launch aesthetics. Cinematic depth of field, ultra-sharp foreground against blurred dark cityscape."
    elif any(t in topic_lower for t in ["geopolitics", "government", "trump", "china", "russia", "usa", "india"]):
        mood = "Dramatic golden-hour or stormy overcast sky. Photojournalistic tension, wide-angle with strong leading lines, Magnum-agency style."
    elif any(t in topic_lower for t in ["wealth", "money", "invest", "billion", "entrepreneur"]):
        mood = "Warm amber and gold accent lighting against dark marble or glass. High-contrast luxury editorial, Fortune 500 annual-report photography style."
    elif any(t in topic_lower for t in ["space", "nasa", "science"]):
        mood = "Deep-space black background, vivid nebula color wash in magenta or teal. National Geographic space photography."
    else:
        mood = "Cinematic backlight with rim lighting, subject silhouetted against vivid colored background. Dark foreground, dramatic depth, editorial quality."
    return (
        f"Editorial news photography: {query}. "
        f"{mood} "
        "Real people, real environments, real objects — no CGI or abstract shapes. "
        "Shot with a 50mm f/1.4 lens, shallow depth of field. News magazine cover quality. "
        "ABSOLUTE TEXT PROHIBITION: Zero text of any kind anywhere in this image. "
        "Do NOT depict: computer screens, phone screens, TV screens, monitors, laptops "
        "showing content, newspapers, magazines, books, whiteboards, chalkboards, "
        "billboards, price tags, receipts, documents, reports, keyboards with visible labels, "
        "or any object that typically displays text. "
        "Foreign language text (Japanese, Korean, Arabic, Chinese, etc.) is equally forbidden. "
        "If showing a person at a computer, shoot from behind — never show the screen. "
        "Photorealistic only. No illustrated infographics."
    )


def _fetch_dalle3(query: str, topic: str) -> Optional[bytes]:
    if not config.OPENAI_API_KEY:
        return None
    try:
        from openai import OpenAI
        client = OpenAI(api_key=config.OPENAI_API_KEY)
        prompt = _build_image_prompt(query, topic)
        resp = client.images.generate(
            model="gpt-image-1",
            prompt=prompt,
            size="1024x1024",
            quality="high",
            n=1,
        )
        b64 = resp.data[0].b64_json
        if not b64:
            return None
        return base64.b64decode(b64)
    except Exception as exc:
        log.warning("gpt-image-1 failed (%s)", exc)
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
        return http_requests.get(photo["src"]["large2x"], timeout=20).content
    except Exception as exc:
        log.warning("Pexels failed (%s)", exc)
        return None


def _fetch_unsplash(query: str, used_ids: set) -> Optional[bytes]:
    if not config.UNSPLASH_ACCESS_KEY:
        return None
    try:
        resp = http_requests.get(
            "https://api.unsplash.com/search/photos",
            params={"query": query, "orientation": "portrait", "per_page": 15},
            headers={"Authorization": f"Client-ID {config.UNSPLASH_ACCESS_KEY}"},
            timeout=15,
        )
        resp.raise_for_status()
        results = [r for r in resp.json().get("results", []) if r["id"] not in used_ids]
        if not results:
            return None
        photo = random.choice(results[:8])
        used_ids.add(photo["id"])
        return http_requests.get(photo["urls"]["regular"], timeout=20).content
    except Exception as exc:
        log.warning("Unsplash failed (%s)", exc)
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
                  fill=(int(5 + 20*t), int(5 + 8*t), int(15 + 30*t)))
    return img


_used_ids_lock = threading.Lock()


def _load_image(query: str, topic: str, used_ids: set,
                tw: int = W, th: int = H) -> Image.Image:
    raw = _fetch_dalle3(query, topic)
    if not raw:
        with _used_ids_lock:
            raw = _fetch_pexels(query, used_ids) or _fetch_unsplash(query, used_ids)
    if raw:
        try:
            return _fill_crop(Image.open(io.BytesIO(raw)).convert("RGB"), tw, th)
        except Exception as exc:
            log.warning("Image decode failed (%s)", exc)
    return _gradient_bg(tw, th)


def _prefetch_images(slides: list, topic: str,
                     used_ids: set) -> Dict[int, Image.Image]:
    """Fetch all slide background images in parallel. Returns {index: Image}."""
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


def _dark_overlay(img: Image.Image,
                  start_frac: float = 0.25, max_alpha: int = 220) -> Image.Image:
    ov   = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(ov)
    sy   = int(H * start_frac)
    for y in range(sy, H):
        t = (y - sy) / (H - sy)
        a = int(max_alpha * (t ** 0.5))
        draw.line([(0, y), (W, y)], fill=(0, 0, 0, a))
    return Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")


# ── Slide builders ────────────────────────────────────────────────────────────

def _build_cover(slide: dict, topic: str, img: Image.Image) -> Image.Image:
    img  = _dark_overlay(img, start_frac=0.20, max_alpha=215)
    draw = ImageDraw.Draw(img)

    brand_font  = _anton(30)
    topic_font  = _oswald(26)
    footer_font = _oswald(40)

    lines = _parse_headline(slide["headline"])
    # Always end cover with SWIPE > on its own line
    if not lines or lines[-1] != "SWIPE >":
        lines = [ln for ln in lines if ln != "SWIPE >"]  # remove if buried mid-line
        lines.append("SWIPE >")
    lines = lines[:4]
    h_font = _fit_font(lines, _anton, max_size=160, max_w=W - 60)

    # HUD strip (solid black bar at top)
    draw.rectangle([(0, 0), (W, HUD_H)], fill=BLACK)
    _accent_line(draw, HUD_H - 4)
    draw.text((28, (HUD_H - brand_font.size) // 2), BRAND_TEXT,
              font=brand_font, fill=WHITE)
    label = topic.upper()
    max_label_w = W - _tw(brand_font, BRAND_TEXT) - 80
    while label and _tw(topic_font, label) > max_label_w:
        label = label[:-1]
    draw.text((W - _tw(topic_font, label) - 28, (HUD_H - topic_font.size) // 2),
              label, font=topic_font, fill=BLUE)

    # Headline — centered, positioned in lower half
    line_h  = h_font.size + 14
    block_h = len(lines) * line_h
    text_y  = max(int(H * 0.42), int(H * 0.65) - block_h // 2)
    _centered_split_block(draw, lines, h_font, text_y, line_gap=14)

    # Footer bar
    draw.rectangle([(0, H - 90), (W, H)], fill=BLACK)
    _accent_line(draw, H - 90)
    ft = "SWIPE FOR MORE >"
    draw.text(((W - _tw(footer_font, ft)) // 2, H - 70),
              ft, font=footer_font, fill=BLUE)

    return img


def _build_content(slide: dict, img: Image.Image,
                   slide_num: int, total: int) -> Image.Image:
    photo = _fill_crop(img.copy(), W, PHOTO_SPLIT)

    canvas = Image.new("RGB", (W, H), DARK_PANEL)
    canvas.paste(photo, (0, 0))
    draw = ImageDraw.Draw(canvas)

    # Blue accent at photo / panel boundary
    _accent_line(draw, PHOTO_SPLIT, thickness=5)

    # Brand watermark — top-right on photo
    brand_font = _anton(26)
    bw = _tw(brand_font, BRAND_TEXT)
    draw.text((W - bw - 20, 18), BRAND_TEXT, font=brand_font, fill=WHITE)

    # Panel content
    body_font = _oswald(32)
    pad       = 44
    y         = PHOTO_SPLIT + 36

    lines  = _parse_headline(slide["headline"])
    h_font = _fit_font(lines, _anton, max_size=108, max_w=W - pad * 2)
    y = _left_split_block(draw, lines, h_font, pad, y, line_gap=10)

    y += 12
    _accent_line(draw, y, thickness=3)
    y += 16

    body = slide.get("body", "").strip()
    if body:
        max_lines = min(6, (H - 60 - y) // (body_font.size + 7))
        for line in _wrap_body(body, body_font, W - pad * 2)[:max_lines]:
            draw.text((pad, y), line, font=body_font, fill=WHITE)
            y += body_font.size + 7

    # Slide counter — bottom-right
    num_font = _oswald(28)
    num_txt  = f"{slide_num} / {total}"
    draw.text((W - _tw(num_font, num_txt) - pad, H - 48),
              num_txt, font=num_font, fill=GREY)

    return canvas


_CTA_VARIANTS = [
    ["WE SHARE CONTENT", "THAT WILL TEACH YOU", "SOMETHING NEW", "EVERYDAY"],
    ["DAILY AI", "TECH AND", "WORLD NEWS", "IN 60 SECONDS"],
    ["THE STORIES", "BIG MEDIA", "WON'T TELL", "YOU"],
    ["FOLLOW TO STAY", "AHEAD OF", "EVERY TREND", "THAT MATTERS"],
    ["THE WORLD", "IS CHANGING", "FAST. WE", "COVER IT ALL."],
]


def _build_cta(slide: dict, img: Image.Image) -> Image.Image:
    img  = _dark_overlay(img, start_frac=0.0, max_alpha=215)
    draw = ImageDraw.Draw(img)

    # Brand watermark top-right
    brand_font = _anton(30)
    bw = _tw(brand_font, BRAND_TEXT)
    draw.text((W - bw - 24, 24), BRAND_TEXT, font=brand_font, fill=WHITE)
    _accent_line(draw, 68, thickness=4)

    # CTA — rotating 4-line split-color block
    cta_lines = random.choice(_CTA_VARIANTS)
    h_font    = _fit_font(cta_lines, _anton, max_size=116, max_w=W - 60)
    block_h  = len(cta_lines) * (h_font.size + 14)
    text_y   = (H - block_h) // 2
    _centered_split_block(draw, cta_lines, h_font, text_y, line_gap=14)

    # Channel handle at bottom
    handle_font = _oswald(40)
    hw = _tw(handle_font, config.CHANNEL_HANDLE)
    draw.text(((W - hw) // 2, H - 100),
              config.CHANNEL_HANDLE, font=handle_font, fill=BLUE)

    return img


# ── Public API ────────────────────────────────────────────────────────────────

def render_carousel(post: dict, story: dict, output_dir: Path) -> List[Path]:
    slides   = post["slides"]
    total    = len(slides)
    topic    = story["topic"]
    output_dir.mkdir(parents=True, exist_ok=True)
    used_ids = set()

    # Fetch all background images in parallel (main speed bottleneck)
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
