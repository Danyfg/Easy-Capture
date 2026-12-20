"""Genera los recursos de Easy Capture: assets/icon.png, assets/icon.ico y assets/shutter.wav.

Uso:  python tools/make_assets.py
"""
from __future__ import annotations

import math
import os
import random
import struct
import wave

from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")

C1 = (93, 124, 255)   # #5D7CFF
C2 = (139, 92, 246)   # #8B5CF6


def _lerp(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def make_logo_png(size: int = 1024) -> Image.Image:
    S = size
    # Fondo con degradado diagonal dentro de una máscara redondeada
    grad = Image.new("RGB", (S, S))
    px = grad.load()
    for y in range(S):
        for x in range(S):
            t = (x + y) / (2.0 * (S - 1))
            # pequeño realce diagonal
            t = max(0.0, min(1.0, t * 1.05))
            px[x, y] = _lerp(C1, C2, t)
    mask = Image.new("L", (S, S), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([0, 0, S - 1, S - 1], radius=int(S * 0.225), fill=255)
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    img.paste(grad, (0, 0), mask)

    # Brillo suave en la esquina superior izquierda
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([-S * 0.25, -S * 0.35, S * 0.75, S * 0.55], fill=(255, 255, 255, 46))
    glow = glow.filter(ImageFilter.GaussianBlur(S * 0.09))
    glow.putalpha(Image.composite(glow.getchannel("A"), Image.new("L", (S, S), 0), mask))
    img = Image.alpha_composite(img, glow)

    d = ImageDraw.Draw(img)

    def rr(x0, y0, x1, y1, r, fill):
        d.rounded_rectangle([x0 * S, y0 * S, x1 * S, y1 * S], radius=r * S, fill=fill)

    WHITE = (255, 255, 255, 255)

    # Marco de captura (cuatro esquinas en L con uniones y extremos redondeados)
    inset, arm, stroke = 0.20, 0.165, 0.074
    lo, hi = inset, 1.0 - inset
    w = int(round(stroke * S))
    r = w / 2.0
    for (cx, cy, dx, dy) in (
        (lo, lo, 1, 1), (hi, lo, -1, 1), (lo, hi, 1, -1), (hi, hi, -1, -1),
    ):
        a = ((cx + dx * arm) * S, cy * S)
        b = (cx * S, cy * S)
        c = (cx * S, (cy + dy * arm) * S)
        d.line([a, b, c], fill=WHITE, width=w, joint="curve")
        for px_, py_ in (a, c):
            d.ellipse([px_ - r, py_ - r, px_ + r, py_ + r], fill=WHITE)

    # Documento central (página) con renglones
    rr(0.405, 0.325, 0.595, 0.675, 0.034, WHITE)
    line_color = (104, 108, 246, 255)
    for y, ww in ((0.405, 0.112), (0.470, 0.112), (0.535, 0.112), (0.600, 0.066)):
        rr(0.445, y - 0.014, 0.445 + ww, y + 0.014, 0.014, line_color)

    # Recorte final con la máscara redondeada (por si algo se salió)
    final = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    final.paste(img, (0, 0), mask)
    return final


def make_icon():
    os.makedirs(ASSETS, exist_ok=True)
    base = make_logo_png(1024)
    png = base.resize((256, 256), Image.Resampling.LANCZOS)
    png.save(os.path.join(ASSETS, "icon.png"))
    ico = base.resize((256, 256), Image.Resampling.LANCZOS)
    ico.save(
        os.path.join(ASSETS, "icon.ico"),
        format="ICO",
        sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print("iconos generados en", ASSETS)


def make_shutter_wav():
    """Sonido de obturador: dos clics mecánicos breves."""
    sr = 22050
    dur = 0.19
    n = int(sr * dur)
    rnd = random.Random(7)
    samples = [0.0] * n

    def add_click(start: float, amp: float, decay: float, tone_hz: float, tone_amp: float):
        i0 = int(start * sr)
        for i in range(i0, n):
            t = (i - i0) / sr
            env = math.exp(-t / decay)
            if env < 0.002:
                break
            noise = (rnd.random() * 2.0 - 1.0)
            val = amp * env * noise + tone_amp * env * math.sin(2 * math.pi * tone_hz * t)
            samples[i] += val

    # primer clic (disparo)
    add_click(0.004, 0.55, 0.007, 1900.0, 0.30)
    # segundo clic (retorno del espejo), un poco más grave
    add_click(0.070, 0.40, 0.010, 1150.0, 0.26)
    # cola mecánica muy suave
    add_click(0.088, 0.12, 0.018, 520.0, 0.10)

    peak = max(1e-6, max(abs(v) for v in samples))
    scale = min(1.0, 0.82 / peak)
    # fundido final
    fade = int(0.02 * sr)
    for i in range(n - fade, n):
        samples[i] *= (n - 1 - i) / fade
    data = b"".join(struct.pack("<h", int(max(-1.0, min(1.0, v * scale)) * 32767)) for v in samples)
    path = os.path.join(ASSETS, "shutter.wav")
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(data)
    print("sonido generado en", path)


if __name__ == "__main__":
    make_icon()
    make_shutter_wav()
