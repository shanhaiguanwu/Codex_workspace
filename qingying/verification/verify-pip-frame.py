"""Reject a black PiP capture for the controlled, colorful bee fixture."""
import json
import sys
from pathlib import Path
from PIL import Image

image_path, record_path = map(Path, sys.argv[1:3])
record = json.loads(record_path.read_text(encoding="utf-8"))
left, top, right, bottom = record["bounds"]
image = Image.open(image_path).convert("RGB")
area = image.crop((left + 24, top + 24, right - 24, bottom - 24))
pixels = list(area.getdata())
colored = sum(max(pixel) - min(pixel) > 35 and max(pixel) > 70 for pixel in pixels)
fraction = colored / len(pixels)
record["coloredPixelFraction"] = round(fraction, 4)
record["fixtureFrameVisible"] = fraction > 0.1
record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({"coloredPixelFraction": record["coloredPixelFraction"], "fixtureFrameVisible": record["fixtureFrameVisible"]}))
if not record["fixtureFrameVisible"]:
    raise SystemExit("PiP screenshot is black or the controlled fixture is not visible")
