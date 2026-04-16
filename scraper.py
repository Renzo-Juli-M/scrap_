#!/usr/bin/env python3
# ═══════════════════════════════════════════════════════════════
#  scraper.py — Orquestador CLI del Universal Web Scraper v3.0
#  Uso: python scraper.py [--selenium] [--headless] [--delay N]
#       python scraper.py --url https://... --max-paginas 10
# ═══════════════════════════════════════════════════════════════

import argparse
import os
import sys
import json

from sondeo     import Sondeador
from menu       import mostrar_inventario, menu_seleccion
from downloader import Descargador
from utils      import Logger

# ── Archivo de inventario persistente ─────────────────────────
INVENTARIO_FILE = "inventario_scraper.json"

# ── Tipos de recursos soportados ──────────────────────────────
TIPOS_SOPORTADOS = {
    "imagenes" : ["jpg", "jpeg", "png", "webp", "gif", "svg", "bmp", "ico"],
    "pdf"      : ["pdf"],
    "excel"    : ["xlsx", "xls", "csv", "ods"],
    "zip"      : ["zip", "rar", "7z", "tar", "gz", "bz2"],
    "word"     : ["doc", "docx", "odt", "rtf"],
    "audio"    : ["mp3", "wav", "ogg", "flac"],
    "video"    : ["mp4", "avi", "mkv", "mov", "webm"],
    "otros"    : [],   # cualquier extensión no clasificada
}


def parse_args():
    p = argparse.ArgumentParser(
        description="🕷️  Universal Web Scraper v3.0 — con sondeo mejorado y descarga de documentos",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ejemplos:
  python scraper.py
  python scraper.py --url https://datos.gob.pe/dataset
  python scraper.py --selenium
  python scraper.py --selenium --headless
  python scraper.py --delay 3 --retries 5
  python scraper.py --re-sondear
  python scraper.py --max-paginas 20
        """
    )
    p.add_argument("--url",
        help="URL a scrapear (si no se indica, la pregunta en consola)")
    p.add_argument("--selenium", action="store_true",
        help="Usar Selenium para páginas con JavaScript")
    p.add_argument("--headless", action="store_true",
        help="Ejecutar Chrome en modo invisible (requiere --selenium)")
    p.add_argument("--delay", type=float, default=1.5,
        help="Delay base en segundos entre requests (default: 1.5)")
    p.add_argument("--retries", type=int, default=3,
        help="Reintentos por archivo fallido (default: 3)")
    p.add_argument("--output", default="descargas",
        help="Carpeta raíz de descargas (default: ./descargas)")
    p.add_argument("--re-sondear", action="store_true",
        help="Forzar nuevo sondeo aunque exista inventario guardado")
    p.add_argument("--max-paginas", type=int, default=50,
        help="Máximo de sub-páginas a escanear en el sondeo (default: 50)")
    return p.parse_args()


def pedir_url() -> str:
    """Pide la URL al usuario de forma interactiva."""
    print("\n" + "═"*60)
    print("  🕷️  UNIVERSAL WEB SCRAPER v3.0")
    print("═"*60)
    while True:
        url = input("\n  Introduce la URL a scrapear\n  → ").strip()
        if url.startswith("http"):
            return url
        if url:
            url = "https://" + url
            print(f"  [i] Usando: {url}")
            return url
        print("  [!] URL inválida. Ejemplo: https://ejemplo.com")


def cargar_o_sondear(url: str, args, log: Logger) -> dict:
    """
    Carga inventario existente o realiza sondeo.
    Misma lógica que el scraper SENAMHI con inventario JSON.
    """
    inv_file = INVENTARIO_FILE

    if not args.re_sondear and os.path.exists(inv_file):
        print(f"\n[i] Inventario guardado encontrado: '{inv_file}'")
        resp = input("    ¿Usar inventario existente? [S/n]: ").strip().lower()
        if resp in ("", "s", "si", "sí", "y", "yes"):
            with open(inv_file, "r", encoding="utf-8") as f:
                inventario = json.load(f)
            total = sum(len(v) for v in inventario["recursos"].values())
            log.ok(f"Inventario cargado — {total} recursos detectados.")
            return inventario

    # ── Sondeo nuevo ──────────────────────────────────────────
    print("\n[i] Iniciando sondeo (sin descargar nada)...\n")
    # Pasar max_paginas al sondeador
    args.max_paginas = getattr(args, 'max_paginas', 50)
    sondeador = Sondeador(url, args, TIPOS_SOPORTADOS)
    inventario = sondeador.sondear()

    with open(inv_file, "w", encoding="utf-8") as f:
        json.dump(inventario, f, ensure_ascii=False, indent=2)
    log.ok(f"Inventario guardado en '{inv_file}'")
    return inventario


def main():
    args = parse_args()
    log  = Logger()

    try:
        # ── 1. Obtener URL ─────────────────────────────────────
        url = args.url or pedir_url()

        # ── 2. Cargar o construir inventario ───────────────────
        inventario = cargar_o_sondear(url, args, log)

        # ── 3. Mostrar inventario e interactuar ────────────────
        mostrar_inventario(inventario)
        seleccion = menu_seleccion(inventario)

        if not seleccion:
            log.warn("Sin selección. Saliendo.")
            return

        # ── 4. Confirmar ───────────────────────────────────────
        print("\n  Resumen de lo que se va a descargar:")
        total_sel = 0
        for tipo, archivos in seleccion.items():
            print(f"    • {tipo:<12} → {len(archivos)} archivos")
            total_sel += len(archivos)
        print(f"    {'─'*30}")
        print(f"    Total          → {total_sel} archivos")

        conf = input("\n¿Confirmar descarga? [S/n]: ").strip().lower()
        if conf not in ("", "s", "si", "sí", "y", "yes"):
            log.warn("Descarga cancelada.")
            return

        # ── 5. Descargar ───────────────────────────────────────
        descargador = Descargador(url, args, log)
        descargador.descargar_seleccion(seleccion)

        log.ok("¡Descarga completada!")

    except KeyboardInterrupt:
        print("\n\n[!] Proceso interrumpido por el usuario.")
    except Exception as e:
        print(f"\n[✗] Error fatal: {e}")
        raise


if __name__ == "__main__":
    main()