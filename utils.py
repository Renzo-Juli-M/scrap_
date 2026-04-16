#!/usr/bin/env python3
# ═══════════════════════════════════════════════════════════════
#  utils.py — Utilidades: Logger, URLs, nombres de archivo
# ═══════════════════════════════════════════════════════════════

import re
import os
from urllib.parse import urljoin, urlparse, unquote

# ── Códigos ANSI de color ──────────────────────────────────────
GREEN  = "\033[92m"
YELLOW = "\033[93m"
RED    = "\033[91m"
BLUE   = "\033[94m"
CYAN   = "\033[96m"
GRAY   = "\033[90m"
RESET  = "\033[0m"
BOLD   = "\033[1m"


class Logger:
    """Logger simple con colores ANSI para la consola."""

    def ok(self, msg: str):
        print(f"{GREEN}  [✓] {msg}{RESET}")

    def warn(self, msg: str):
        print(f"{YELLOW}  [!] {msg}{RESET}")

    def error(self, msg: str):
        print(f"{RED}  [✗] {msg}{RESET}")

    def info(self, msg: str):
        print(f"{BLUE}  [i] {msg}{RESET}")

    def skip(self, msg: str):
        print(f"{GRAY}  [-] {msg}{RESET}")

    def section(self, titulo: str):
        print(f"\n{BOLD}{CYAN}{'═'*55}{RESET}")
        print(f"{BOLD}{CYAN}  {titulo}{RESET}")
        print(f"{BOLD}{CYAN}{'═'*55}{RESET}")


def normalizar_url(url: str, base: str) -> str:
    """
    Convierte URL relativa en absoluta y normaliza.
    Nunca lanza excepciones; devuelve '' si la URL no es válida.
    """
    try:
        if not url or not isinstance(url, str):
            return ""
        url = url.strip()
        if not url:
            return ""
        if url.startswith(("data:", "javascript:", "mailto:", "tel:", "#")):
            return ""
        full = urljoin(base, url)
        parsed = urlparse(full)
        if parsed.scheme not in ("http", "https"):
            return ""
        return parsed._replace(fragment="").geturl()
    except Exception:
        return ""


def ext_de_url(url: str) -> str:
    """
    Extrae la extensión de una URL (sin punto, en minúsculas).
    Nunca lanza excepciones; devuelve '' si no hay extensión.
    """
    try:
        if not url or not isinstance(url, str):
            return ""
        ruta = urlparse(url).path
        nombre = ruta.split("/")[-1].split("?")[0]
        if "." in nombre:
            ext = nombre.rsplit(".", 1)[-1].lower()
            return ext if len(ext) <= 10 else ""
        return ""
    except Exception:
        return ""


def limpiar_nombre_archivo(nombre: str) -> str:
    """
    Limpia un nombre de archivo eliminando caracteres inválidos.
    """
    nombre = unquote(nombre)
    nombre = re.sub(r'[\\/:*?"<>|]', "_", nombre)
    nombre = " ".join(nombre.split())
    return nombre[:200] if nombre else "sin_nombre"


def dominio_de_url(url: str) -> str:
    """Extrae el dominio limpio de una URL."""
    return urlparse(url).netloc.replace("www.", "")


def crear_carpetas(*rutas: str):
    """Crea múltiples carpetas si no existen."""
    for ruta in rutas:
        os.makedirs(ruta, exist_ok=True)


def formato_bytes(n: int) -> str:
    """Convierte bytes a string legible (KB, MB, GB)."""
    if n < 1024:
        return f"{n} B"
    elif n < 1024**2:
        return f"{n/1024:.1f} KB"
    elif n < 1024**3:
        return f"{n/1024**2:.2f} MB"
    return f"{n/1024**3:.2f} GB"