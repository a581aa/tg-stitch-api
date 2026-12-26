def stitch_images(imgs: list[Image.Image]) -> bytes:
    n = len(imgs)

    if n == 1:
        out = io.BytesIO()
        imgs[0].save(out, format="JPEG", quality=85, optimize=True)
        return out.getvalue()

    # 每一行放几张图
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

    if n > 10:
        imgs = imgs[:10]
        n = 10

    layout = layouts[n]

    gap = 12
    cell_w = 540
    max_cols = 3
    max_cell_h = 1400

    canvas_w = max_cols * cell_w + (max_cols + 1) * gap
    inner_w = canvas_w - 2 * gap

    # 按照每行实际宽度缩放图片
    resized_rows = []
    row_heights = []
    index = 0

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

            im = im.resize(
                (nw, nh),
                Image.Resampling.LANCZOS
            )
            row.append(im)

        resized_rows.append(row)
        row_heights.append(max(im.size[1] for im in row))

    canvas_h = sum(row_heights) + (len(layout) + 1) * gap

    canvas = Image.new(
        "RGB",
        (canvas_w, canvas_h),
        (240, 242, 245)
    )

    # 将图片居中放入每一行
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
    canvas.save(out, format="JPEG", quality=85, optimize=True)
    data = out.getvalue()

    # 超过 3.5MB 时降低质量
    if len(data) > 3_500_000:
        out = io.BytesIO()
        canvas.save(out, format="JPEG", quality=70, optimize=True)
        data = out.getvalue()

    return data
