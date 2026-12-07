"""Draw the static lot picture shown when WebGL is missing or ?no3d=1 is set (PRD 10.2).

A top-down view of the same layout as src/three/LotScene.tsx: light concrete, white bay lines,
cars in graphite / white / sand, red lights for late cars and amber for at-risk cars.
Run from frontend/:  python scripts/make_lot_fallback.py
"""
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

W, H, SS = 1200, 760, 2            # supersampled, then scaled down for smooth edges
CONCRETE, LINE, CURB = (231, 227, 219), (255, 255, 255), (214, 208, 196)
PAINT = [(58, 57, 54), (244, 242, 236), (201, 180, 138)]
RED, AMBER = (200, 55, 45), (227, 155, 18)


def main() -> None:
    rnd = random.Random(42)
    img = Image.new("RGB", (W * SS, H * SS), CONCRETE)
    shadow = Image.new("L", img.size, 0)
    d, sd = ImageDraw.Draw(img), ImageDraw.Draw(shadow)
    s = SS
    pitch, car_w, car_l = 70, 46, 104
    rows = [140, 262, 498, 620]
    x0 = (W - pitch * 15) // 2
    for y in (78, 682):
        d.rectangle([(x0 - 20) * s, y * s, (x0 + pitch * 15 + 20) * s, (y + 10) * s], fill=CURB)
    cars = []
    for r, yc in enumerate(rows):
        for c in range(16):
            x = x0 + c * pitch
            d.rectangle([x * s - 2 * s, (yc - 60) * s, x * s + 2 * s, (yc + 60) * s], fill=LINE)
        for c in range(15):
            if rnd.random() < 0.12:
                continue                                  # a few empty bays
            cx = x0 + c * pitch + pitch // 2
            status = rnd.choices(["late", "at_risk", "ok"], [0.3, 0.12, 0.58])[0]
            cars.append((cx, yc, rnd.choice(PAINT), status, r % 2))
    for cx, yc, _, _, _ in cars:                          # soft contact shadows
        sd.rounded_rectangle([(cx - car_w // 2 - 4) * s, (yc - car_l // 2 + 4) * s, (cx + car_w // 2 + 6) * s,
                              (yc + car_l // 2 + 10) * s], radius=14 * s, fill=120)
    shadow = shadow.filter(ImageFilter.GaussianBlur(9 * s))
    img = Image.composite(Image.new("RGB", img.size, (60, 57, 52)), img, shadow.point(lambda v: int(v * 0.45)))
    d = ImageDraw.Draw(img)
    for cx, yc, paint, status, flip in cars:
        d.rounded_rectangle([(cx - car_w // 2) * s, (yc - car_l // 2) * s, (cx + car_w // 2) * s, (yc + car_l // 2) * s],
                            radius=12 * s, fill=paint, outline=tuple(max(0, v - 25) for v in paint), width=2 * s)
        cab = [(cx - car_w // 2 + 6) * s, (yc - 22 + (8 if flip else -8)) * s, (cx + car_w // 2 - 6) * s, (yc + 26 + (8 if flip else -8)) * s]
        d.rounded_rectangle(cab, radius=9 * s, fill=tuple(int(v * 0.8) for v in paint))
        if status != "ok":
            col = RED if status == "late" else AMBER
            d.ellipse([(cx - 9) * s, (yc - 9) * s, (cx + 9) * s, (yc + 9) * s], fill=col, outline=(255, 255, 255), width=3 * s)
    out = Path(__file__).resolve().parents[1] / "public" / "lot-fallback.png"
    img.resize((W, H), Image.LANCZOS).save(out, optimize=True)
    print(f"wrote {out} ({out.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
