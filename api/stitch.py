import base64
import io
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


def plan_rows(n: int) -> list[int]:
    """
    自适应行分组，尽量让最后一行通栏或等分铺满，避免出现大块空白：
    - 1: [1]
    - 2: [2]
    - 3: [2, 1]      (第2行单张通栏)
    - 4: [2, 2]
    - 5: [2, 2, 1]   (第3行单张通栏)
    - 6: [3, 3]
    - 7: [3, 3, 1]   (第3行单张通栏)
    - 8: [3, 3, 2]   (第3行双拼铺满)
    - 9: [3, 3, 3]
    - 10: [3, 3, 3, 1] (第4行单张通栏)
    """
    if n <= 1:
        return [1]
    if n == 2:
        return [2]
    if n == 3:
        return [2, 1]
    if n == 4:
        return [2, 2]
    if n == 5:
        return [2, 2, 1]
    if n == 6:
        return [3, 3]
    if n == 7:
        return [3, 3, 1]
    if n == 8:
        return [3, 3, 2]
    if n == 9:
        return [3, 3, 3]
    return [3, 3, 3, 1]


def resize_to_width(img: Image.Image, target_w: int, max_h: int) -> Image.Image:
    w, h = img.size
    if w <= 0 or h <= 0:
        return Image.new("RGB", (target_w, 400), (240, 242, 245))
    scale = target_w / w
    nh = int(h * scale)
    if nh > max_h:
        # 过长截图按最大高度裁切/缩放，保证整行视觉紧凑
        nh = max_h
    return img.resize((target_w, max(1, nh)), Image.Resampling.LANCZOS)


def stitch_images(imgs: list[Image.Image]) -> bytes:
    imgs = imgs[:10]
    n = len(imgs)
    if n == 1:
        out = io.BytesIO()
        imgs[0].save(out, format="JPEG", quality=85, optimize=True)
        return out.getvalue()

    gap = 12
    canvas_w = 1440  # 统一画布宽度，方便 2 列(708) / 3 列(464) / 1 列通栏(1416) 精确对齐
    rows_plan = plan_rows(n)

    built_rows: list[tuple[int, list[tuple[int, Image.Image]]]] = []
    idx = 0
    for cols in rows_plan:
        chunk = imgs[idx : idx + cols]
        idx += cols
        inner_w = canvas_w - gap * (cols + 1)
        col_w = inner_w // cols
        # 剩余像素补到最后一列，确保右边缘严丝合缝
        rem = inner_w - col_w * cols
        max_h = 1500 if cols == 1 else (1150 if cols == 2 else 980)

        row_items = []
        for c, im in enumerate(chunk):
            w_c = col_w + (rem if c == cols - 1 else 0)
            resized = resize_to_width(im, w_c, max_h)
            row_items.append((w_c, resized))

        row_h = max(item[1].size[1] for item in row_items)
        built_rows.append((row_h, row_items))

    canvas_h = gap + sum(rh + gap for rh, _ in built_rows)
    canvas = Image.new("RGB", (canvas_w, canvas_h), (240, 242, 245))

    y = gap
    for row_h, row_items in built_rows:
        x = gap
        for w_c, im in row_items:
            # 垂直居中对齐；若同排高度接近，铺满感最好
            offset_y = y + (row_h - im.size[1]) // 2
            canvas.paste(im, (x, offset_y))
            x += w_c + gap
        y += row_h + gap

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
