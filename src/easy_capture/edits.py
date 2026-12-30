"""Anotaciones de las capturas editadas, para poder seguir cambiándolas después de guardar.

El PNG guardado lleva las anotaciones incrustadas. Aparte, en la carpeta privada de la
aplicación, se conservan la imagen de debajo y la lista de anotaciones. Lo que se pixela o
se tapa NO se conserva: el editor lo incrusta en la imagen antes de entregarla aquí.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtGui import QImage

from . import config, paths
from .i18n import tr


@dataclass
class Edit:
    image: QImage
    annotations: list[dict] = field(default_factory=list)
    frame: dict | None = None


def _folder() -> Path:
    folder = paths.data_dir() / "edits"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _files(path: str) -> tuple[Path, Path]:
    key = hashlib.sha1(os.path.normcase(os.path.abspath(path)).encode("utf-8")).hexdigest()
    return _folder() / f"{key}.json", _folder() / f"{key}.png"


def _digest(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest() if hasattr(hashlib, "file_digest") \
            else hashlib.sha256(fh.read()).hexdigest()


def save(path: str, edit: Edit) -> None:
    """Guarda lo editable de la captura `path`, cuyo archivo ya está escrito."""
    data, base = _files(path)
    data.unlink(missing_ok=True)  # si algo falla, que no quede uno que no corresponde
    temp = base.with_suffix(".tmp")
    try:
        if not edit.image.save(str(temp), "PNG", 80):
            raise OSError(tr("No se pudo escribir {path}", path=temp))
        os.replace(temp, base)
    finally:
        temp.unlink(missing_ok=True)
    config._atomic_write_json(data, {
        "path": os.path.abspath(path), "sha256": _digest(path),
        "annotations": edit.annotations, "frame": edit.frame,
    })


def load(path: str) -> Edit | None:
    """Lo editable de una captura, o None si no hay o el archivo se cambió con otro programa."""
    try:
        data, base = _files(path)
        if not data.is_file():
            return None
        raw = json.loads(data.read_text(encoding="utf-8"))
        if raw["sha256"] != _digest(path):
            return None
        image = QImage(str(base))
        if image.isNull():
            return None
        annotations = []
        for ann in raw["annotations"]:
            if "points" in ann:
                ann["points"] = [tuple(pt) for pt in ann["points"]]
            annotations.append(ann)
        return Edit(image.convertToFormat(QImage.Format.Format_RGB888), annotations, raw.get("frame"))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def remove(path: str) -> None:
    for file in _files(path):
        try:
            file.unlink(missing_ok=True)
        except OSError:
            pass


def prune() -> None:
    """Borra lo que se conservaba de capturas que ya no existen."""
    folder = _folder()
    for data in folder.glob("*.json"):
        try:
            path = json.loads(data.read_text(encoding="utf-8"))["path"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        # Si falta la carpeta entera puede ser un disco desconectado: se deja
        if os.path.isdir(os.path.dirname(path)) and not os.path.exists(path):
            remove(path)
    for base in folder.glob("*.png"):
        if not base.with_suffix(".json").exists():
            base.unlink(missing_ok=True)
