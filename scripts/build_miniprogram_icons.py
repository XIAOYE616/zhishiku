"""Build the small native tab-bar icons from simple vector-like strokes."""
from pathlib import Path
from PIL import Image, ImageDraw

output = Path(__file__).resolve().parents[1] / "miniprogram/assets"
output.mkdir(parents=True, exist_ok=True)
for name in ("chat", "knowledge", "profile"):
    for active in (False, True):
        image = Image.new("RGBA", (192, 192))
        draw = ImageDraw.Draw(image)
        color = "#242428" if active else "#929299"
        if name == "chat":
            draw.rounded_rectangle((30, 30, 162, 138), radius=30, outline=color, width=9)
            draw.line([(66, 138), (48, 163), (98, 138)], fill=color, width=9, joint="curve")
            for x in (65, 96, 127):
                draw.ellipse((x - 5, 79, x + 5, 89), fill=color)
        elif name == "knowledge":
            draw.rounded_rectangle((42, 24, 150, 165), radius=18, outline=color, width=9)
            for y, right in ((65, 126), (94, 126), (123, 107)):
                draw.line((66, y, right, y), fill=color, width=8)
        else:
            draw.ellipse((66, 26, 126, 86), outline=color, width=9)
            draw.arc((38, 99, 154, 202), 180, 360, fill=color, width=9)
            draw.line((38, 153, 154, 153), fill=color, width=9)
        image.resize((48, 48), Image.Resampling.LANCZOS).save(output / f"{name}{'-active' if active else ''}.png")
print("Built six 48px tab icons")
