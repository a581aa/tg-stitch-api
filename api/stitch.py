import base64
import io
import math
import os
from flask import Flask, Response, jsonify, request
from PIL import Image, ImageOps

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


def stitch_images(imgs: list[Image.Image]) -> bytes:
    n = len(imgs)
    if n == 1:
        out = io.BytesIO()
        imgs[0].save(out, format="JPEG", quality=85, optimize=True)
        return out.getvalue()

    cols = 2 if n <= 4 else 3
    rows = math.ceil(n / cols)
    gap = 12
    cell_w = 720 if cols == 2 else 540
    max_cell_h = 1400

    resized = []
    for im in imgs:
        w, h = im.size
        scale = min(cell_w / max(w, 1), max_cell_h / max(h, 1))
        nw = max(1, int(w * scale))
        nh = max(1, int(h * scale))
        resized.append(im.resize((nw, nh), Image.Resampling.LANCZOS))

    row_heights = []
    for r in range(rows):
        chunk = resized[r * cols : (r + 1) * cols]
        row_heights.append(max(im.size[1] for im in chunk))

    canvas_w = cols * cell_w + (cols + 1) * gap
    canvas_h = sum(row_heights) + (rows + 1) * gap
    canvas = Image.new("RGB", (canvas_w, canvas_h), (240, 242, 245))

    y = gap
    for r in range(rows):
        rh = row_heights[r]
        chunk = resized[r * cols : (r + 1) * cols]
        for c, im in enumerate(chunk):
            x = gap + c * (cell_w + gap)
            offset_x = x + (cell_w - im.size[0]) // 2
            offset_y = y + (rh - im.size[1]) // 2
            canvas.paste(im, (offset_x, offset_y))
        y += rh + gap

    out = io.BytesIO()
    canvas.save(out, format="JPEG", quality=85, optimize=True)
    data = out.getvalue()
    if len(data) > 3_500_000:
        out = io.BytesIO()
        canvas.save(out, format="JPEG", quality=70, optimize=True)
        data = out.getvalue()
    return data


@app.route("/", methods=["GET"])
@app.route("/api/stitch", methods=["GET"])
def health():
    return Response("OK - stitch service is running", mimetype="text/plain")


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
