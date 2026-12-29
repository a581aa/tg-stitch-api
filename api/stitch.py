import base64
import io
import math
import os
import random

from flask import Flask, Response, jsonify, request
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

app = Flask(__name__)


def decode_image(b64_str: str) -> Image.Image:
    if "," in b64_str and b64_str.strip().startswith("data:"):
        b64_str = b64_str.split(",", 1)[1]
    raw = base64.b64decode(b64_str)
    img = Image.open(io.BytesIO(raw))
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[3])
        return bg
    return img.convert("RGB")


def load_font(size: int):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/System/Library/Fonts/Helvetica.ttc",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def make_dark_alarm_bg(w: int, h: int) -> Image.Image:
    """Dark crimson siren backdrop (pure Pillow, fast on Vercel serverless)."""
    bg = Image.new("RGB", (w, h), (18, 4, 6))
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)

    spots = [
        (int(w * 0.16), int(h * 0.14), int(max(w, h) * 0.36), (220, 18, 24, 110)),
        (int(w * 0.86), int(h * 0.18), int(max(w, h) * 0.34), (195, 14, 20, 96)),
        (int(w * 0.50), int(h * 0.54), int(max(w, h) * 0.42), (165, 12, 18, 80)),
        (int(w * 0.22), int(h * 0.88), int(max(w, h) * 0.36), (185, 12, 18, 88)),
        (int(w * 0.82), int(h * 0.84), int(max(w, h) * 0.32), (175, 16, 22, 82)),
    ]
    for cx, cy, r, col in spots:
        gd.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col)

    blur_r = max(24, min(140, int(min(w, h) * 0.085)))
    glow = glow.filter(ImageFilter.GaussianBlur(blur_r))
    out = bg.convert("RGBA")
    out.alpha_composite(glow)

    # Diagonal subtle red slash streaks for underground alert grit
    fx = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fx)
    rng = random.Random(42)
    for _ in range(14):
        x1 = rng.randint(-150, w)
        y1 = rng.randint(-80, h)
        length = rng.randint(int(w * 0.25), int(w * 0.75))
        ang = rng.uniform(-0.62, -0.34)
        x2 = x1 + math.cos(ang) * length
        y2 = y1 + math.sin(ang) * length
        fd.line([(x1, y1), (x2, y2)], fill=(255, 28, 38, rng.randint(12, 26)), width=rng.randint(2, 12))
    out.alpha_composite(fx)
    return out


def make_evidence_card(im: Image.Image, target_w: int, angle: float, max_h: int = 1280) -> Image.Image:
    w, h = im.size
    scale = min(target_w / max(w, 1), max_h / max(h, 1))
    nw = max(1, int(w * scale))
    nh = max(1, int(h * scale))
    resized = im.resize((nw, nh), Image.Resampling.LANCZOS)
    resized = ImageEnhance.Contrast(resized).enhance(1.06)
    resized = ImageEnhance.Sharpness(resized).enhance(1.10)

    bw = 4
    card = Image.new("RGBA", (nw + bw * 2, nh + bw * 2), (235, 28, 38, 238))
    card.paste(resized.convert("RGBA"), (bw, bw))

    sp = 22
    full = Image.new("RGBA", (card.width + sp * 2, card.height + sp * 2), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (card.width, card.height), (0, 0, 0, 215))
    full.paste(shadow, (sp + 6, sp + 9))
    full = full.filter(ImageFilter.GaussianBlur(10))
    full.alpha_composite(card, (sp, sp))

    if abs(angle) > 0.05:
        full = full.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
    return full


def apply_tiled_watermark(canvas: Image.Image, handle: str = "@fanzha_dangantv") -> Image.Image:
    """Stamp repeating semi-transparent crimson watermark seals across the entire image."""
    w, h = canvas.size
    wm_path = os.path.join(os.path.dirname(__file__), "watermark_tiled_fanzha.png")
    if os.path.exists(wm_path):
        try:
            wm = Image.open(wm_path).convert("RGBA")
            tiled = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            tw, th = wm.size
            for y in range(0, h, th):
                for x in range(0, w, tw):
                    tiled.alpha_composite(wm, (x, y))
            # Soften watermark opacity gently so chat text stays razor-sharp
            r, g, b, a = tiled.split()
            a = a.point(lambda p: int(p * 0.58))
            tiled = Image.merge("RGBA", (r, g, b, a))
            out = canvas.convert("RGBA")
            out.alpha_composite(tiled)
            return out
        except Exception:
            pass

    # Built-in fallback (zero extra PNG file required on Vercel!)
    scale = max(0.7, min(1.35, w / 1500.0))
    tw = int(370 * scale)
    th = int(108 * scale)
    tile = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    d = ImageDraw.Draw(tile)
    d.rounded_rectangle(
        [8, 8, tw - 8, th - 8],
        radius=int(14 * scale),
        outline=(205, 24, 34, 96),
        width=max(2, int(3 * scale)),
    )
    d.rounded_rectangle(
        [15, 15, tw - 15, th - 15],
        radius=int(10 * scale),
        outline=(205, 24, 34, 58),
        width=max(1, int(2 * scale)),
    )
    font_main = load_font(max(18, int(26 * scale)))
    font_sub = load_font(max(12, int(16 * scale)))
    t1 = handle
    t2 = "ANTI-FRAUD ARCHIVE"
    b1 = d.textbbox((0, 0), t1, font=font_main)
    b2 = d.textbbox((0, 0), t2, font=font_sub)
    d.text(((tw - (b1[2] - b1[0])) / 2, int(24 * scale) - b1[1]), t1, font=font_main, fill=(195, 20, 32, 118))
    d.text(((tw - (b2[2] - b2[0])) / 2, int(62 * scale) - b2[1]), t2, font=font_sub, fill=(185, 20, 32, 92))

    tile_rot = tile.rotate(22, resample=Image.Resampling.BICUBIC, expand=True)
    rw, rh = tile_rot.size
    step_x = int(410 * scale)
    step_y = int(250 * scale)

    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    for row_idx, y in enumerate(range(-rh, h + rh, step_y)):
        off = (step_x // 2) if (row_idx % 2 == 1) else 0
        for x in range(-rw - off, w + rw, step_x):
            layer.alpha_composite(tile_rot, (x, y))

    out = canvas.convert("RGBA")
    out.alpha_composite(layer)
    return out


def make_stamp_badge(text: str = "SCAM ALERT", size: int = 230, angle: float = -18.0) -> Image.Image:
    s = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(s)
    c = size // 2
    r1 = size // 2 - 12
    r2 = r1 - 12
    col = (240, 22, 32, 165)
    d.ellipse([c - r1, c - r1, c + r1, c + r1], outline=col, width=9)
    d.ellipse([c - r2, c - r2, c + r2, c + r2], outline=col, width=3)
    font = load_font(int(size * 0.135))
    bb = d.textbbox((0, 0), text, font=font)
    d.text((c - (bb[2] - bb[0]) / 2, c - (bb[3] - bb[1]) / 2 - bb[1]), text, font=font, fill=col)
    s = s.filter(ImageFilter.GaussianBlur(1.4))
    return s.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)


def stitch_images(imgs: list[Image.Image]) -> bytes:
    n = len(imgs)
    if n > 10:
        imgs = imgs[:10]
        n = 10

    if n == 1:
        canvas = apply_tiled_watermark(imgs[0].convert("RGBA"))
    else:
        # Dense overlapping tilted rows (no boring neat gray grid!)
        layouts = {
            2: [2],
            3: [2, 1],
            4: [2, 2],
            5: [2, 3],
            6: [3, 3],
            7: [2, 3, 2],
            8: [3, 2, 3],
            9: [3, 3, 3],
            10: [3, 4, 3],
        }
        layout = layouts[n]
        canvas_w = 1560
        side_pad = 16
        inner_w = canvas_w - side_pad * 2
        rng = random.Random(100 + n)

        cards_rows = []
        row_heights = []
        idx = 0
        for r_i, count in enumerate(layout):
            # Tightly packed cards that ALWAYS stay 100% inside the frame (zero text clipping)
            slot_w = int((inner_w - max(0, count - 1) * 6) / count) - 18
            row = []
            for c_i in range(count):
                angle = rng.uniform(-2.6, 2.6)
                card = make_evidence_card(imgs[idx], target_w=slot_w, angle=angle, max_h=1050)
                idx += 1
                row.append(card)
            cards_rows.append(row)
            row_heights.append(max(c.height for c in row))

        overlap_y = 34 if n >= 4 else 22
        canvas_h = max(460, sum(row_heights) - overlap_y * (len(layout) - 1) + 44)
        canvas = make_dark_alarm_bg(canvas_w, canvas_h)

        cur_y = 22
        for r_i, (row, rh) in enumerate(zip(cards_rows, row_heights)):
            count = len(row)
            cell_span = inner_w / count
            for c_i, card in enumerate(row):
                cx = side_pad + cell_span * (c_i + 0.5)
                min_cx = side_pad + card.width / 2
                max_cx = canvas_w - side_pad - card.width / 2
                if min_cx <= max_cx:
                    cx = max(min_cx, min(max_cx, cx))
                else:
                    cx = canvas_w / 2
                jitter_y = rng.randint(-8, 8)
                cy = cur_y + rh // 2 + jitter_y
                min_cy = 14 + card.height / 2
                max_cy = canvas_h - 14 - card.height / 2
                if min_cy <= max_cy:
                    cy = max(min_cy, min(max_cy, cy))
                canvas.alpha_composite(card, (int(cx - card.width / 2), int(cy - card.height / 2)))
            cur_y += rh - overlap_y

        # Add one subtle distressed red alert stamp near top-right corner
        stamp = make_stamp_badge("SCAM ALERT", size=220, angle=-18)
        canvas.alpha_composite(stamp, (canvas_w - stamp.width + 20, 12))

        # Overlay repeating tiled transparent @fanzha_dangantv watermark seals across the entire wall
        canvas = apply_tiled_watermark(canvas)

    rgb = canvas.convert("RGB")
    out = io.BytesIO()
    rgb.save(out, format="JPEG", quality=86, optimize=True)
    data = out.getvalue()
    if len(data) > 3_500_000:
        out = io.BytesIO()
        rgb.save(out, format="JPEG", quality=72, optimize=True)
        data = out.getvalue()
    return data


@app.route("/", methods=["GET"])
@app.route("/api/stitch", methods=["GET"])
def health():
    return Response("OK - Stitch service is running.", mimetype="text/plain")


@app.route("/", methods=["POST"])
@app.route("/api/stitch", methods=["POST"])
def stitch():
    try:
        expected_secret = os.environ.get("STITCH_SECRET", "").strip()
        if expected_secret:
            got_secret = request.headers.get("X-Stitch-Secret", "").strip()
            if got_secret != expected_secret:
                return jsonify({"error": "forbidden"}), 403

        payload = request.get_json(silent=True) or {}
        b64_list = (payload.get("images") or [])[:10]
        if not b64_list:
            return jsonify({"error": "no images"}), 400

        imgs = [decode_image(s) for s in b64_list]
        jpg_bytes = stitch_images(imgs)
        return Response(jpg_bytes, mimetype="image/jpeg")
    except Exception as e:
        return jsonify({"error": str(e)}), 500
