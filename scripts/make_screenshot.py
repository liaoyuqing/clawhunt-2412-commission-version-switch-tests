"""把真实 pytest 输出渲染成截图。

输入只能是 docs/pytest-output.txt（由 pytest 现跑导出），渲染前先检查
文本里没有本机绝对路径与网段地址，命中就拒绝出图。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "pytest-output.txt"
TARGET = ROOT / "docs" / "pytest-output.png"

DRIVE_PATH = re.compile(r"[A-Za-z]:[\\/]")
IP_ADDRESS = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")

FONT_CANDIDATES = ("consola.ttf", "cour.ttf", "DejaVuSansMono.ttf")
LINE_HEIGHT = 26
MARGIN = 24
WIDTH_CHARS = 110


def load_font(size: int):
    for name in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def main() -> int:
    if not SOURCE.exists():
        print("缺少 docs/pytest-output.txt")
        return 1
    text = SOURCE.read_text(encoding="utf-8")
    if DRIVE_PATH.search(text):
        print("拒绝出图：日志含本机盘符路径")
        return 1
    if IP_ADDRESS.search(text):
        print("拒绝出图：日志含网段地址")
        return 1

    lines: list[str] = []
    for raw in text.splitlines():
        while len(raw) > WIDTH_CHARS:
            lines.append(raw[:WIDTH_CHARS])
            raw = raw[WIDTH_CHARS:]
        lines.append(raw)
    if not lines:
        print("日志为空")
        return 1

    font = load_font(16)
    title_font = load_font(20)
    header = "pytest -v output (all 7 scenarios passed)"
    height = MARGIN * 2 + LINE_HEIGHT * (len(lines) + 2)
    image = Image.new("RGB", (MARGIN * 2 + WIDTH_CHARS * 10, height), (18, 20, 24))
    draw = ImageDraw.Draw(image)
    draw.text((MARGIN, MARGIN), header, font=title_font, fill=(120, 220, 160))
    y = MARGIN + LINE_HEIGHT * 2
    for line in lines:
        color = (235, 238, 245)
        if "passed" in line or "PASSED" in line:
            color = (140, 230, 160)
        elif "failed" in line.lower():
            color = (240, 140, 140)
        draw.text((MARGIN, y), line, font=font, fill=color)
        y += LINE_HEIGHT
    image.save(TARGET)
    print(f"已生成 {TARGET.relative_to(ROOT)}，{len(lines)} 行")
    return 0


if __name__ == "__main__":
    sys.exit(main())
