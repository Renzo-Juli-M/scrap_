#!/usr/bin/env python3
# =============================================================
#  scraper.py — Universal Web Scraper v2.0
#  Autor: generado para proyecto modular
#  Uso:   python scraper.py [URL] [opciones]
# =============================================================

import os
import sys
import argparse
import json
import time
import random

import requests
from bs4 import BeautifulSoup
from urllib.parse import urlparse, urljoin

# Módulos propios
from utils import Logger, limpiar_nombre, normalizar_url, dominio_de
from downloader import FileDownloader
from antibot import AntiBotManager

# ─── Extensiones soportadas ───────────────────────────────────
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".svg", ".bmp"}
FILE_EXTS  = {".pdf", ".csv", ".xlsx", ".xls", ".zip",
               ".rar", ".docx", ".doc", ".pptx", ".txt", ".json"}


# ═══════════════════════════════════════════════════════════════
#  CLASE PRINCIPAL
# ═══════════════════════════════════════════════════════════════
class UniversalScraper:
    """Orquesta el scraping estático o dinámico y la descarga de recursos."""

    def __init__(self, args):
        self.args       = args
        self.log        = Logger()
        self.antibot    = AntiBotManager(delay_base=args.delay)
        self.session    = self.antibot.crear_sesion()
        self.downloader = FileDownloader(
            output_dir=args.output,
            log=self.log,
            session=self.session
        )
        self.driver     = None   # Selenium, solo si --selenium
        self.inventario = {}      # {dominio: {images:[], files:[]}}

        # Extensiones permitidas según flags
        self.allowed_exts = set()
        if args.types:
            self.allowed_exts = {"."+e.strip(".").lower() for e in args.types.split(",")}
        else:
            if not args.no_images: self.allowed_exts |= IMAGE_EXTS
            if not args.no_files:  self.allowed_exts |= FILE_EXTS

    # ── Selenium setup ─────────────────────────────────────────
    def _init_selenium(self):
        import undetected_chromedriver as uc
        from selenium.webdriver.support.ui import WebDriverWait

        opts = uc.ChromeOptions()
        if self.args.headless:
            opts.add_argument("--headless=new")
        opts.add_argument("--no-sandbox")
        opts.add_argument("--disable-dev-shm-usage")
        opts.add_argument("--window-size=1280,900")

        # Configurar carpeta temporal de descarga
        self.temp_dl = os.path.abspath("temp_downloads")
        os.makedirs(self.temp_dl, exist_ok=True)
        opts.add_experimental_option("prefs", {
            "download.default_directory": self.temp_dl,
            "download.prompt_for_download": False,
            "safebrowsing.enabled": True,
        })

        self.log.info("Iniciando Chrome/Selenium...")
        self.driver = uc.Chrome(options=opts)
        self.driver.execute_cdp_cmd("Browser.setDownloadBehavior", {
            "behavior": "allow",
            "downloadPath": self.temp_dl,
            "eventsEnabled": True
        })
        self.wait = WebDriverWait(self.driver, self.args.timeout)
        self.log.ok("Selenium listo.")

    # ── Obtener HTML ───────────────────────────────────────────
    def obtener_html(self, url: str) -> str | None:
        if self.args.selenium:
            return self._html_selenium(url)
        return self._html_requests(url)

    def _html_requests(self, url: str) -> str | None:
        headers = self.antibot.headers_aleatorios()
        for intento in range(self.args.retries):
            try:
                self.antibot.esperar()
                resp = self.session.get(
                    url, headers=headers,
                    timeout=self.args.timeout, allow_redirects=True
                )
                resp.raise_for_status()
                self.log.ok(f"HTTP {resp.status_code} — {url}")
                return resp.text
            except requests.RequestException as e:
                self.log.warn(f"Intento {intento+1}/{self.args.retries} fallido: {e}")
                if intento < self.args.retries - 1:
                    time.sleep(2 ** intento)  # backoff exponencial
        self.log.error(f"No se pudo obtener {url} tras {self.args.retries} intentos.")
        return None

    def _html_selenium(self, url: str) -> str | None:
        from selenium.webdriver.support import expected_conditions as EC
        from selenium.webdriver.common.by import By
        from selenium.common.exceptions import TimeoutException
        try:
            self.antibot.esperar()
            self.driver.get(url)
            # Esperar a que el body cargue
            self.wait.until(EC.presence_of_element_located((By.TAG_NAME, "body")))
            # Verificar CAPTCHA
            if self._detectar_captcha():
                self._manejar_captcha()
            time.sleep(random.uniform(1.5, 3.0))  # espera JS
            self.log.ok(f"Página cargada con Selenium — {url}")
            return self.driver.page_source
        except TimeoutException:
            self.log.error(f"Timeout en Selenium: {url}")
            return None
        except Exception as e:
            self.log.error(f"Error Selenium: {e}")
            return None

    # ── CAPTCHA ────────────────────────────────────────────────
    def _detectar_captcha(self) -> bool:
        indicadores = [
            "captcha", "recaptcha", "hcaptcha",
            "cf-turnstile", "challenge-form", "robot"
        ]
        src = self.driver.page_source.lower()
        return any(ind in src for ind in indicadores)

    def _manejar_captcha(self):
        self.log.warn("⚠  CAPTCHA detectado. Resuélvelo manualmente en el navegador.")
        self.log.warn("   Presiona [ENTER] aquí cuando hayas completado el CAPTCHA...")
        input()
        self.log.ok("Continuando tras resolución manual del CAPTCHA.")

    # ── Detectar recursos en el HTML ───────────────────────────
    def detectar_recursos(self, html: str, base_url: str) -> dict:
        soup = BeautifulSoup(html, "lxml")
        imagenes, archivos = [], []

        # Selectores para encontrar URLs
        candidatos = []

        # <img src="">
        for tag in soup.find_all("img"):
            for attr in ("src", "data-src", "data-lazy", "srcset"):
                if tag.get(attr):
                    # srcset puede tener múltiples URLs
                    for part in tag[attr].split(","):
                        candidatos.append(part.strip().split()[0])

        # <a href=""> para archivos descargables
        for tag in soup.find_all("a", href=True):
            candidatos.append(tag["href"])

        # <source src="">, <video>, <audio>
        for tag in soup.find_all(["source", "video", "audio"]):
            if tag.get("src"): candidatos.append(tag["src"])

        # Procesar candidatos
        for raw_url in candidatos:
            url = normalizar_url(raw_url, base_url)
            if not url: continue
            ext = os.path.splitext(urlparse(url).path)[1].lower()
            if ext in IMAGE_EXTS and ext in self.allowed_exts:
                imagenes.append(url)
            elif ext in FILE_EXTS and ext in self.allowed_exts:
                archivos.append(url)

        # Deduplicar
        return {
            "images": list(dict.fromkeys(imagenes)),
            "files":  list(dict.fromkeys(archivos))
        }

    # ── Flujo principal ────────────────────────────────────────
    def run(self, url: str):
        url = normalizar_url(url) or url
        dominio = dominio_de(url)
        self.log.info(f"━━━ Iniciando scraping: {url}")
        self.log.info(f"    Dominio: {dominio}")
        self.log.info(f"    Motor:   {'Selenium' if self.args.selenium else 'requests+BS4'}")
        self.log.info(f"    Tipos:   {', '.join(sorted(self.allowed_exts)) or 'todos'}")

        if self.args.selenium:
            self._init_selenium()

        try:
            html = self.obtener_html(url)
            if not html:
                self.log.error("No se obtuvo HTML. Abortando.")
                return

            recursos = self.detectar_recursos(html, url)
            n_img = len(recursos["images"])
            n_fil = len(recursos["files"])
            self.log.info(f"Recursos detectados → {n_img} imágenes | {n_fil} archivos")

            # ── Descargar imágenes
            if recursos["images"]:
                self.log.info("── Descargando imágenes...")
                for img_url in recursos["images"]:
                    self.antibot.esperar(factor=0.3)
                    self.downloader.descargar(img_url, dominio, "images")

            # ── Descargar archivos
            if recursos["files"]:
                self.log.info("── Descargando archivos...")
                for f_url in recursos["files"]:
                    self.antibot.esperar(factor=0.5)
                    self.downloader.descargar(f_url, dominio, "files")

            # ── Guardar inventario
            self.inventario[dominio] = recursos
            self._guardar_inventario(dominio)

            self.log.ok(f"✓ Scraping completado: {dominio}")
            self.downloader.resumen()

        finally:
            self._cerrar()

    def _guardar_inventario(self, dominio: str):
        ruta = os.path.join(self.args.output, dominio, "inventario.json")
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        with open(ruta, "w", encoding="utf-8") as f:
            json.dump(self.inventario[dominio], f, ensure_ascii=False, indent=2)
        self.log.info(f"Inventario guardado en {ruta}")

    def _cerrar(self):
        if self.driver:
            self.log.info("Cerrando navegador...")
            try: self.driver.quit()
            except: pass


# ═══════════════════════════════════════════════════════════════
#  CLI
# ═══════════════════════════════════════════════════════════════
def parse_args():
    p = argparse.ArgumentParser(
        description="🕷️  Universal Web Scraper — descarga imágenes y archivos de cualquier web",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ejemplos:
  python scraper.py
  python scraper.py https://ejemplo.com
  python scraper.py https://ejemplo.com --selenium
  python scraper.py https://ejemplo.com --types pdf,xlsx --output ./reportes
  python scraper.py https://spa-app.com --selenium --headless --delay 3
        """
    )
    p.add_argument("url", nargs="?", help="URL a scrapear (opcional, se pide si se omite)")
    p.add_argument("--selenium",  action="store_true", help="Usar Selenium para JS dinámico")
    p.add_argument("--headless",  action="store_true", help="Chrome headless (solo con --selenium)")
    p.add_argument("--output",    default="./descargas", help="Carpeta de salida")
    p.add_argument("--delay",     type=float, default=1.5, help="Delay base entre requests (seg)")
    p.add_argument("--timeout",   type=int,   default=30,  help="Timeout HTTP/Selenium (seg)")
    p.add_argument("--retries",   type=int,   default=3,   help="Reintentos ante error de red")
    p.add_argument("--no-images", action="store_true", help="No descargar imágenes")
    p.add_argument("--no-files",  action="store_true", help="No descargar archivos")
    p.add_argument("--types",     default="", help="Extensiones: pdf,csv,xlsx,...")
    return p.parse_args()


def main():
    args = parse_args()

    # Pedir URL si no se pasó como argumento
    if not args.url:
        print("\n🕷️  Universal Web Scraper v2.0")
        print("─" * 40)
        args.url = input("  Introduce la URL a scrapear: ").strip()
        if not args.url:
            print("[!] URL vacía. Saliendo.")
            sys.exit(1)

    scraper = UniversalScraper(args)
    try:
        scraper.run(args.url)
    except KeyboardInterrupt:
        print("\n[!] Interrumpido por el usuario.")
        scraper._cerrar()
    except Exception as e:
        print(f"\n[!] Error fatal: {e}")
        scraper._cerrar()
        sys.exit(1)


if __name__ == "__main__":
    main()
