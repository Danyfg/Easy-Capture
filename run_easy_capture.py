"""Punto de entrada de Easy Capture (también usado por PyInstaller)."""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_SRC = os.path.join(_HERE, "src")
if os.path.isdir(_SRC) and _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from easy_capture.app import main  # noqa: E402


def _report_fatal(exc: BaseException) -> None:
    """Registra un error no controlado en %LOCALAPPDATA%\\EasyCapture\\error.log."""
    try:
        import traceback

        from easy_capture import paths

        log_path = paths.data_dir() / "error.log"
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write("---- " + __import__("time").strftime("%Y-%m-%d %H:%M:%S") + " ----\n")
            fh.write("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)) + "\n")
    except Exception:
        pass


if __name__ == "__main__":
    try:
        _code = main()
    except SystemExit:
        raise
    except BaseException as _exc:  # noqa: BLE001
        _report_fatal(_exc)
        raise
    sys.exit(_code)
