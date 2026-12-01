"""Render a blog infographic HTML to a PNG, trim the trailing whitespace, and report
objective layout signals (edge ink, band coverage) so a layout regression is visible
without opening the image.

Why a script at all:
  * the page is taller than the default headless viewport, so the window height must be
    generous and the empty tail cropped afterwards;
  * copying to an ASCII temp path avoids percent-encoding a directory whose name holds
    Chinese characters and an ampersand.
"""
import os
import shutil
import subprocess
import sys
import tempfile

from PIL import Image

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
SRC = r"C:\Users\liuli\Desktop\工业求解器研发过程插件&skill\blog-infographics"
WORK = os.path.join(tempfile.gettempdir(), "isf-blog-render")


def is_ink(pixel, tol=6):
    r, g, b = pixel
    return abs(r - 255) > tol or abs(g - 255) > tol or abs(b - 255) > tol


def render(html_name, height=3600, scale=2.0):
    shutil.rmtree(WORK, ignore_errors=True)
    shutil.copytree(SRC, WORK)
    out = os.path.join(WORK, html_name.replace(".html", ".png"))
    cmd = [
        CHROME,
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--force-device-scale-factor=%s" % scale,
        "--window-size=1440,%d" % height,
        "--virtual-time-budget=5000",
        "--user-data-dir=%s" % os.path.join(WORK, "_chrome"),
        "--screenshot=%s" % out,
        "file:///" + os.path.join(WORK, html_name).replace("\\", "/"),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if not os.path.exists(out):
        raise SystemExit("chrome produced no screenshot\n" + (result.stdout or "")[-1500:] + (result.stderr or "")[-1500:])

    image = Image.open(out).convert("RGB")
    width, raw_h = image.size
    pixels = image.load()

    # Trim from the bottom while the row is pure white.
    last = raw_h - 1
    while last > 0:
        if any(is_ink(pixels[x, last]) for x in range(0, width, 7)):
            break
        last -= 1
    trimmed = image.crop((0, 0, width, min(raw_h, last + 40)))
    target = os.path.join(SRC, "shots", os.path.basename(out))
    os.makedirs(os.path.dirname(target), exist_ok=True)
    trimmed.save(target, "PNG", optimize=True)

    # Objective layout signals.
    tw, th = trimmed.size
    edge = 6
    right_ink = sum(1 for y in range(0, th, 3) if any(is_ink(trimmed.getpixel((tw - 1 - dx, y))) for dx in range(edge)))
    left_ink = sum(1 for y in range(0, th, 3) if any(is_ink(trimmed.getpixel((dx, y))) for dx in range(edge)))
    rows_sampled = len(range(0, th, 3))
    bands = []
    band_h = max(1, th // 12)
    for start in range(0, th, band_h):
        ink = 0
        total = 0
        for y in range(start, min(start + band_h, th), 9):
            for x in range(0, tw, 9):
                total += 1
                if is_ink(trimmed.getpixel((x, y))):
                    ink += 1
        bands.append(round(100.0 * ink / max(total, 1)))

    report = [
        "%s  %dx%d  %.0f KB" % (target, tw, th, os.path.getsize(target) / 1024),
        "edge ink: left=%.1f%% right=%.1f%%  (right > 15%% suggests horizontal overflow)" % (100.0 * left_ink / rows_sampled, 100.0 * right_ink / rows_sampled),
        "ink per 1/12 band (%%): %s" % " ".join(str(b) for b in bands),
    ]
    return "\n".join(report)


if __name__ == "__main__":
    print(render(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 3600, float(sys.argv[3]) if len(sys.argv) > 3 else 2.0))
