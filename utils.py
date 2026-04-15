# =============================================================
#  utils.py — Utilidades transversales
# =============================================================

import os
import re
import sys
from datetime import datetime
from urllib.parse import urlparse, urljoin, urlunparse


# ═══════════════════════════════════════════════════════════════
#  LOGGER CON COLORES ANSI
# ═══════════════════════════════════════════════════════════════
class Logger:
    """Logger colorido para la terminal."""

    RESET  = "\033[0m"
    BOLD   = "\033[1m"
    GREEN  = "\033[92m"
    BLUE   = "\033[94m"
    YELLOW = "\033[93m"
    RED    = "\033[91m"
    CYAN   = "\033[96m"
    GRAY   = "\033[90m"

    def _ts(self):
        return f"{self.GRAY}{datetime.now().strftime('%H:%M:%S')}{self.RESET}"

    def info(self, msg: str):
        print(f"{self._ts()} {self.BLUE}[INFO]{self.RESET}  {msg}")

    def ok(self, msg: str):
        print(f"{self._ts()} {self.GREEN}[ OK ]{self.RESET}  {msg}")

    def warn(self, msg: str):
        print(f"{self._ts()} {self.YELLOW}[WARN]{self.RESET}  {msg}", file=sys.stderr)

    def error(self, msg: str):
        print(f"{self._ts()} {self.RED}[ERR ]{self.RESET}  {msg}", file=sys.stderr)

    def skip(self, msg: str):
        print(f"{self._ts()} {self.GRAY}[SKIP]{self.RESET}  {msg}")

    def dl(self, msg: str):
        print(f"{self._ts()} {self.CYAN}[ DL ]{self.RESET}  {msg}")


# ═══════════════════════════════════════════════════════════════
#  URL UTILS
# ═══════════════════════════════════════════════════════════════
def normalizar_url(url: str, base: str = "") -> str | None:
    """Convierte URLs relativas en absolutas y limpia parámetros."""
    if not url or url.startswith(("data:", "javascript:", "#", "mailto:")):
        return None
    if url.startswith("//"):
        url = "https:" + url
    if not url.startswith("http") and base:
        url = urljoin(base, url)
    if not url.startswith("http"):
        return None
    # Eliminar fragmentos
    parsed = urlparse(url)
    return urlunparse(parsed._replace(fragment=""))


def dominio_de(url: str) -> str:
    """Extrae el dominio limpio de una URL."""
    parsed = urlparse(url)
    dominio = parsed.netloc.lower()
    return re.sub(r"^www\.", "", dominio)


def limpiar_nombre(texto: str) -> str:
    """Limpia un string para usarlo como nombre de archivo."""
    texto = re.sub(r'[\\/:*?"<>|]', "_", texto)
    texto = re.sub(r'\s+', " ", texto).strip()
    return texto[:200]  # max 200 caracteres


def nombre_desde_url(url: str) -> str:
    """Obtiene nombre de archivo desde URL."""
    path = urlparse(url).path
    nombre = os.path.basename(path)
    if not nombre or "." not in nombre:
        nombre = "recurso_" + str(hash(url) % 100000)
    return limpiar_nombre(nombre)


def formatear_bytes(n: int) -> str:
    """Formatea bytes en forma legible."""
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024: return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"
