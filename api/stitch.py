import base64
import io
import json
import math
import os
from http.server import BaseHTTPRequestHandler
from PIL import Image, ImageOps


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

    # 2-4 张用 2 列（手机竖图拼起来最清晰），5-10 张用 3 列
    cols = 2 if n <= 4 else 3
    rows = math.ceil(n / cols)
    gap = 12
    cell_w = 720 if cols == 2 else 540
    max_cell_h = 1400

    # 按比例缩放，避免单张超长截图把整张图拉糊
    resized = []
    for im in imgs:
        w, h = im.size
        scale = min(cell_w / max(w, 1), max_cell_h / max(h, 1))
        nw = max(1, int(w * scale))
        nh = max(1, int(h * scale))
        resized.append(im.resize((nw, nh), Image.Resampling.LANCZOS))

    # 计算每一行高度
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
            # 单元格内水平与垂直居中
            offset_x = x + (cell_w - im.size[0]) // 2
            offset_y = y + (rh - im.size[1]) // 2
            canvas.paste(im, (offset_x, offset_y))
        y += rh + gap

    # 控制输出大小在 Vercel 响应上限内
    out = io.BytesIO()
    canvas.save(out, format="JPEG", quality=85, optimize=True)
    data = out.getvalue()
    if len(data) > 3_500_000:
        out = io.BytesIO()
        canvas.save(out, format="JPEG", quality=70, optimize=True)
        data = out.getvalue()
    return data


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"OK - stitch service is running")

    def do_POST(self):
        try:
            expected_secret = os.environ.get("STITCH_SECRET", "").strip()
            if expected_secret:
                got_secret = self.headers.get("X-Stitch-Secret", "").strip()
                if got_secret != expected_secret:
                    self.send_response(403)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(b'{"error":"forbidden"}')
                    return

            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length) if length > 0 else b"{}"
            payload = json.loads(raw_body.decode("utf-8"))
            b64_list = (payload.get("images") or [])[:10]

            if not b64_list:
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"error":"no images"}')
                return

            imgs = [decode_image(s) for s in b64_list]
            jpg_bytes = stitch_images(imgs)

            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(jpg_bytes)))
            self.end_headers()
            self.wfile.write(jpg_bytes)
        except Exception as e:
            msg = json.dumps({"error": str(e)}).encode("utf-8")
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(msg)
