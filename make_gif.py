#!/usr/bin/env python3
"""Generate the thumbnail GIF for Röntgen 1895.

Captures the X-ray reveal of Anna's hand — the iconic Dec 22, 1895 image.
"""
import asyncio
import io
import math
from pathlib import Path
from PIL import Image
from playwright.async_api import async_playwright

URL = "http://127.0.0.1:8060/"
OUT = Path("/tmp/roentgen-1895/roentgen-1895.gif")
GIF_W, GIF_H = 320, 320
DEVICE_W, DEVICE_H = 460, 800  # padded ~40px wider for chrome headless right-edge clipping


async def shoot(page) -> Image.Image:
    png = await page.screenshot(type="png")
    return Image.open(io.BytesIO(png)).convert("RGB")


def crop_canvas(im: Image.Image) -> Image.Image:
    """Crop the canvas (square) from the page screenshot."""
    w, h = im.size
    # Canvas is centered horizontally, vertically in the .stage flex box.
    # Stage spans from below HUD (~46px) to bottom; canvas is square, sized to fit.
    # We capture the inner square area.
    # Canvas size estimate: cssSize = min(rect.w, rect.h) - 18
    # On 460x800 viewport, stage is ~755px tall, ~460px wide → canvas ~442px square.
    side = min(w, h - 60)
    left = (w - side) // 2
    top = 60 + max(0, ((h - 60) - side) // 2)
    return im.crop((left, top, left + side, top + side)).resize(
        (GIF_W, GIF_H), Image.LANCZOS
    )


def crop_title(im: Image.Image) -> Image.Image:
    w, h = im.size
    side = min(w, h)
    left = (w - side) // 2
    top = (h - side) // 2
    return im.crop((left, top, left + side, top + side)).resize(
        (GIF_W, GIF_H), Image.LANCZOS
    )


async def paint(page, x: float, y: float):
    """Dispatch a single mousemove with button held at canvas-local (x, y) in 600-coord space."""
    await page.evaluate(
        """([x, y]) => {
            const c = document.getElementById('scene');
            const r = c.getBoundingClientRect();
            const cx = r.left + (x / 600) * r.width;
            const cy = r.top  + (y / 600) * r.height;
            window._lastTouch = [cx, cy];
            return [cx, cy];
        }""",
        [x, y],
    )


async def drag_to(page, x: float, y: float):
    pos = await page.evaluate(
        """([x, y]) => {
            const c = document.getElementById('scene');
            const r = c.getBoundingClientRect();
            return [r.left + (x / 600) * r.width, r.top + (y / 600) * r.height];
        }""",
        [x, y],
    )
    await page.mouse.move(pos[0], pos[1])


async def main():
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        ctx = await browser.new_context(
            viewport={"width": DEVICE_W, "height": DEVICE_H},
            locale="ja-JP",
        )
        page = await ctx.new_page()
        await page.goto(URL)
        await asyncio.sleep(0.7)
        # Suppress any modals (fact/end) so they don't leak into frames if a phantom click fires
        await page.add_style_tag(content=".modal{display:none!important}")

        frames = []
        durations = []

        # ── Frame: title screen ──
        frames.append(crop_title(await shoot(page)))
        durations.append(1400)

        # Skip into game, jump to scene 5 (Anna's hand)
        await page.evaluate("document.getElementById('start-btn').click()")
        await asyncio.sleep(0.6)
        await page.evaluate("document.getElementById('intro-next').click()")
        await asyncio.sleep(0.7)

        # Scene 1 quick reveal: wood box (intro)
        # paint a quick sweep
        c_pos = await page.evaluate(
            """() => {
                const c = document.getElementById('scene');
                const r = c.getBoundingClientRect();
                return {l: r.left, t: r.top, w: r.width, h: r.height};
            }"""
        )

        def to_screen(x600, y600):
            return (
                c_pos["l"] + (x600 / 600) * c_pos["w"],
                c_pos["t"] + (y600 / 600) * c_pos["h"],
            )

        # ── Scene 1 (wood box) reveal sweep ──
        # initial unscanned screenshot
        frames.append(crop_canvas(await shoot(page)))
        durations.append(700)

        sx, sy = to_screen(180, 320)
        await page.mouse.move(sx, sy)
        await page.mouse.down()
        # Sweep across the box
        wave = []
        for i in range(40):
            t = i / 40
            x = 150 + t * 320
            y = 280 + math.sin(i * 0.6) * 80
            wave.append((x, y))
        for x600, y600 in wave:
            sx, sy = to_screen(x600, y600)
            await page.mouse.move(sx, sy)
        await page.mouse.up()
        # capture mid-reveal
        await asyncio.sleep(0.05)
        frames.append(crop_canvas(await shoot(page)))
        durations.append(900)

        # ── Jump to scene 6 (hand) ──
        await page.evaluate("loadScene(5)")
        await asyncio.sleep(0.3)
        # initial dim hand silhouette
        frames.append(crop_canvas(await shoot(page)))
        durations.append(800)

        # progressive reveal across the hand
        c_pos = await page.evaluate(
            """() => {
                const c = document.getElementById('scene');
                const r = c.getBoundingClientRect();
                return {l: r.left, t: r.top, w: r.width, h: r.height};
            }"""
        )

        def to_screen2(x600, y600):
            return (
                c_pos["l"] + (x600 / 600) * c_pos["w"],
                c_pos["t"] + (y600 / 600) * c_pos["h"],
            )

        # Sweep over hand, capturing a frame every ~10 mouse moves
        path = []
        # zigzag over the hand: y=200..500, x=150..450
        for row, cy in enumerate([220, 270, 320, 380, 440]):
            xs = list(range(140, 470, 20))
            if row % 2 == 1:
                xs = list(reversed(xs))
            for cx in xs:
                path.append((cx, cy))

        # start
        sx, sy = to_screen2(*path[0])
        await page.mouse.move(sx, sy)
        await page.mouse.down()

        for i, (x, y) in enumerate(path):
            sx, sy = to_screen2(x, y)
            await page.mouse.move(sx, sy)
            # capture every 12 steps
            if i % 12 == 11:
                frames.append(crop_canvas(await shoot(page)))
                durations.append(220)

        await page.mouse.up()
        # final fully revealed hand — hold a beat (the "I have seen my own death" moment)
        await asyncio.sleep(0.1)
        frames.append(crop_canvas(await shoot(page)))
        durations.append(2200)

        await browser.close()

    frames[0].save(
        OUT,
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=0,
        optimize=False,
        disposal=2,
    )
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB, {len(frames)} frames)")


if __name__ == "__main__":
    asyncio.run(main())
