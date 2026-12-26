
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


def stitch_images(imgs: list[Image.Image]) -> bytes:
    n = len(imgs)

    if n == 1:
        out = io.BytesIO()
        imgs[0].save(out, format="JPEG", quality=85, optimize=True)
        return out.getvalue()

    if n > 10:
        imgs = imgs[:10]
        n = 10

    # 每一行图片数量
    layouts = {
        2: [2],
        3: [1, 2],
        4: [2, 2],
        5: [2, 3],
        6: [3, 3],
        7: [2, 2, 3],
        8: [2, 3, 3],
        9: [3, 3, 3],
        10: [2, 3, 3, 2],
    }

    layout = layouts[n]

    gap = 12
    cell_w = 540
    max_cell_h = 1400

    # 根据实际最大列数确定画布宽度
    max_cols = max(layout)
    canvas_w = max_cols * cell_w + (max_cols + 1) * gap
    inner_w = canvas_w - 2 * gap

    resized_rows = []
    row_heights = []

    index = 0

    # 按照每行宽度缩放图片，保持原始比例
    for count in layout:
        slot_w = (inner_w - (count - 1) * gap) // count
        row = []

        for _ in range(count):
            im = imgs[index]
            index += 1

            w, h = im.size

            scale = min(
                slot_w / max(w, 1),
                max_cell_h / max(h, 1)
            )

            nw = max(1, int(w * scale))
            nh = max(1, int(h * scale))

            resized = im.resize(
                (nw, nh),
                Image.Resampling.LANCZOS
            )

            row.append(resized)

        resized_rows.append(row)
        row_heights.append(max(im.size[1] for im in row))

    canvas_h = sum(row_heights) + (len(layout) + 1) * gap

    canvas = Image.new(
        "RGB",
        (canvas_w, canvas_h),
        (240, 242, 245)
    )

    # 将图片居中排列
    y = gap

    for row, row_h in zip(resized_rows, row_heights):
        count = len(row)
        slot_w = (inner_w - (count - 1) * gap) // count

        for col, im in enumerate(row):
            x = gap + col * (slot_w + gap)

            offset_x = x + (slot_w - im.size[0]) // 2
            offset_y = y + (row_h - im.size[1]) // 2

            canvas.paste(im, (offset_x, offset_y))

        y += row_h + gap

    # 输出 JPEG
    out = io.BytesIO()

    canvas.save(
        out,
        format="JPEG",
        quality=85,
        optimize=True
    )

    data = out.getvalue()

    # 超过 3.5MB 时降低图片质量
    if len(data) > 3_500_000:
        out = io.BytesIO()

        canvas.save(
            out,
            format="JPEG",
            quality=70,
            optimize=True
        )

        data = out.getvalue()

    return data


@app.route("/", methods=["GET"])
@app.route("/api/stitch", methods=["GET"])
def health():
    return Response(
        "OK - stitch service is running",
        mimetype="text/plain"
    )


@app.route("/", methods=["POST"])
@app.route("/api/stitch", methods=["POST"])
def stitch():
    try:
        expected_secret = os.environ.get("STITCH_SECRET", "").strip()

        if expected_secret:
            got_secret = request.headers.get(
                "X-Stitch-Secret", ""
            ).strip()

            if got_secret != expected_secret:
                return jsonify({"error": "forbidden"}), 403

        payload = request.get_json(silent=True) or {}
        b64_list = (payload.get("images") or [])[:10]

        if not b64_list:
            return jsonify({"error": "no images"}), 400

        imgs = [decode_image(s) for s in b64_list]

        jpg_bytes = stitch_images(imgs)

        return Response(
            jpg_bytes,
            mimetype="image/jpeg"
        )

    except Exception as e:
        return jsonify({"error": str(e)}), 500
