# -*- mode: python ; coding: utf-8 -*-
"""Especificación de PyInstaller para Easy Capture (un único EasyCapture.exe para Windows).

Uso:
    python -m PyInstaller --noconfirm --clean easy_capture.spec
o simplemente:
    .\\build.ps1
"""
import importlib.util
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve()
ASSETS = ROOT / "assets"

# Recursos que la aplicación busca en tiempo de ejecución con paths.resource_path("assets", ...)
datas = [
    (str(ASSETS / "icon.ico"), "assets"),
    (str(ASSETS / "icon.png"), "assets"),
    (str(ASSETS / "shutter.wav"), "assets"),
    (str(ASSETS / "practica.png"), "assets"),
    (str(ASSETS / "practica_en.png"), "assets"),
]


def _package_dir(name):
    """Carpeta de un paquete instalado (para incluir sus DLLs nativas junto al módulo)."""
    try:
        spec = importlib.util.find_spec(name)
    except Exception:
        return None
    if spec and spec.origin:
        return Path(spec.origin).resolve().parent
    return None


# uiautomation carga estas DLLs (funciones de mapa de bits) desde <paquete>/bin
_uia = _package_dir("uiautomation")
if _uia and (_uia / "bin").is_dir():
    for _dll in ("UIAutomationClient_VC140_X64.dll", "UIAutomationClient_VC140_X86.dll"):
        if (_uia / "bin" / _dll).is_file():
            datas.append((str(_uia / "bin" / _dll), "uiautomation/bin"))

# Traducciones de Qt al español (botones Sí/No/Aceptar/Cancelar, menús contextuales de
# los campos de texto, diálogos estándar de Qt...). Se buscan en <PySide6>/translations.
_pyside = _package_dir("PySide6")
if _pyside and (_pyside / "translations").is_dir():
    for _qm in ("qtbase_es.qm", "qt_es.qm"):
        if (_pyside / "translations" / _qm).is_file():
            datas.append((str(_pyside / "translations" / _qm), "PySide6/translations"))

# Algunos módulos se importan dentro de funciones (solo cuando hacen falta):
# se declaran explícitamente para que el análisis estático de PyInstaller no los pierda.
hiddenimports = [
    "PySide6.QtNetwork",
    "PySide6.QtPrintSupport",
    "PIL.Image",
    "psutil",
    "websocket",
    "uiautomation",
    "comtypes",
    "comtypes.stream",
    "win32clipboard",
    "win32gui",
    "win32process",
    "win32con",
    "win32api",
    "pywintypes",
    "pythoncom",
    "av",
    "pyaudiowpatch",
    "zxingcpp",
]

# El lector de texto de Windows (los módulos nativos se cargan por nombre)
hiddenimports += collect_submodules("winrt")

# Módulos de Qt / biblioteca estándar que la aplicación no usa y que no hace falta arrastrar.
# (numpy solo lo importan las funciones de mapa de bits de uiautomation, que no usamos)
excludes = [
    "tkinter",
    "numpy",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtQuickControls2",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtSql",
    "PySide6.QtTest",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.QtDBus",
    "PySide6.QtXml",
    "PySide6.QtConcurrent",
    "PySide6.QtSvg",
    "PySide6.QtSvgWidgets",
    "PySide6.QtWebSockets",
    "PySide6.QtWebChannel",
    "PySide6.QtHttpServer",
    "PySide6.QtDesigner",
    "PySide6.QtUiTools",
    "PySide6.QtHelp",
    "PySide6.QtBluetooth",
    "PySide6.QtPositioning",
    "PySide6.QtTextToSpeech",
    "PySide6.QtSpatialAudio",
]

a = Analysis(
    [str(ROOT / "run_easy_capture.py")],
    pathex=[str(ROOT / "src")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="EasyCapture",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,  # aplicación de ventana: sin ventana de consola
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ASSETS / "icon.ico"),
    version=str(ROOT / "tools" / "version_info.txt"),
)
