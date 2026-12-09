# -*- coding: utf-8 -*-
"""生成挂件图标 每日计划.ico（简洁版：一个干净的对勾）

用法：python tools/_build_icon.py
"""

import os

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
S = 1024
INDIGO = (91, 84, 240, 255)


def check_icon(size: int, stroke_ratio: float = 0.165) -> Image.Image:
    """透明底 + 圆头对勾，尽量少的元素。"""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    w = int(size * stroke_ratio)
    r = w / 2.0

    # 参考点在 0..1 的画布上取：左下 -> 中间 -> 右上
    pts = [(0.245, 0.520), (0.430, 0.700), (0.775, 0.315)]
    pts = [(x * size, y * size) for x, y in pts]

    d.line(pts, fill=INDIGO, width=w, joint="curve")
    for x, y in (pts[0], pts[-1]):
        d.ellipse([x - r, y - r, x + r, y + r], fill=INDIGO)
    return img


def main() -> None:
    base = check_icon(S)
    sizes = [256, 128, 64, 48, 32, 24, 16]
    frames = [base.resize((s, s), Image.LANCZOS) for s in sizes]
    out = os.path.join(ROOT, "每日计划.ico")
    frames[0].save(out, format="ICO", sizes=[(s, s) for s in sizes])
    print("icon written:", out, os.path.getsize(out), "bytes")

    # 预览：分别贴到浅底和深底上看看效果
    for name, bg in (("docs/icon-light.png", (250, 250, 251, 255)),
                     ("docs/icon-dark.png", (32, 34, 38, 255))):
        canvas = Image.new("RGBA", (S, S), bg)
        canvas.alpha_composite(base)
        canvas.resize((192, 192), Image.LANCZOS).save(os.path.join(ROOT, name))
    print("preview written")


if __name__ == "__main__":
    main()
