#!/usr/bin/env python3
# ═══════════════════════════════════════════════════════════════
#  downloader.py — Descargador MEJORADO
#
#  MEJORAS vs versión original:
#  - Usa stream=True para archivos grandes (PDFs, ZIPs, Excel)
#  - Usa headers de descarga (Accept: application/octet-stream)
#  - Sigue redirecciones (necesario en servidores gov peruanos)
#  - Detecta nombre real desde Content-Disposition
#  - Verifica que el archivo descargado no sea HTML de error
#  - Anti-duplicados por hash MD5
# ═══════════════════════════════════════════════════════════════

import os
import time
import hashlib
import json
import random
import re
from urllib.parse import urlparse, unquote
from pathlib import Path

from antibot import AntibotSession
from utils   import Logger, limpiar_nombre_archivo, formato_bytes

# Archivo con hashes MD5 de archivos ya descargados
HASHES_FILE = "hashes_descargados.json"

# Tamaño mínimo para considerar que un archivo se descargó bien
# (evita guardar páginas de error disfrazadas de archivo)
TAMANO_MINIMO_BYTES = 512


class Descargador:

    def __init__(self, url_base: str, args, log: Logger):
        self.url_base = url_base
        self.args     = args
        self.log      = log
        self.session  = AntibotSession(delay=args.delay)
        self.dominio  = urlparse(url_base).netloc
        self.base_dir = Path(args.output) / self.dominio
        self.hashes   = self._cargar_hashes()

        # Contadores para resumen final
        self.c_ok      = 0
        self.c_omitido = 0
        self.c_error   = 0

    # ── Persistencia de hashes MD5 ─────────────────────────────
    def _cargar_hashes(self) -> set:
        if os.path.exists(HASHES_FILE):
            with open(HASHES_FILE, "r") as f:
                return set(json.load(f))
        return set()

    def _guardar_hashes(self):
        with open(HASHES_FILE, "w") as f:
            json.dump(list(self.hashes), f)

    def _md5(self, data: bytes) -> str:
        return hashlib.md5(data).hexdigest()

    # ── Carpeta destino por tipo ────────────────────────────────
    def _carpeta(self, tipo: str) -> Path:
        carpeta_nombre = {
            "imagenes": "imagenes",
            "pdf"     : "documentos/pdf",
            "excel"   : "documentos/excel",
            "zip"     : "archivos/comprimidos",
            "word"    : "documentos/word",
            "audio"   : "media/audio",
            "video"   : "media/video",
            "otros"   : "otros",
        }.get(tipo, tipo)
        ruta = self.base_dir / carpeta_nombre
        ruta.mkdir(parents=True, exist_ok=True)
        return ruta

    # ── Obtener nombre real del archivo ─────────────────────────
    def _nombre_desde_headers(self, headers: dict, url: str, tipo: str) -> str:
        """
        Intenta obtener el nombre real del archivo desde:
        1. Content-Disposition: attachment; filename="..."
        2. URL (último segmento del path)
        3. Genera uno con extensión apropiada
        """
        # 1. Content-Disposition
        cd = headers.get("Content-Disposition", "")
        if cd:
            # filename*=UTF-8''nombre (RFC 5987)
            m = re.search(r"filename\*=UTF-8''([^\s;]+)", cd, re.IGNORECASE)
            if m:
                return unquote(m.group(1))
            # filename="nombre" o filename=nombre
            m = re.search(r'filename=["\']?([^"\';\r\n]+)', cd, re.IGNORECASE)
            if m:
                return unquote(m.group(1).strip())

        # 2. URL
        path = urlparse(url).path
        nombre = unquote(path.split("/")[-1].split("?")[0])
        if nombre and "." in nombre:
            return nombre

        # 3. Generar nombre con extensión según tipo
        ext_por_tipo = {
            "pdf": "pdf", "excel": "xlsx", "word": "docx",
            "zip": "zip", "audio": "mp3", "video": "mp4",
            "imagenes": "jpg", "otros": "bin",
        }
        ext = ext_por_tipo.get(tipo, "bin")
        return f"archivo_{abs(hash(url)) % 100000}.{ext}"

    # ── Verificar que el contenido es el tipo esperado ──────────
    def _es_archivo_valido(self, data: bytes, tipo: str) -> bool:
        """
        Verifica que los primeros bytes correspondan al tipo esperado.
        Evita guardar páginas HTML de error como si fueran archivos.
        """
        if len(data) < TAMANO_MINIMO_BYTES:
            return False

        inicio = data[:8]

        # HTML de error (empieza con <!DOCTYPE o <html)
        inicio_str = data[:200].lower()
        if b"<!doctype" in inicio_str or b"<html" in inicio_str:
            if tipo not in ("otros",):
                return False  # Es una página de error, no el archivo

        # Firmas mágicas de formatos comunes
        firmas = {
            b"%PDF"             : ["pdf"],
            b"PK\x03\x04"       : ["excel", "word", "zip", "otros"],  # ZIP/XLSX/DOCX
            b"\xD0\xCF\x11\xE0" : ["excel", "word", "otros"],          # OLE (xls, doc)
            b"ID3"              : ["audio"],
            b"\xFF\xFB"         : ["audio"],
            b"\x1A\x45\xDF\xA3" : ["video"],  # MKV/WebM
            b"\x00\x00\x00\x18" : ["video"],  # MP4
        }

        for firma, tipos_ok in firmas.items():
            if inicio.startswith(firma):
                return tipo in tipos_ok or tipo == "otros"

        # Si no hay firma conocida, aceptar si tiene tamaño razonable
        return True

    # ── Descarga de un archivo individual ──────────────────────
    def _descargar_uno(self, item: dict, tipo: str) -> bool:
        url = item["url"]

        # Determinar si es imagen o documento para ajustar headers
        es_imagen = tipo == "imagenes"

        for intento in range(self.args.retries):
            try:
                resp = self.session.get(
                    url,
                    stream=True,
                    para_descarga=not es_imagen
                )
                resp.raise_for_status()

                # Leer contenido completo (con stream=True para archivos grandes)
                data = b""
                for chunk in resp.iter_content(chunk_size=8192):
                    if chunk:
                        data += chunk

                if not data:
                    self.log.warn(f"Respuesta vacía: {url}")
                    continue

                # Verificar que el contenido es válido
                if not self._es_archivo_valido(data, tipo):
                    self.log.warn(f"Contenido inválido (¿página de error?): {url[:80]}")
                    self.c_error += 1
                    return False

                # Anti-duplicado por MD5
                md5 = self._md5(data)
                if md5 in self.hashes:
                    self.log.skip(f"{item['nombre']}  (duplicado, omitido)")
                    self.c_omitido += 1
                    return False

                # Obtener nombre real del archivo
                nombre = self._nombre_desde_headers(
                    dict(resp.headers), url, tipo
                )
                nombre = limpiar_nombre_archivo(nombre)
                dest   = self._carpeta(tipo) / nombre

                # Evitar sobreescribir con nombre numerado
                if dest.exists():
                    stem = dest.stem
                    sufx = dest.suffix
                    dest = dest.parent / f"{stem}_{abs(hash(url)) % 9999}{sufx}"

                # Guardar archivo
                with open(dest, "wb") as f:
                    f.write(data)

                self.hashes.add(md5)
                self._guardar_hashes()

                tam = formato_bytes(len(data))
                self.log.ok(f"{nombre:<45} {tam}")
                self.c_ok += 1
                return True

            except Exception as e:
                espera = (2 ** intento) + random.uniform(0, 1)
                self.log.warn(f"Intento {intento+1}/{self.args.retries} fallido: {e}")
                if intento < self.args.retries - 1:
                    time.sleep(espera)

        self.log.error(f"{item['nombre']}  (fallido tras {self.args.retries} intentos)")
        self.c_error += 1
        return False

    # ── Descargar toda la selección ─────────────────────────────
    def descargar_seleccion(self, seleccion: dict):
        """
        seleccion: { tipo: [lista_items] }
        Descarga todos los recursos seleccionados con logs y resumen.
        """
        total = sum(len(v) for v in seleccion.values())
        print(f"\n{'═'*60}")
        print(f"  DESCARGANDO {total} archivos → {self.base_dir}")
        print(f"{'═'*60}\n")

        n = 0
        for tipo, items in seleccion.items():
            if not items:
                continue
            print(f"\n── {tipo.upper()} ({len(items)} archivos) ──")
            for item in items:
                n += 1
                print(f"  [{n:>3}/{total}] ", end="")
                self._descargar_uno(item, tipo)

        # ── Resumen final ────────────────────────────────────────
        print(f"\n{'═'*60}")
        print(f"  RESUMEN FINAL")
        print(f"  ✔ Descargados  : {self.c_ok}")
        print(f"  - Omitidos     : {self.c_omitido}  (duplicados)")
        print(f"  ✗ Errores      : {self.c_error}")
        print(f"  Carpeta        : {self.base_dir}")
        print(f"{'═'*60}")