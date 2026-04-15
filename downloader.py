# =============================================================
#  downloader.py — Descarga de archivos con anti-duplicados
# =============================================================

import os
import hashlib
import json
import requests
from urllib.parse import urlparse

from utils import nombre_desde_url, formatear_bytes


# ═══════════════════════════════════════════════════════════════
#  FILE DOWNLOADER
# ═══════════════════════════════════════════════════════════════
class FileDownloader:
    """Gestiona la descarga de archivos evitando duplicados."""

    def __init__(self, output_dir: str, log, session: requests.Session):
        self.output_dir  = output_dir
        self.log         = log
        self.session     = session
        self._hashes     = set()   # hashes MD5 de archivos ya descargados
        self._descargados = 0
        self._omitidos    = 0
        self._errores     = 0
        self._bytes       = 0

    # ── Hash MD5 del contenido ────────────────────────────────
    def _md5(self, data: bytes) -> str:
        return hashlib.md5(data).hexdigest()

    # ── Carpeta de destino ────────────────────────────────────
    def _carpeta(self, dominio: str, tipo: str) -> str:
        ruta = os.path.join(self.output_dir, dominio, tipo)
        os.makedirs(ruta, exist_ok=True)
        return ruta

    # ── Descarga individual ───────────────────────────────────
    def descargar(self, url: str, dominio: str, tipo: str) -> bool:
        """Descarga un archivo. Retorna True si fue exitoso."""
        try:
            resp = self.session.get(url, timeout=20, stream=True)
            resp.raise_for_status()
            contenido = resp.content

            # ── Verificar duplicado por hash ──
            h = self._md5(contenido)
            if h in self._hashes:
                self.log.skip(f"Duplicado (MD5) omitido: {url.split('/')[-1]}")
                self._omitidos += 1
                return False
            self._hashes.add(h)

            # ── Nombre del archivo ──
            nombre = nombre_desde_url(url)
            carpeta = self._carpeta(dominio, tipo)
            destino = os.path.join(carpeta, nombre)

            # Evitar sobreescribir con sufijo numérico
            if os.path.exists(destino):
                base, ext = os.path.splitext(nombre)
                i = 1
                while os.path.exists(destino):
                    destino = os.path.join(carpeta, f"{base}_{i}{ext}")
                    i += 1

            # ── Escribir archivo ──
            with open(destino, "wb") as f:
                f.write(contenido)

            tam = len(contenido)
            self._bytes       += tam
            self._descargados += 1
            self.log.dl(f"✓ {nombre}  ({formatear_bytes(tam)})")
            return True

        except requests.HTTPError as e:
            self.log.error(f"HTTP error {e.response.status_code}: {url}")
        except requests.ConnectionError:
            self.log.error(f"Sin conexión: {url}")
        except requests.Timeout:
            self.log.error(f"Timeout: {url}")
        except Exception as e:
            self.log.error(f"Error inesperado: {e} — {url}")

        self._errores += 1
        return False

    # ── Cargar hashes de sesiones previas ─────────────────────
    def cargar_hashes_previos(self, dominio: str):
        """Lee el inventario.json previo para no re-descargar."""
        ruta = os.path.join(self.output_dir, dominio, "inventario.json")
        if not os.path.exists(ruta): return
        try:
            with open(ruta, encoding="utf-8") as f:
                data = json.load(f)
            hashes_prev = data.get("hashes", [])
            self._hashes.update(hashes_prev)
            self.log.info(f"Inventario previo cargado: {len(hashes_prev)} archivos conocidos.")
        except:
            pass

    # ── Resumen final ─────────────────────────────────────────
    def resumen(self):
        sep = "─" * 50
        print(f"\n{sep}")
        print(f"  📊 RESUMEN DE DESCARGA")
        print(f"{sep}")
        print(f"  ✅ Descargados : {self._descargados}")
        print(f"  ⏭  Omitidos   : {self._omitidos} (duplicados)")
        print(f"  ❌ Errores     : {self._errores}")
        print(f"  💾 Total       : {formatear_bytes(self._bytes)}")
        print(f"{sep}\n")
