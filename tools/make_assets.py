"""Genera los recursos de Easy Capture: assets/icon.png, assets/icon.ico y assets/shutter.wav.

Uso:  python tools/make_assets.py
"""
from __future__ import annotations

import math
import os
import random
import struct
import sys
import wave

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")

LOGO = "a"  # opción elegida de design/logo (a, b, c o d)
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def make_icon():
    sys.path.insert(0, os.path.join(ROOT, "design", "logo"))
    from draw import render

    os.makedirs(ASSETS, exist_ok=True)
    # Cada tamaño se dibuja aparte: los pequeños llevan trazos más gruesos
    images = [render(LOGO, n) for n in SIZES]
    images[-1].save(os.path.join(ASSETS, "icon.png"))
    images[-1].save(os.path.join(ASSETS, "icon.ico"), format="ICO", sizes=[(n, n) for n in SIZES], append_images=images[:-1])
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
