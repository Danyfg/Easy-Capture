"""Captura de página completa mediante Chrome DevTools Protocol (CDP).

Funciona con cualquier navegador basado en Chromium que tenga abierto un puerto
de depuración remota (--remote-debugging-port): Chrome, Edge, Brave, Vivaldi,
Opera... Incluye el navegador «modo captura» que abre Easy Capture.
"""
from __future__ import annotations

import base64
import io
import json
import re
import socket
import time
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlsplit

from PIL import Image

from .i18n import tr

MAX_DIMENSION = 16000  # límite prudente para capturas «más allá del viewport»


class CdpError(RuntimeError):
    """Error al comunicarse con el navegador por CDP."""

    def __init__(self, message: str, code: str = "cdp_error"):
        super().__init__(message)
        self.code = code


@dataclass
class CaptureResult:
    image: Image.Image
    width: int
    height: int
    truncated: bool = False
    url: str = ""
    title: str = ""
    method: str = "cdp"


# --- HTTP auxiliar ----------------------------------------------------------
def _http_json(port: int, path: str, timeout: float = 1.5):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    url = f"http://127.0.0.1:{port}{path}"
    with opener.open(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def probe_port(port: int, timeout: float = 0.8) -> dict | None:
    """Devuelve /json/version si el puerto es un puerto CDP vivo; si no, None."""
    try:
        info = _http_json(port, "/json/version", timeout=timeout)
        if isinstance(info, dict) and ("webSocketDebuggerUrl" in info or "Browser" in info):
            return info
    except Exception:
        pass
    return None


def list_targets(port: int, timeout: float = 2.0) -> list[dict]:
    try:
        data = _http_json(port, "/json/list", timeout=timeout)
        return [t for t in data if isinstance(t, dict)]
    except Exception as exc:
        raise CdpError(tr("No se pudo consultar el navegador en el puerto {port}: {error}", port=port, error=exc), "no_connection")


def is_port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def find_free_port(start: int = 9222, tries: int = 30) -> int:
    for port in range(start, start + tries):
        if is_port_free(port):
            return port
    raise CdpError(tr("No hay ningún puerto libre para el modo captura"))


def debug_ports_from_processes(exe_names: tuple[str, ...] | list[str]) -> list[int]:
    """Busca --remote-debugging-port en las líneas de comandos de los navegadores."""
    ports: list[int] = []
    try:
        import psutil
    except Exception:
        return ports
    wanted = {n.lower() for n in exe_names}
    try:
        for proc in psutil.process_iter(["name", "cmdline"]):
            try:
                name = (proc.info.get("name") or "").lower()
                if name not in wanted:
                    continue
                cmdline = proc.info.get("cmdline") or []
                for arg in cmdline:
                    m = re.match(r"--remote-debugging-port=(\d+)", arg)
                    if m:
                        port = int(m.group(1))
                        if port > 0 and port not in ports:
                            ports.append(port)
            except Exception:
                continue
    except Exception:
        pass
    return ports


# --- Selección de pestaña ---------------------------------------------------
def normalize_url(url: str) -> str:
    """Normaliza una URL para compararla con la que muestra el navegador."""
    u = (url or "").strip().strip('"')
    if not u:
        return ""
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", u) and not u.startswith(("about:", "chrome:", "edge:", "brave:", "view-source:")):
        u = ("http://" if u.lower().startswith(("localhost", "127.0.0.1")) else "https://") + u
    try:
        parts = urlsplit(u)
        host = parts.netloc.lower()
        if host.startswith("www."):
            host = host[4:]
        path = parts.path.rstrip("/")
        query = f"?{parts.query}" if parts.query else ""
        norm = f"{host}{path}{query}"
        return norm or u.lower()
    except Exception:
        return u.lower()


def _same_site(a: str, b: str) -> bool:
    na, nb = normalize_url(a), normalize_url(b)
    if not na or not nb:
        return False
    return na == nb or na.startswith(nb + "/") or nb.startswith(na + "/") or na.startswith(nb + "?") or nb.startswith(na + "?")


def select_target(targets: list[dict], url: str = "", window_title: str = "") -> dict | None:
    pages = [t for t in targets if t.get("type") == "page" and t.get("webSocketDebuggerUrl")]
    if not pages:
        return None
    if url:
        for t in pages:
            if _same_site(t.get("url", ""), url):
                return t
        # a veces la URL mostrada omite el esquema o www
        for t in pages:
            if normalize_url(t.get("url", "")).split("?")[0] == normalize_url(url).split("?")[0]:
                return t
    if window_title:
        for t in pages:
            title = (t.get("title") or "").strip()
            if title and len(title) > 2 and (window_title.startswith(title) or title in window_title):
                return t
    if len(pages) == 1 and not url:
        return pages[0]
    return None


# --- Cliente WebSocket CDP mínimo -------------------------------------------
class _CdpSession:
    def __init__(self, ws_url: str, timeout: float = 30.0):
        import websocket

        self.timeout = timeout
        try:
            self.ws = websocket.create_connection(
                ws_url,
                timeout=timeout,
                suppress_origin=True,
                http_no_proxy=["127.0.0.1", "localhost", "::1"],
                enable_multithread=False,
            )
        except Exception as exc:
            raise CdpError(tr("No se pudo abrir la conexión con la pestaña: {error}", error=exc), "connect_failed")
        self._id = 0

    def call(self, method: str, params: dict | None = None):
        self._id += 1
        mid = self._id
        try:
            self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        except Exception as exc:
            raise CdpError(tr("Error enviando el comando {method}: {error}", method=method, error=exc), "send_failed")
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            try:
                raw = self.ws.recv()
            except Exception as exc:
                raise CdpError(tr("Tiempo agotado esperando respuesta de {method}: {error}", method=method, error=exc), "timeout")
            if not raw:
                continue
            try:
                msg = json.loads(raw)
            except Exception:
                continue
            if msg.get("id") != mid:
                continue  # evento o respuesta de otra llamada
            if "error" in msg:
                err = msg["error"]
                raise CdpError(f"{method}: {err.get('message', err)}", "protocol_error")
            return msg.get("result", {})
        raise CdpError(tr("Tiempo agotado esperando respuesta de {method}", method=method), "timeout")

    def close(self) -> None:
        try:
            self.ws.close()
        except Exception:
            pass


def _evaluate(session: _CdpSession, expression: str):
    try:
        res = session.call("Runtime.evaluate", {"expression": expression, "returnByValue": True})
        return res.get("result", {}).get("value")
    except CdpError:
        return None


def capture_full_page(port: int, url: str = "", window_title: str = "", ws_timeout: float = 45.0) -> CaptureResult:
    """Captura toda la página (más allá de la zona visible) de la pestaña activa."""
    targets = list_targets(port)
    target = select_target(targets, url, window_title)
    if target is None:
        raise CdpError(
            tr("No se encontró la pestaña activa en el navegador con depuración remota."), "no_target"
        )
    page_url = target.get("url", "")
    scheme = page_url.split(":", 1)[0].lower()
    if scheme in ("chrome", "edge", "brave", "devtools", "chrome-extension", "moz-extension"):
        raise CdpError(tr("Las páginas internas del navegador no se pueden capturar por completo."), "restricted_page")

    session = _CdpSession(target["webSocketDebuggerUrl"], timeout=ws_timeout)
    try:
        # Esperar brevemente a que termine de cargar si aún está cargando.
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            state = _evaluate(session, "document.readyState")
            if state is None or state != "loading":
                break
            time.sleep(0.15)

        metrics = session.call("Page.getLayoutMetrics")
        content = metrics.get("cssContentSize") or metrics.get("contentSize") or {}
        viewport = metrics.get("cssLayoutViewport") or metrics.get("layoutViewport") or {}
        cw = float(content.get("width") or 0)
        ch = float(content.get("height") or 0)
        vw = float(viewport.get("clientWidth") or 0)
        vh = float(viewport.get("clientHeight") or 0)
        if cw <= 0 or ch <= 0:
            iw = _evaluate(session, "Math.max(document.documentElement.scrollWidth, window.innerWidth)")
            ih = _evaluate(session, "Math.max(document.documentElement.scrollHeight, window.innerHeight)")
            cw = cw or float(iw or 0)
            ch = ch or float(ih or 0)
        if cw <= 0 or ch <= 0:
            raise CdpError(tr("La página no tiene contenido capturable."), "empty_page")

        width = max(cw, vw) if vw else cw
        height = max(ch, vh) if vh else ch
        truncated = False
        if width > MAX_DIMENSION:
            width = MAX_DIMENSION
            truncated = True
        if height > MAX_DIMENSION:
            height = MAX_DIMENSION
            truncated = True
        width_i, height_i = int(round(width)), int(round(height))

        attempts = [
            {"format": "png", "fromSurface": True, "captureBeyondViewport": True,
             "clip": {"x": 0, "y": 0, "width": width, "height": height, "scale": 1}},
            {"format": "png", "fromSurface": True, "captureBeyondViewport": True},
            {"format": "png", "fromSurface": False, "captureBeyondViewport": True,
             "clip": {"x": 0, "y": 0, "width": width, "height": height, "scale": 1}},
        ]
        last_error: Exception | None = None
        data_b64 = None
        for params in attempts:
            try:
                res = session.call("Page.captureScreenshot", params)
                data_b64 = res.get("data")
                if data_b64:
                    break
            except CdpError as exc:
                last_error = exc
                continue
        if not data_b64:
            raise CdpError(tr("No se pudo capturar la página: {error}", error=last_error), "capture_failed")

        raw = base64.b64decode(data_b64)
        image = Image.open(io.BytesIO(raw))
        if image.mode not in ("RGB", "RGBA"):
            image = image.convert("RGB")
        if image.mode == "RGBA":
            bg = Image.new("RGB", image.size, (255, 255, 255))
            bg.paste(image, mask=image.split()[-1])
            image = bg
        return CaptureResult(
            image=image, width=image.width, height=image.height,
            truncated=truncated, url=page_url, title=target.get("title", ""),
        )
    finally:
        session.close()
