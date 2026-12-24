"""Lectura de códigos QR de una imagen. Funciona sin internet."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from PIL import Image


def read_codes(image: Image.Image) -> list[str]:
    """Contenido de cada código QR, de arriba abajo y sin repetidos."""
    import zxingcpp

    kinds = [zxingcpp.BarcodeFormat.QRCode, zxingcpp.BarcodeFormat.MicroQRCode]
    gray = image.convert("L")
    found = []
    # Los muy pequeños solo se leen ampliados; las capturas larguísimas no se amplían
    for scale in (1, 3) if gray.width * gray.height < 12_000_000 else (1,):
        big = gray if scale == 1 else gray.resize((gray.width * scale, gray.height * scale), Image.Resampling.BICUBIC)
        found = zxingcpp.read_barcodes(big, formats=kinds, text_mode=zxingcpp.TextMode.Plain)
        if found:
            break
    found = sorted(found, key=lambda code: (code.position.top_left.y, code.position.top_left.x))
    return list(dict.fromkeys(code.text for code in found if code.text))


def web_link(text: str) -> str:
    """La dirección web que contiene el código, o "" si no es una web."""
    text = text.strip()
    if re.match(r"(?i)www\.[^\s/]+\.", text):
        text = "https://" + text
    if not re.match(r"(?i)https?://", text) or re.search(r"[\s\x00-\x1f\\]", text):
        return ""
    try:
        return text if urlsplit(text).hostname else ""
    except ValueError:
        return ""


def site(link: str) -> str:
    """El sitio que se abriría de verdad: «https://banco.es@otro.com» lleva a otro.com."""
    host = urlsplit(link).hostname or ""
    try:
        return host.encode("idna").decode("ascii")  # letras de otros alfabetos que imitan a las nuestras
    except UnicodeError:
        return host
