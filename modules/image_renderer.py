"""
Smart Content Hub – Image Renderer
Matches the viral Instagram carousel style from the reference template:
- Real Unsplash photo background
- Large bold headline with accent-colored key words {like this}
- Category label (e.g. "AI NEWS") above the headline
- Only @smartcontenthub watermark — no topic badge
- Clean bottom gradient so text is readable
"""

import io
import logging
import random
import re
from pathlib import Path
from typing import List, Optional

import requests as http_requests
from PIL import Image, ImageDraw, ImageFont, ImageEnhance

import config

log = logging.getLogger(__name__)


# ── Fonts ───────────────────────────────────────────────────────────────────

def _load_font(name: str, size: int) -> ImageFont.FreeTypeFont:
    candidates = [
        config.FONTS_DIR / name,
        # Windows
        Path("C:/Windows/Fonts/impact.ttf"),
        Path("C:/Windows/Fonts/arialbd.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
        # Linux (Ubuntu/Debian — installed via apt fonts-liberation fonts-dejavu)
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


# ── Mixed-Color Text Helpers ────────────────────────────────────────────────

def _parse_line(line: str):
    """Split 'Hello {WORLD} today' → [('Hello ', False), ('WORLD', True), (' today', False)]"""
    parts = re.split(r'(\{[^}]+\})', line)
    result = []
    for p in parts:
        if p.startswith('{') and p.endswith('}'):
            result.append((p[1:-1], True))
        elif p:
            result.append((p, False))
    return result


def _line_width(segments, font) -> int:
    return sum(font.getbbox(t)[2] for t, _ in segments)


def _render_lines(draw, lines: List[str], start_y: int, W: int,
                  font, accent_rgb: tuple, line_spacing: int = 8,
                  shadow_offset: int = 4) -> int:
    """Render multi-line headline with {highlighted} words in accent color, centered."""
    y = start_y
    for line in lines:
        line = line.strip()
        if not line:
            y += line_spacing
            continue
        segs  = _parse_line(line)
        total = _line_width(segs, font)
        sx    = (W - total) // 2

        # Shadow
        for text, _ in segs:
            draw.text((sx + shadow_offset, y + shadow_offset), text,
                      font=font, fill=(0, 0, 0, 180))
            sx += font.getbbox(text)[2]

        # Color
        sx = (W - total) // 2
        for text, is_accent in segs:
            color = accent_rgb if is_accent else (255, 255, 255)
            draw.text((sx, y), text, font=font, fill=color)
            sx += font.getbbox(text)[2]

        y += font.size + line_spacing
    return y


# ── Unsplash Photo Fetcher ───────────────────────────────────────────────────

def fetch_unsplash_image(search_query: str, output_path: Path,
                         used_ids: set = None) -> Optional[Path]:
    if not config.UNSPLASH_ACCESS_KEY or config.UNSPLASH_ACCESS_KEY.startswith("your_"):
        return None
    used_ids = used_ids or set()
    try:
        log.info("Unsplash: '%s'", search_query)
        resp = http_requests.get(
            "https://api.unsplash.com/search/photos",
            params={"query": search_query, "orientation": "squarish",
                    "per_page": 20, "content_filter": "high"},
            headers={"Authorization": f"Client-ID {config.UNSPLASH_ACCESS_KEY}"},
            timeout=15,
        )
        resp.raise_for_status()
        results = resp.json().get("results", [])
        # Filter out already-used photos
        fresh = [r for r in results if r["id"] not in used_ids]
        if not fresh:
            fresh = results  # fallback: allow repeats if pool exhausted
        photo   = random.choice(fresh[:8])
        used_ids.add(photo["id"])
        img_url = photo["urls"]["regular"]
        img_r   = http_requests.get(img_url, timeout=20)
        img     = Image.open(io.BytesIO(img_r.content)).convert("RGB")
        img     = _resize_crop(img, config.IMAGE_SIZE)
        img     = ImageEnhance.Brightness(img).enhance(0.80)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(str(output_path), "PNG")
        log.info("  Photo by %s", photo.get("user", {}).get("name", "unknown"))
        return output_path
    except Exception as exc:
        log.warning("Unsplash failed (%s) — gradient fallback", exc)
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


# ── Gradient Fallback ────────────────────────────────────────────────────────

def _gradient_bg(theme: dict, size=(1080, 1080)) -> Image.Image:
    w, h = size
    img  = Image.new("RGB", size)
    draw = ImageDraw.Draw(img)
    c1, c2 = theme["bg_top"], theme["bg_bottom"]
    for y in range(h):
        t = y / h
        draw.line([(0, y), (w, y)], fill=(
            int(c1[0] + (c2[0]-c1[0])*t),
            int(c1[1] + (c2[1]-c1[1])*t),
            int(c1[2] + (c2[2]-c1[2])*t),
        ))
    return img


# ── Slide Renderer ───────────────────────────────────────────────────────────

def render_slide(
    slide_index: int,
    total_slides: int,
    headline: str,
    body: str,
    topic: str,
    theme: dict,
    bg_image_path: Optional[Path] = None,
    is_cover: bool = False,
    category: str = "",
) -> Image.Image:
    W, H = config.IMAGE_SIZE
    acc  = theme["accent"]

    # Fixed font sizes — consistent across all slides
    h_size  = int(W * 0.100) if is_cover else int(W * 0.088)
    h_font  = _load_font("BebasNeue-Regular.ttf", h_size)
    cat_f   = _load_font("arialbd.ttf", int(W * 0.034))
    body_f  = _load_font("arialbd.ttf", int(W * 0.038))
    wm_f    = _load_font("arialbd.ttf", int(W * 0.024))

    # Background
    if bg_image_path and bg_image_path.exists():
        img = Image.open(str(bg_image_path)).convert("RGB")
        img = _resize_crop(img, (W, H))
    else:
        img = _gradient_bg(theme)

    # Dark gradient — bottom 55% for readable text area
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    for y in range(H):
        t = max(0.0, (y - H * 0.42) / (H * 0.58))
        a = int(255 * (t ** 0.75))
        ov.paste((0, 0, 0, a), (0, y, W, y + 1))
    img = Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")

    draw = ImageDraw.Draw(img)

    # Parse headline into lines, word-wrap each to fit canvas, cap at 4 lines
    lines = []
    for l in headline.replace("\\n", "\n").split("\n"):
        if l.strip():
            lines.extend(_wrap_text(l.strip(), h_font, W - 80))
    lines = lines[:4]

    # Calculate block height to anchor it above the dots
    line_h   = h_font.size + 10
    cat_h    = (cat_f.size + 18) if category else 0
    body_h   = (body_f.size * 3 + 30) if (body and not is_cover) else 0
    block_h  = cat_h + len(lines) * line_h + body_h
    dot_y     = H - 48
    block_top = dot_y - block_h - 40          # 40px gap above dots
    block_top = max(block_top, int(H * 0.44)) # never float above mid-image

    y = block_top

    # Category label (e.g. "AI NEWS", "BREAKING")
    if category:
        cat_txt = category.upper()
        cw = cat_f.getbbox(cat_txt)[2]
        draw.text(((W - cw) // 2, y), cat_txt, font=cat_f, fill=(*acc, 255))
        y += cat_f.size + 18

    # Headline with highlighted words
    y = _render_lines(draw, lines, y, W, h_font, acc, line_spacing=8)

    # Body text (inner slides only, centered, grey)
    if body and not is_cover:
        y += 14
        from modules.image_renderer import _wrap  # avoid circular — use local def
        b_lines = _wrap_text(body, body_f, W - 120)[:3]
        for line in b_lines:
            lw = body_f.getbbox(line)[2]
            draw.text(((W - lw) // 2, y), line, font=body_f, fill=(210, 210, 210))
            y += body_f.size + 5

    # Slide indicator dots
    spacing = 18
    total_w  = (total_slides - 1) * spacing
    sx       = (W - total_w) // 2
    for i in range(total_slides):
        cx = sx + i * spacing
        if i == slide_index:
            draw.ellipse([cx-6, dot_y-6, cx+6, dot_y+6], fill=(255, 255, 255))
        else:
            draw.ellipse([cx-3, dot_y-3, cx+3, dot_y+3], fill=(140, 140, 140))

    # Channel watermark ONLY — no topic badge
    draw.text((28, H - 44), config.CHANNEL_HANDLE, font=wm_f, fill=(200, 200, 200))

    return img


def _wrap_text(text: str, font, max_w: int) -> List[str]:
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

# Keep old name for backward compat
_wrap = _wrap_text


# ── Public API ───────────────────────────────────────────────────────────────

def render_carousel(post: dict, story: dict, output_dir: Path) -> List[Path]:
    theme     = config.get_theme(story["topic"])
    slides    = post["slides"]
    total     = len(slides)
    output_dir.mkdir(parents=True, exist_ok=True)
    paths     = []
    used_ids  = set()  # track used Unsplash photo IDs across all slides

    for i, slide in enumerate(slides):
        bg_path = fetch_unsplash_image(
            search_query=slide.get("image_search_query", story["topic"]),
            output_path=output_dir / f"bg_{i+1:02d}.jpg",
            used_ids=used_ids,
        )
        img = render_slide(
            slide_index=i,
            total_slides=total,
            headline=slide["headline"],
            body=slide.get("body", ""),
            topic=story["topic"],
            theme=theme,
            bg_image_path=bg_path,
            is_cover=(i == 0),
            category=slide.get("category", ""),
        )
        p = output_dir / f"slide_{i+1:02d}.png"
        img.save(str(p), "PNG", optimize=True)
        paths.append(p)
        log.info("Slide %d/%d → %s", i+1, total, p.name)

    return paths
