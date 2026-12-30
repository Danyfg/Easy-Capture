"""Ajustes persistentes e historial de capturas."""
from __future__ import annotations

import json
import os
import tempfile
import time
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

from . import paths
from .i18n import LANGUAGES, tr

CONFIG_FILE = "config.json"
HISTORY_FILE = "history.json"
RUNTIME_FILE = "runtime.json"

DEFAULT_HOTKEYS = {
    "region": "Ctrl+Alt+R",
    "freeform": "Ctrl+Alt+L",
    "fullscreen": "Ctrl+Alt+P",
    "window": "Ctrl+Alt+W",
    "browser_page": "Ctrl+Alt+F",
    "video": "Ctrl+Alt+V",
    "color": "Ctrl+Alt+C",
}

HOTKEY_LABELS = {
    "browser_page": "Pantalla con scroll",
    "region": "Capturar región",
    "freeform": "Capturar forma libre",
    "fullscreen": "Capturar pantalla completa",
    "window": "Capturar ventana activa",
    "video": "Grabar vídeo / detener",
    "color": "Cuentagotas",
}

MAX_HISTORY = 40


@dataclass
class Settings:
    output_dir: str = ""
    copy_to_clipboard: bool = True
    play_sound: bool = True
    all_monitors: bool = True
    delay_seconds: int = 0
    hotkeys_enabled: bool = True
    hotkeys: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_HOTKEYS))
    capture_browser: str = "auto"  # auto | chrome | edge | brave | vivaldi | opera
    debug_port: int = 9222
    confirm_delete: bool = True
    theme: str = "system"  # system (como Windows) | light | dark
    language: str = ""  # es | en; vacío: el de Windows
    show_toast: bool = True
    include_cursor: bool = False  # que salga el puntero del ratón
    region_adjust: bool = True  # retocar la zona antes de guardar; si no, se captura al soltar
    region_loupe: bool = True
    last_region: list[int] | None = None  # izquierda, arriba, derecha, abajo; se repite con R
    export_dir: str = ""  # última carpeta de «Exportar»; vacío = carpeta de capturas
    video_area: str = "fullscreen"  # fullscreen | region
    video_system_audio: bool = True
    video_microphone: bool = False
    # Ocultar datos sensibles (los tipos están en sensitive.TYPES)
    hide_auto: bool = False  # también al capturar, antes de guardar
    hide_style: str = "redact"  # redact | pixelate
    hide_skip: list[str] = field(default_factory=lambda: ["ip"])  # tipos que NO se ocultan
    hide_words: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        last = self.last_region
        if not (isinstance(last, (list, tuple)) and len(last) == 4 and all(isinstance(v, int) for v in last)):
            self.last_region = None
        if self.theme not in ("system", "light", "dark"):
            self.theme = "system"
        if self.language not in LANGUAGES:
            self.language = ""
        if not self.output_dir:
            self.output_dir = str(paths.default_output_dir())
        merged = dict(DEFAULT_HOTKEYS)
        merged.update(self.hotkeys or {})
        self.hotkeys = merged
        try:
            self.delay_seconds = int(self.delay_seconds)
        except Exception:
            self.delay_seconds = 0
        if self.delay_seconds not in (0, 1, 3, 5, 10):
            self.delay_seconds = 0
        try:
            self.debug_port = int(self.debug_port)
        except Exception:
            self.debug_port = 9222

    @property
    def output_path(self) -> Path:
        return Path(self.output_dir)


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp_", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    finally:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass


def _read_json(path: Path, default: Any) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def load_settings() -> Settings:
    raw = _read_json(paths.config_dir() / CONFIG_FILE, {})
    if not isinstance(raw, dict):
        raw = {}
    valid = {f.name for f in fields(Settings)}
    data = {k: v for k, v in raw.items() if k in valid}
    try:
        return Settings(**data)
    except Exception:
        return Settings()


def save_settings(settings: Settings) -> None:
    _atomic_write_json(paths.config_dir() / CONFIG_FILE, asdict(settings))


def load_history() -> list[dict]:
    raw = _read_json(paths.config_dir() / HISTORY_FILE, [])
    if not isinstance(raw, list):
        return []
    items: list[dict] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        path = entry.get("path")
        if not path or not os.path.exists(path):
            continue
        items.append(entry)
    return items[:MAX_HISTORY]


def save_history(items: list[dict]) -> None:
    _atomic_write_json(paths.config_dir() / HISTORY_FILE, items[:MAX_HISTORY])


def add_history_entry(entry: dict) -> list[dict]:
    items = [e for e in load_history() if e.get("path") != entry.get("path")]
    items.insert(0, entry)
    items = items[:MAX_HISTORY]
    save_history(items)
    return items


def load_runtime() -> dict:
    raw = _read_json(paths.config_dir() / RUNTIME_FILE, {})
    return raw if isinstance(raw, dict) else {}


def save_runtime(data: dict) -> None:
    _atomic_write_json(paths.config_dir() / RUNTIME_FILE, data)


def update_runtime(**changes: Any) -> dict:
    data = load_runtime()
    data.update(changes)
    save_runtime(data)
    return data


# --- Nombres de archivo -----------------------------------------------------
KIND_LABELS = {
    "fullscreen": "Pantalla completa",
    "region": "Región",
    "freeform": "Forma libre",
    "window": "Ventana",
    "browser_page": "Pantalla con scroll",
    "document": "Pantalla con scroll",
    "joined": "Capturas unidas",
    "opened": "Imagen abierta",
    "video": "Vídeo",
}


def kind_label(kind: str) -> str:
    return tr(KIND_LABELS.get(kind, "Captura"))


_KIND_PREFIX = {
    "fullscreen": "Captura_pantalla",
    "region": "Captura_region",
    "freeform": "Captura_libre",
    "window": "Captura_ventana",
    "browser_page": "Pagina_web",
    "document": "Documento",
    "joined": "Union",
    "opened": "Imagen",
    "video": "Video",
}


def build_capture_path(output_dir: Path, kind: str, when: float | None = None) -> Path:
    """Genera una ruta única: <carpeta>/<prefijo>_AAAAMMDD_HHMMSS.png (o .mp4)"""
    ext = ".mp4" if kind == "video" else ".png"
    output_dir.mkdir(parents=True, exist_ok=True)
    ts = time.localtime(when if when is not None else time.time())
    prefix = tr(_KIND_PREFIX.get(kind, "Captura"))
    base = f"{prefix}_{time.strftime('%Y%m%d_%H%M%S', ts)}"
    candidate = output_dir / f"{base}{ext}"
    counter = 2
    while candidate.exists():
        candidate = output_dir / f"{base}_{counter}{ext}"
        counter += 1
    return candidate
