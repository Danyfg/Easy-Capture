"""Orquestación de capturas: obtener la imagen, guardarla, portapapeles e historial."""
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw

from . import browser, config, edits, joiner, paths, screen_capture, winapi
from .browser import BrowserError
from .i18n import tr
from .screen_capture import DesktopShot

_OWN_DESKTOP_CLASSES = {"progman", "workerw", "shell_traywnd", "shell_secondarytraywnd"}


@dataclass
class CaptureOutcome:
    ok: bool
    kind: str
    label: str = ""
    path: str = ""
    width: int = 0
    height: int = 0
    clip: bool = False
    error: str = ""
    code: str = ""
    hint: str = ""
    url: str = ""
    title: str = ""
    method: str = ""
    warning: str = ""
    thumb: str = ""  # miniatura aparte (vídeos)
    duration: float = 0.0
    elapsed: float = 0.0
    action: str = "save"  # save | copy (solo al portapapeles, sin archivo: path vacío) | edit

    @property
    def filename(self) -> str:
        return os.path.basename(self.path) if self.path else ""

    def to_history(self) -> dict:
        return {
            "path": self.path,
            "kind": self.kind,
            "label": self.label or config.kind_label(self.kind),
            "width": self.width,
            "height": self.height,
            "created": time.time(),
            "url": self.url,
            "title": self.title,
            "method": self.method,
            **({"thumb": self.thumb, "duration": self.duration} if self.kind == "video" else {}),
        }


def _fail(kind: str, message: str, code: str, hint: str = "") -> CaptureOutcome:
    return CaptureOutcome(
        ok=False, kind=kind, label=config.kind_label(kind),
        error=message, code=code, hint=hint,
    )


def resolve_active_target(own_pids: set[int], exclude_hwnds: set[int] | None = None) -> tuple[int, int] | None:
    """Devuelve (hwnd, pid) de la ventana «activa» que no sea de Easy Capture.

    Si el primer plano es de otra aplicación, se usa esa ventana. Si el primer
    plano es nuestro (o el escritorio), se toma la primera ventana de otra
    aplicación en el orden Z.
    """
    exclude_hwnds = exclude_hwnds or set()
    fg = winapi.get_foreground_window()
    if fg and fg not in exclude_hwnds:
        pid = winapi.get_window_pid(fg)
        cls = winapi.get_class_name(fg).lower()
        if pid not in own_pids and winapi.is_window_visible(fg) and not winapi.is_window_minimized(fg):
            if cls in _OWN_DESKTOP_CLASSES:
                return winapi.find_target_window(own_pids, exclude_hwnds)
            return (fg, pid)
    return winapi.find_target_window(own_pids, exclude_hwnds)


def _write_new(path: Path, data: bytes) -> None:
    """Escribe un archivo nuevo; si falla (p. ej. disco lleno), no lo deja a medias."""
    try:
        path.write_bytes(data)
    except OSError:
        path.unlink(missing_ok=True)
        raise


def _save_image(data: bytes, settings: config.Settings, kind: str, log=None) -> tuple[str, str, str]:
    """Guarda la imagen (un PNG) en disco. Devuelve (ruta, error, aviso)."""
    target_dir = Path(settings.output_dir)
    error = ""
    warning = ""
    path: Path | None = None
    try:
        path = config.build_capture_path(target_dir, kind)
        _write_new(path, data)
    except Exception as exc:
        error = str(exc)
        log and log(f"save failed in {target_dir}: {exc}")
        # Plan B: carpeta predeterminada
        try:
            fallback = paths.default_output_dir()
            path = config.build_capture_path(fallback, kind)
            _write_new(path, data)
            warning = (
                tr("No se pudo guardar en la carpeta configurada; la captura se guardó en {fallback}.", fallback=fallback)
            )
            error = ""
        except Exception as exc2:
            return "", tr("No se pudo guardar la captura: {error}", error=exc2), ""
    return str(path), error, warning


def _hide_sensitive(image: Image.Image, settings: config.Settings, log=None) -> tuple[Image.Image, str, str]:
    """Si está activado, tapa los datos antes de guardar y copiar. Devuelve (imagen, nota, aviso)."""
    if not settings.hide_auto:
        return image, "", ""
    try:
        from . import sensitive

        matches = sensitive.find(image, sensitive.enabled(settings.hide_skip), settings.hide_words)
        if not matches:
            return image, tr("No se detectaron datos sensibles."), ""
        note = tr("Ocultado: {summary}. Revisa que no falte nada.", summary=sensitive.summary(matches))
        return sensitive.cover(image, matches, settings.hide_style), note, ""
    except Exception as exc:
        log and log("hide failed", repr(exc))
        return image, "", tr("No se han ocultado los datos sensibles. {error}", error=exc)


def _finalize(
    image: Image.Image,
    kind: str,
    settings: config.Settings,
    *,
    url: str = "",
    title: str = "",
    method: str = "",
    copy_only: bool = False,
    log=None,
) -> CaptureOutcome:
    t0 = time.perf_counter()
    label = config.kind_label(kind)
    image, hint, hide_warning = _hide_sensitive(image, settings, log)
    if copy_only:
        try:
            copied = winapi.set_clipboard_image(image)
        except Exception:
            copied = False
        if not copied:
            return _fail(kind, tr("No se pudo copiar la captura al portapapeles."), "copy_failed",
                         hint=tr("Otra aplicación puede estar usándolo. Vuelve a intentarlo."))
        return CaptureOutcome(ok=True, kind=kind, label=label, width=image.width, height=image.height, clip=True,
                              warning=hide_warning, hint=hint, action="copy", elapsed=time.perf_counter() - t0)
    png = winapi.png_data(image)  # el mismo para el archivo y el portapapeles
    path, save_error, warning = _save_image(png, settings, kind, log=log)
    warning = " ".join(filter(None, (hide_warning, warning)))
    clip = False
    if settings.copy_to_clipboard:
        try:
            clip = winapi.set_clipboard_image(image, png)
        except Exception:
            clip = False
    if not path:
        out = _fail(kind, save_error, "save_failed")
        out.clip = clip
        out.width, out.height = image.size
        out.elapsed = time.perf_counter() - t0
        return out
    outcome = CaptureOutcome(
        ok=True, kind=kind, label=label, path=path,
        width=image.width, height=image.height, clip=clip,
        url=url, title=title, method=method, warning=warning, hint=hint,
    )
    try:
        config.add_history_entry(outcome.to_history())
    except Exception:
        pass
    outcome.elapsed = time.perf_counter() - t0
    return outcome


# --- Capturas ---------------------------------------------------------------
def capture_fullscreen(settings: config.Settings, log=None) -> CaptureOutcome:
    """Captura todas las pantallas (o solo la del cursor según los ajustes)."""
    try:
        shot = screen_capture.capture_desktop(cursor=settings.include_cursor)
    except Exception as exc:
        return _fail("fullscreen", tr("No se pudo capturar la pantalla: {error}", error=exc), "capture_failed")
    if settings.all_monitors:
        image = shot.image
    else:
        monitor = winapi.monitor_at_point(*winapi.get_cursor_pos())
        image = shot.crop_physical(monitor.rect)
    return _finalize(image, "fullscreen", settings, log=log)


def capture_region(settings: config.Settings, region: tuple[int, int, int, int], shot: DesktopShot, *,
                   copy_only: bool = False) -> CaptureOutcome:
    """Recorta la región (coordenadas físicas globales) de una captura del escritorio."""
    l, t, r, b = (int(round(v)) for v in region)
    if r - l < 2 or b - t < 2:
        return _fail("region", tr("La región seleccionada es demasiado pequeña."), "region_too_small")
    image = shot.crop_physical((l, t, r, b))
    return _finalize(image, "region", settings, copy_only=copy_only)


def cut_out(image: Image.Image, points: list[tuple[float, float]]) -> Image.Image:
    """Deja solo lo que hay dentro del contorno; el resto queda transparente.

    Lo de fuera se pinta además de blanco: así no viaja escondido en el archivo y los
    programas que no entienden la transparencia muestran un fondo limpio."""
    k = 4 if image.width * image.height <= 4_000_000 else 2  # borde suavizado
    mask = Image.new("L", (image.width * k, image.height * k), 0)
    ImageDraw.Draw(mask).polygon([(x * k, y * k) for x, y in points], fill=255)
    mask = mask.reduce(k)
    out = Image.composite(image.convert("RGB"), Image.new("RGB", image.size, "white"), mask)
    out.putalpha(mask)
    return out


def capture_freeform(
    settings: config.Settings, region: tuple[int, int, int, int], points: list[tuple[float, float]], shot: DesktopShot,
    *, copy_only: bool = False,
) -> CaptureOutcome:
    """Recorta un contorno dibujado a mano (coordenadas físicas globales)."""
    left, top, right, bottom = region
    if right - left < 2 or bottom - top < 2 or len(points) < 3:
        return _fail("freeform", tr("La forma dibujada es demasiado pequeña."), "region_too_small")
    image = shot.crop_physical(region)
    return _finalize(cut_out(image, [(x - left, y - top) for x, y in points]), "freeform", settings, copy_only=copy_only)


def capture_active_window(
    settings: config.Settings,
    own_pids: set[int],
    exclude_hwnds: set[int] | None = None,
    log=None,
) -> CaptureOutcome:
    """Captura la ventana que está en primer plano (sin sombras)."""
    target = resolve_active_target(own_pids, exclude_hwnds)
    if not target:
        return _fail("window", tr("No hay ninguna ventana activa que capturar."), "no_window")
    hwnd, _pid = target
    title = winapi.get_window_title(hwnd)
    try:
        shot = screen_capture.capture_desktop(cursor=settings.include_cursor)
    except Exception as exc:
        return _fail("window", tr("No se pudo capturar la pantalla: {error}", error=exc), "capture_failed")
    image = screen_capture.capture_window(shot, hwnd)
    if image is None:
        return _fail(
            "window",
            tr("La ventana activa está minimizada o fuera de la pantalla."),
            "window_not_visible",
            hint=tr("Restaura la ventana y vuelve a intentarlo."),
        )
    return _finalize(image, "window", settings, title=title, log=log)


def capture_browser_page(
    settings: config.Settings,
    own_pids: set[int],
    exclude_hwnds: set[int] | None = None,
    log=None,
    *, force_scroll: bool = False,
) -> CaptureOutcome:
    """Captura entero lo que está en primer plano: la página web o el documento de otra aplicación."""
    t0 = time.perf_counter()
    target = resolve_active_target(own_pids, exclude_hwnds)
    if not target:
        out = _fail(
            "browser_page",
            tr("No hay ninguna ventana en primer plano."),
            "no_window",
            hint=tr("Abre la página o el documento, deja su ventana delante y vuelve a intentarlo."),
        )
        out.elapsed = time.perf_counter() - t0
        return out
    hwnd, pid = target
    try:
        import pythoncom
        pythoncom.CoInitialize()
        try:
            result, bw = browser.capture_browser_page(hwnd, pid, settings, log=log, force_scroll=force_scroll)
        finally:
            pythoncom.CoUninitialize()
    except BrowserError as exc:
        log and log(f"browser error: {exc.code}: {exc}")
        if exc.code in ("not_browser", "no_scroll"):
            out = _capture_document(hwnd, pid, settings, log, scrolls=exc.code == "not_browser")
            out.elapsed = time.perf_counter() - t0
            return out
        out = _fail("browser_page", str(exc), exc.code, hint=exc.hint)
        out.elapsed = time.perf_counter() - t0
        return out
    except Exception as exc:  # error inesperado
        log and log(f"browser unexpected error: {exc!r}")
        out = _fail("browser_page", tr("No se pudo capturar la página: {error}", error=exc), "unexpected")
        out.elapsed = time.perf_counter() - t0
        return out
    out = _finalize(
        result.image,
        "browser_page",
        settings,
        url=result.url or bw.url,
        title=result.title or bw.title,
        method=result.method,
        log=log,
    )
    if result.truncated:
        out.warning = tr("Captura parcial. Se alcanzó el límite de altura o de desplazamientos.")
    out.elapsed = time.perf_counter() - t0
    return out


def _capture_document(hwnd: int, pid: int, settings: config.Settings, log=None, *, scrolls: bool = True) -> CaptureOutcome:
    """Captura entero el documento de cualquier aplicación (Word, lectores de PDF...)."""
    from .scroll_stitch import ScrollStitchError, capture_full_page_scroll

    title = winapi.get_window_title(hwnd)
    try:
        if not scrolls:
            raise ScrollStitchError("", "no_scroll")
        result = capture_full_page_scroll(hwnd, pid, log=log, any_app=True)
    except ScrollStitchError as exc:
        if exc.code != "no_scroll":
            return _fail("document", str(exc), exc.code)
        # Todo cabe en la ventana (o no se deja desplazar): mejor eso que nada
        image = None
        if winapi.get_foreground_window() == hwnd:
            image = screen_capture.capture_window(screen_capture.capture_desktop(), hwnd)
        if image is None:
            return _fail("document", str(exc) or tr("No se pudo capturar la ventana."), exc.code)
        out = _finalize(image, "document", settings, title=title, method="window", log=log)
        out.warning = " ".join(filter(None, (
            out.warning, tr("No se ha encontrado nada que desplazar: se ha capturado la ventana tal como estaba."))))
        return out
    except Exception as exc:
        log and log(f"document unexpected error: {exc!r}")
        return _fail("document", tr("No se pudo capturar el documento: {error}", error=exc), "unexpected")
    out = _finalize(result.image, "document", settings, title=title, method=result.method, log=log)
    if result.truncated:
        out.warning = " ".join(filter(None, (
            out.warning, tr("Captura parcial. El documento es más largo de lo que cabe en una imagen."))))
    return out


def capture_from_request(
    kind: str,
    settings: config.Settings,
    own_pids: set[int],
    *,
    region: tuple[int, int, int, int] | None = None,
    points: list[tuple[float, float]] | None = None,
    shot: DesktopShot | None = None,
    exclude_hwnds: set[int] | None = None,
    action: str = "save",
    log=None,
) -> CaptureOutcome:
    """Punto de entrada único para el controlador de la interfaz.

    `action`: qué se eligió en la selección; «copy» no guarda archivo."""
    if kind == "fullscreen":
        return capture_fullscreen(settings, log=log)
    if kind == "region":
        if region is None or shot is None:
            return _fail("region", tr("No se seleccionó ninguna región."), "region_too_small")
        out = capture_region(settings, region, shot, copy_only=action == "copy")
        out.action = action
        return out
    if kind == "freeform":
        if region is None or shot is None or not points:
            return _fail("freeform", tr("No se dibujó ninguna forma."), "region_too_small")
        out = capture_freeform(settings, region, points, shot, copy_only=action == "copy")
        out.action = action
        return out
    if kind == "window":
        return capture_active_window(settings, own_pids, exclude_hwnds, log=log)
    if kind in ("browser_page", "scroll"):
        return capture_browser_page(settings, own_pids, exclude_hwnds, log=log, force_scroll=kind == "scroll")
    return _fail(kind, tr("Tipo de captura desconocido: {kind}", kind=kind), "bad_kind")


# --- Historial --------------------------------------------------------------
def join_captures(files: list[str], options: dict, settings: config.Settings, log=None) -> CaptureOutcome:
    """Une varias capturas y guarda el resultado como una más."""
    try:
        image = joiner.join(files, **options)
    except joiner.JoinError as exc:
        return _fail("joined", str(exc), "join_failed")
    except Exception as exc:
        log and log("join failed", repr(exc))
        return _fail("joined", tr("No se pudieron unir las capturas: {error}", error=exc), "join_failed")
    return _finalize(image, "joined", settings, log=log)


def open_image(image: Image.Image, title: str, settings: config.Settings, log=None) -> CaptureOutcome:
    """Guarda como una captura más una imagen de fuera, para editarla sin tocar la original."""
    path, error, warning = _save_image(winapi.png_data(image), settings, "opened", log=log)
    if not path:
        return _fail("opened", error, "save_failed")
    outcome = CaptureOutcome(ok=True, kind="opened", label=config.kind_label("opened"), path=path,
                             width=image.width, height=image.height, title=title, warning=warning, action="edit")
    try:
        config.add_history_entry(outcome.to_history())
    except Exception:
        pass
    return outcome


def finalize_video(result) -> CaptureOutcome:
    """Registra en el historial una grabación terminada."""
    if not result.ok:
        return _fail("video", result.error, "recording_failed")
    thumb = ""
    if result.thumb is not None:
        try:
            folder = paths.data_dir() / "thumbs"
            folder.mkdir(exist_ok=True)
            target = folder / (Path(result.path).stem + ".jpg")
            image = result.thumb.copy()
            image.thumbnail((640, 640))
            image.convert("RGB").save(target, "JPEG", quality=85)
            thumb = str(target)
        except Exception:
            pass
    outcome = CaptureOutcome(
        ok=True, kind="video", label=config.kind_label("video"), path=result.path,
        width=result.width, height=result.height, duration=result.duration, thumb=thumb,
        warning=" ".join(result.warnings),
    )
    try:
        config.add_history_entry(outcome.to_history())
    except Exception:
        pass
    return outcome


def add_edited_video(path: str) -> CaptureOutcome:
    """Registra en el historial un vídeo guardado desde el editor."""
    from .video_edit import FrameReader, read_info
    from .video_recorder import RecordingResult

    info, thumb = read_info(path), None
    try:
        reader = FrameReader(path)
        try:
            thumb = reader.at(0.0).to_image()
        finally:
            reader.close()
    except Exception:
        pass  # sin miniatura, pero guardado
    return finalize_video(RecordingResult(path, info.width, info.height, info.duration, thumb=thumb))


def update_capture_size(path: str, width: int, height: int) -> None:
    """Actualiza en el historial las dimensiones de una captura editada."""
    key = os.path.normcase(os.path.normpath(path))
    items = config.load_history()
    for entry in items:
        if os.path.normcase(os.path.normpath(entry["path"])) == key:
            entry["width"], entry["height"] = width, height
            config.save_history(items)
            return


def remove_capture(path: str, delete_file: bool = True) -> list[dict]:
    """Elimina una captura del historial y, si se pide, del disco."""
    items = []
    for entry in config.load_history():
        if entry.get("path") != path:
            items.append(entry)
        elif entry.get("thumb"):
            Path(entry["thumb"]).unlink(missing_ok=True)
    config.save_history(items)
    edits.remove(path)  # tampoco debe quedar la imagen sin anotaciones
    if delete_file:
        try:
            os.remove(path)
        except OSError:
            pass
    return items
