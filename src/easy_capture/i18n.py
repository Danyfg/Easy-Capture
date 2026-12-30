"""Idioma de la aplicación.

En el código los textos van en español, dentro de `tr`; english.py tiene su traducción. Las constantes de los módulos
se quedan en español y se traducen al enseñarlas, porque el idioma puede cambiar con la aplicación abierta.
"""
from __future__ import annotations

import re

from .english import KEYS, TEXTS

LANGUAGES = {"es": "Español", "en": "English"}
_current = "es"


def system_language() -> str:
    """El de Windows: español donde se habla, inglés en los demás."""
    try:
        import ctypes

        primary = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF
    except Exception:
        return "es"
    return "es" if primary in (0x0A, 0x03, 0x56, 0x2D) else "en"  # español, catalán, gallego y euskera


def set_language(code: str) -> str:
    """Vacío o desconocido: el de Windows. Devuelve el que queda puesto."""
    global _current
    _current = code if code in LANGUAGES else system_language()
    return _current


def language() -> str:
    return _current


def tr(text: str, /, **values) -> str:
    """El texto en el idioma en uso; `values` rellena sus {huecos}."""
    if _current == "en":
        text = TEXTS.get(text, text)
    return text.format(**values) if values else text


def key_names(combo: str) -> str:
    """Una combinación con las teclas como se llaman en el teclado: «Ctrl + Mayús + R» o «Ctrl + Shift + R»."""
    names = KEYS if _current == "en" else {"Shift": "Mayús"}
    return re.sub(r"[^\s+]+", lambda m: names.get(m[0], m[0]), combo)
