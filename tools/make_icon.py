"""生成应用图标 assets/app.ico：蓝底圆角 + 白色菜单卡片与光标箭头。"""
from __future__ import annotations

import os

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")
os.makedirs(ASSETS, exist_ok=True)

S = 1024
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
draw = ImageDraw.Draw(img)

# 蓝渐变圆角底板
grad = Image.new("RGBA", (S, S))
gdraw = ImageDraw.Draw(grad)
top = (28, 126, 214)
bottom = (0, 90, 170)
for y in range(S):
    t = y / (S - 1)
    color = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)) + (255,)
    gdraw.line([(0, y), (S, y)], fill=color)
mask = Image.new("L", (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle([40, 40, S - 40, S - 40], radius=210, fill=255)
img.paste(grad, (0, 0), mask)
draw = ImageDraw.Draw(img)

# 白色圆角菜单卡片
card = [150, 210, 760, 790]
shadow = [176, 240, 792, 820]
draw.rounded_rectangle(shadow, radius=64, fill=(0, 40, 80, 70))
draw.rounded_rectangle(card, radius=64, fill=(255, 255, 255, 246))

# 菜单条目（圆点 + 横线）
line_color = (22, 96, 168, 255)
for i, y in enumerate((330, 470, 610)):
    draw.ellipse([220, y - 26, 272, y + 26], fill=line_color)
    w = 360 if i != 1 else 280
    draw.rounded_rectangle([312, y - 18, 312 + w, y + 18], radius=18, fill=(70, 130, 190, 255))

# 右下角光标箭头（带描边）
arrow = [(600, 560), (600, 862), (676, 792), (742, 918), (814, 884), (750, 760), (846, 754)]
outline = [(x + 8, y + 8) for x, y in arrow]
draw.polygon(outline, fill=(0, 55, 110, 190))
draw.polygon(arrow, fill=(255, 255, 255, 255), outline=(20, 60, 110, 255))
draw.line(arrow + [arrow[0]], fill=(20, 60, 110, 255), width=14, joint="curve")

img.save(os.path.join(ASSETS, "app.png"))
sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
img.resize((256, 256), Image.LANCZOS).save(
    os.path.join(ASSETS, "app.ico"), format="ICO", sizes=sizes
)
print("icon written to", os.path.join(ASSETS, "app.ico"))
