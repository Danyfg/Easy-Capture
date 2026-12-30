"""Genera los recursos de Easy Capture: assets/icon.png, icon.ico, shutter.wav, practica.png y practica_en.png.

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

LOGO = "e"  # opción elegida de design/logo (de la a a la d, en draw.py; de la e a la g, en draw2.py)
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def make_icon():
    sys.path.insert(0, os.path.join(ROOT, "design", "logo"))
    if LOGO in "abcd":
        from draw import render
    else:
        from draw2 import render

    os.makedirs(ASSETS, exist_ok=True)
    # Cada tamaño se dibuja aparte: los pequeños llevan trazos más gruesos
    images = [render(LOGO, n) for n in SIZES]
    images[-1].save(os.path.join(ASSETS, "icon.png"))
    images[-1].save(os.path.join(ASSETS, "icon.ico"), format="ICO", sizes=[(n, n) for n in SIZES], append_images=images[:-1])
    print("iconos generados en", ASSETS)


PRACTICE_ES = {
    "title": "Taller de huerto en casa", "form": "Ficha de inscripción",
    "fields": (("Nombre", "Lucía Ejemplo Prado"), ("Correo", "lucia@ejemplo.com"), ("Teléfono", "600 123 456"),
               ("Dirección", "Calle Ejemplo, 12"), ("Tarjeta", "4000 0000 0000 0002"), ("Contraseña", "lechuga-2026")),
    "note": ("Trae guantes y una maceta de al menos veinte centímetros.", "Empezamos el sábado a las diez, junto a la fuente."),
    "button": "Confirmar plaza", "chart": "Plantas por semana", "week": "S",
    "scan": ("Escanea el código", "para ver el programa."),
}
PRACTICE_EN = {
    "title": "Home vegetable garden workshop", "form": "Sign-up form",
    "fields": (("Name", "Lucy Example Reed"), ("Email", "lucy@example.com"), ("Phone", "(202) 555-0143"),
               ("Address", "12 Example Street"), ("Card number", "4000 0000 0000 0002"), ("Password", "lettuce-2026")),
    "note": ("Bring gloves and a pot at least eight inches wide.", "We start on Saturday at ten, next to the fountain."),
    "button": "Confirm my spot", "chart": "Plants per week", "week": "W",
    "scan": ("Scan the code", "to see the program."),
}


def make_practice(texts, name):
    """Imagen inventada para practicar con el editor desde los tutoriales: datos, un gráfico y un código QR."""
    import zxingcpp
    from PIL import Image, ImageDraw, ImageFont

    def font(size, bold=False):
        return ImageFont.truetype("seguisb.ttf" if bold else "segoeui.ttf", size)

    ink, soft, green = "#17251C", "#5B665F", "#1E5B3A"
    im = Image.new("RGB", (1040, 680), "#FFFFFF")
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 1040, 92), fill=green)
    d.text((40, 24), texts["title"], font=font(32, True), fill="#FFFFFF")
    d.text((1000, 34), texts["form"], font=font(20), fill="#D5E6DB", anchor="ra")
    for i, (label, value) in enumerate(texts["fields"]):
        y = 128 + i * 50
        d.text((40, y), f"{label}:", font=font(21), fill=soft)
        d.text((190, y), value, font=font(21, True), fill=ink)
        d.line((40, y + 40, 560, y + 40), fill="#E1E6E2")
    d.text((40, 462), texts["note"][0], font=font(20), fill=ink)
    d.text((40, 496), texts["note"][1], font=font(20), fill=ink)
    d.rounded_rectangle((40, 560, 260, 616), 8, fill="#C8643B")
    d.text((150, 588), texts["button"], font=font(20, True), fill="#FFFFFF", anchor="mm")
    d.rounded_rectangle((620, 124, 1000, 396), 10, fill="#EDF3E8")
    d.text((644, 140), texts["chart"], font=font(20, True), fill=ink)
    for i, n in enumerate((3, 5, 4, 8, 11)):
        x = 652 + i * 68
        d.rectangle((x, 356 - n * 14, x + 44, 356), fill="#C8643B" if n == 11 else "#3C8F6B")
        d.text((x + 22, 352 - n * 14), str(n), font=font(17, True), fill=ink, anchor="mb")
        d.text((x + 22, 362), f"{texts['week']}{i + 1}", font=font(16), fill=soft, anchor="ma")
    code = zxingcpp.create_barcode("https://example.com/huerto", zxingcpp.BarcodeFormat.QRCode)
    qr = Image.fromarray(zxingcpp.write_barcode_to_image(code)).convert("L")
    k = 170 // qr.width
    im.paste(qr.resize((qr.width * k, qr.height * k), Image.Resampling.NEAREST), (620, 436))
    d.text((830, 500), texts["scan"][0], font=font(20, True), fill=ink)
    d.text((830, 530), texts["scan"][1], font=font(18), fill=soft)
    im.quantize(64, dither=Image.Dither.NONE).save(os.path.join(ASSETS, name), optimize=True)
    print("imagen de práctica generada:", name)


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
    make_practice(PRACTICE_ES, "practica.png")
    make_practice(PRACTICE_EN, "practica_en.png")
    make_shutter_wav()
