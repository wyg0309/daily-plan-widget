# -*- coding: utf-8 -*-
"""生成挂件图标 每日计划.ico（构建用，可重复执行）"""
import os

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
S = 1024
ACCENT = (79, 70, 229, 255)
WHITE = (255, 255, 255, 255)


def rounded_card(size: int) -> Image.Image:
    radius = int(size * 0.235)
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=ACCENT)

    # 自上而下的淡高光，限制在圆角内，避免硬边
    rows = np.arange(size)[:, None]
    alpha = np.clip(34 * (1.0 - rows / (size * 0.65)), 0, 34).astype(np.uint8)
    layer = np.zeros((size, size, 4), dtype=np.uint8)
    layer[..., :3] = 255
    layer[..., 3] = np.repeat(alpha, size, axis=1)
    gloss = Image.fromarray(layer, "RGBA")

    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    gloss = Image.composite(gloss, Image.new("RGBA", (size, size), (0, 0, 0, 0)), mask)
    return Image.alpha_composite(img, gloss)


def draw_check(img: Image.Image) -> None:
    d = ImageDraw.Draw(img)
    w = int(S * 0.115)
    pts = [(int(S * 0.285), int(S * 0.515)),
           (int(S * 0.445), int(S * 0.675)),
           (int(S * 0.735), int(S * 0.345))]
    d.line(pts, fill=WHITE, width=w, joint="curve")
    r = w // 2
    for x, y in (pts[0], pts[-1]):
        d.ellipse([x - r, y - r, x + r, y + r], fill=WHITE)


def main() -> None:
    base = rounded_card(S)
    draw_check(base)
    sizes = [256, 128, 64, 48, 32, 24, 16]
    frames = [base.resize((s, s), Image.LANCZOS) for s in sizes]
    out = os.path.join(ROOT, "每日计划.ico")
    frames[0].save(out, format="ICO", sizes=[(s, s) for s in sizes])
    print("icon written:", out, os.path.getsize(out), "bytes")


if __name__ == "__main__":
    main()
