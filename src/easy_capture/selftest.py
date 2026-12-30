"""Autodiagnóstico de Easy Capture (`EasyCapture.exe --selftest`).

Comprueba, sin abrir la ventana principal, que los componentes internos funcionan:
recursos empaquetados, carpetas, portapapeles, captura de pantalla, UI Automation,
dependencias y navegadores disponibles. Devuelve 0 si todo es correcto.
"""
from __future__ import annotations

import os
import sys


def run_selftest() -> int:
    from . import __version__, browser, paths, winapi

    ok = True

    def good(name: str, detail: str = "") -> None:
        print(f"[OK]    {name}" + (f": {detail}" if detail else ""), flush=True)

    def bad(name: str, detail: str = "") -> None:
        nonlocal ok
        ok = False
        print(f"[FALLO] {name}" + (f": {detail}" if detail else ""), flush=True)

    print(f"Easy Capture {__version__} — autodiagnóstico")
    print(f"  Ejecutable: {sys.executable}")
    print(f"  Empaquetado: {'sí' if paths.is_frozen() else 'no'} · Python {sys.version.split()[0]}")
    print()

    # 1) Recursos empaquetados (icono, logotipo, sonido)
    recursos = (
        ("icono", paths.app_icon_path()),
        ("logotipo", paths.app_logo_path()),
        ("sonido", paths.resource_path("assets", "shutter.wav")),
        ("imagen de práctica", paths.resource_path("assets", "practica.png")),
        ("imagen de práctica (inglés)", paths.resource_path("assets", "practica_en.png")),
    )
    for label, p in recursos:
        try:
            if p.is_file() and p.stat().st_size > 0:
                good(f"Recurso: {label}", str(p))
            else:
                bad(f"Recurso: {label}", f"no encontrado en {p}")
        except Exception as exc:
            bad(f"Recurso: {label}", repr(exc))

    # 2) Carpetas de configuración y capturas
    try:
        cfg_dir = paths.config_dir()
        probe = cfg_dir / ".selftest.tmp"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        good("Carpeta de configuración", str(cfg_dir))
    except Exception as exc:
        bad("Carpeta de configuración", repr(exc))
    try:
        out_dir = paths.default_output_dir()
        out_dir.mkdir(parents=True, exist_ok=True)
        good("Carpeta de capturas predeterminada", str(out_dir))
    except Exception as exc:
        bad("Carpeta de capturas predeterminada", repr(exc))

    # 3) Captura de pantalla (GDI)
    try:
        from . import screen_capture

        shot = screen_capture.capture_desktop(cursor=True)
        if shot.image.width > 0 and shot.image.height > 0:
            good("Captura de pantalla (GDI)", f"escritorio virtual {shot.image.width}×{shot.image.height}")
        else:
            bad("Captura de pantalla (GDI)", "imagen vacía")
    except Exception as exc:
        bad("Captura de pantalla (GDI)", repr(exc))

    try:
        good("Ventanas bajo el ratón", f"{len(winapi.window_layers())} a la vista")
    except Exception as exc:
        bad("Ventanas bajo el ratón", repr(exc))

    # 4) Portapapeles (copia y lectura de una imagen pequeña)
    try:
        from PIL import Image, ImageGrab

        probe_img = Image.new("RGB", (32, 24), (20, 40, 80))
        if winapi.set_clipboard_image(probe_img):
            got = ImageGrab.grabclipboard()
            if got is not None and tuple(getattr(got, "size", ())) == (32, 24):
                good("Portapapeles (imagen)", "copia y lectura correctas")
            else:
                bad("Portapapeles (imagen)", "no se pudo leer la imagen copiada")
        else:
            bad("Portapapeles (imagen)", "no se pudo abrir el portapapeles (¿sesión de Windows bloqueada?)")
    except Exception as exc:
        bad("Portapapeles (imagen)", repr(exc))

    # 5) UI Automation + comtypes (lectura de la URL del navegador)
    try:
        import uiautomation as auto

        root = auto.GetRootControl()
        _ = root.ControlTypeName
        children = root.GetChildren()
        good("UI Automation (comtypes)", f"escritorio con {len(children)} ventanas de nivel superior")
    except Exception as exc:
        bad("UI Automation (comtypes)", repr(exc))

    # 6) Bibliotecas de captura de página (CDP) y utilidades
    try:
        import websocket

        good("websocket-client (CDP)", str(getattr(websocket, "__version__", "")))
    except Exception as exc:
        bad("websocket-client (CDP)", repr(exc))
    try:
        import psutil

        good("psutil", str(psutil.__version__))
    except Exception as exc:
        bad("psutil", repr(exc))
    try:
        from PIL import __version__ as pil_version

        good("Pillow", str(pil_version))
    except Exception as exc:
        bad("Pillow", repr(exc))

    # Grabación de vídeo: codifica un MP4 mínimo con audio
    try:
        import tempfile

        import av
        import pyaudiowpatch  # noqa: F401

        from .video_recorder import Mp4Writer

        with tempfile.TemporaryDirectory() as folder:
            target = os.path.join(folder, "prueba.mp4")
            writer = Mp4Writer(target, 64, 64, 30, True)
            for i in range(10):
                writer.video(av.VideoFrame(64, 64, "bgr0"), i)
                writer.audio(bytes(1600 * 4))
            writer.close()
            with av.open(target) as check:
                frames = sum(1 for _ in check.decode(video=0))
        if frames == 10:
            good("Grabación de vídeo (H.264 + AAC)", f"PyAV {av.__version__}")
        else:
            bad("Grabación de vídeo (H.264 + AAC)", f"{frames} de 10 fotogramas")
    except Exception as exc:
        bad("Grabación de vídeo (H.264 + AAC)", repr(exc))

    # Exportación e impresión
    try:
        import tempfile

        from PySide6.QtGui import QColor, QImage
        from PySide6.QtPrintSupport import QPrinterInfo

        from .exporter import IMAGE_FORMATS, export

        picture = QImage(64, 64, QImage.Format.Format_RGB888)
        picture.fill(QColor("#336699"))
        with tempfile.TemporaryDirectory() as folder:
            for ext in IMAGE_FORMATS:
                export(picture, os.path.join(folder, "prueba" + ext))
            clip = os.path.join(folder, "prueba.mp4")
            writer = Mp4Writer(clip, 64, 64, 30, False)
            for i in range(15):
                writer.video(av.VideoFrame(64, 64, "bgr0"), i)
            writer.close()
            export(clip, os.path.join(folder, "prueba.gif"))
            from .video_edit import Clip, Cut, Zone, read_info

            joined = export(Cut(clip, (Clip(0.3, 0.5), Clip(0.0, 0.4, speed=2.0)), (Zone(8, 8, 32, 32, 0.0, 0.5),)),
                            os.path.join(folder, "editado.mp4"))
            if not 0.35 < read_info(joined).duration < 0.45:
                raise ValueError("el vídeo editado no dura lo que debe")
        good("Exportación (PDF, JPG, WebP, PNG, GIF)", "todos los formatos")
        good("Impresión", f"{len(QPrinterInfo.availablePrinterNames())} impresoras instaladas")
    except Exception as exc:
        bad("Exportación e impresión", repr(exc))

    # Lector de texto y ocultación de datos
    try:
        from PIL import Image, ImageDraw, ImageFont

        from . import ocr, sensitive

        sample = Image.new("RGB", (420, 60), "white")
        ImageDraw.Draw(sample).text((12, 16), "Correo: prueba@ejemplo.com", "black", ImageFont.truetype("segoeui.ttf", 20))
        text = ocr.read_text(sample)
        if len(sensitive.find(sample, ["email"])) == 1:
            good("Lector de texto y datos sensibles", text)
        else:
            bad("Lector de texto y datos sensibles", f"no se detectó el correo: {text!r}")
    except Exception as exc:
        bad("Lector de texto y datos sensibles", repr(exc))

    # Códigos QR
    try:
        import zxingcpp

        from . import qr

        made = memoryview(zxingcpp.create_barcode("https://ejemplo.com", zxingcpp.BarcodeFormat.QRCode).to_image(scale=4))
        codes = qr.read_codes(Image.frombytes("L", (made.shape[1], made.shape[0]), bytes(made)))
        if codes == ["https://ejemplo.com"]:
            good("Códigos QR", codes[0])
        else:
            bad("Códigos QR", f"lectura incorrecta: {codes!r}")
    except Exception as exc:
        bad("Códigos QR", repr(exc))

    # 7) Navegadores instalados y navegador para el modo captura
    try:
        installed = browser.installed_browsers()
        if installed:
            good("Navegadores detectados", ", ".join(f"{k} ({os.path.basename(v)})" for k, v in installed.items()))
        else:
            bad("Navegadores detectados", "no se encontró ningún navegador compatible")
    except Exception as exc:
        bad("Navegadores detectados", repr(exc))
    try:
        bt, exe = browser.pick_capture_browser("auto")
        good("Navegador para modo captura", f"{bt.name} ({exe})")
    except Exception as exc:
        bad("Navegador para modo captura", str(exc))

    # 8) Traducciones de Qt al español (botones estándar y menús contextuales de Qt)
    try:
        from PySide6.QtCore import QCoreApplication, QLibraryInfo
        from PySide6.QtWidgets import QApplication

        from .app import install_qt_translations

        _app = QApplication.instance() or QApplication(sys.argv[:1])
        loaded = install_qt_translations(_app, "es")
        cancel = QCoreApplication.translate("QPlatformTheme", "Cancel")
        yes = QCoreApplication.translate("QPlatformTheme", "&Yes").replace("&", "")
        if loaded and cancel == "Cancelar" and yes == "Sí":
            good("Traducciones de Qt (español)", f"cargadas desde {QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)}")
        else:
            bad(
                "Traducciones de Qt (español)",
                f"no se cargaron (Cancel={cancel!r}, &Yes={yes!r}); revisa PySide6/translations/qtbase_es.qm",
            )
    except Exception as exc:
        bad("Traducciones de Qt (español)", repr(exc))

    # 9) Fondos y unión de capturas
    try:
        import tempfile
        from pathlib import Path

        from PySide6.QtCore import QSize, Qt
        from PySide6.QtGui import QImage

        from . import framing, joiner

        sample = QImage(200, 100, QImage.Format.Format_RGB888)
        sample.fill(Qt.GlobalColor.red)
        framed = framing.apply(sample, framing.DEFAULT)
        with tempfile.TemporaryDirectory() as folder:
            file = str(Path(folder) / "muestra.png")
            framed.save(file, "PNG")
            joined = joiner.join([file, file])
        if framed.size() == framing.framed_size(QSize(200, 100), framing.DEFAULT) and joined.height == framed.height() * 2:
            good("Fondos y unión de capturas")
        else:
            bad("Fondos y unión de capturas", f"tamaños inesperados: {framed.size()}, {joined.size}")
    except Exception as exc:
        bad("Fondos y unión de capturas", repr(exc))

    # HDR: conversión de color y estado de los monitores
    try:
        import struct

        from . import hdr

        pixel = hdr.to_sdr(struct.pack("<4e", 2.5, 0.0, 2.5, 1.0) * 4, 2, 2, 16, 200.0).getpixel((1, 1))
        active = len(hdr.white_levels())
        if pixel == (255, 0, 255):
            good("Pantallas HDR", f"{active} con HDR activo")
        else:
            bad("Pantallas HDR", f"color inesperado: {pixel}")
    except Exception as exc:
        bad("Pantallas HDR", repr(exc))

    # 10) Abrir y pegar imágenes en el editor
    try:
        from PySide6.QtGui import QImageReader

        from .ui import editor

        missing = {"jpg", "png", "webp", "bmp", "gif", "tiff"} - {bytes(f).decode() for f in QImageReader.supportedImageFormats()}
        copy = editor.picture_image(editor.picture_data(sample))
        if missing or copy.size() != sample.size():
            bad("Imágenes en el editor", f"no se pueden abrir: {', '.join(sorted(missing)) or 'imágenes pegadas'}")
        else:
            good("Imágenes en el editor")
    except Exception as exc:
        bad("Imágenes en el editor", repr(exc))

    print()
    print("Resultado:", "todo correcto." if ok else "se encontraron problemas (revisa las líneas [FALLO]).")
    return 0 if ok else 1
