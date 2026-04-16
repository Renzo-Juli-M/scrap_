#!/usr/bin/env python3
# ═══════════════════════════════════════════════════════════════
#  antibot.py — Estrategias anti-bloqueo y anti-bot
# ═══════════════════════════════════════════════════════════════

import time
import random
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# ── Pool de User-Agents reales ─────────────────────────────────
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36 Edg/123.0.0.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4_1) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) Gecko/20100101 Firefox/125.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14.4; rv:125.0) Gecko/20100101 Firefox/125.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4_1) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4.1 Safari/605.1.15",
]

# ── Headers que simulan navegador real ─────────────────────────
HEADERS_BASE = {
    "Accept"         : "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection"     : "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest" : "document",
    "Sec-Fetch-Mode" : "navigate",
    "Sec-Fetch-Site" : "none",
    "Cache-Control"  : "max-age=0",
}

# ── Headers para descarga de archivos (no imágenes) ────────────
HEADERS_DESCARGA = {
    "Accept"         : "application/octet-stream,application/pdf,application/msword,"
                       "application/vnd.openxmlformats-officedocument.*,"
                       "application/vnd.ms-excel,text/csv,*/*;q=0.8",
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection"     : "keep-alive",
}

# ── Palabras clave que indican CAPTCHA ─────────────────────────
CAPTCHA_SIGNALS = [
    "captcha", "recaptcha", "hcaptcha",
    "robot", "bot detection", "cloudflare",
    "access denied", "forbidden", "please verify",
]


class AntibotSession:
    """
    Session de requests con:
    - Rotación de User-Agent
    - Headers realistas (distintos para navegación vs descarga)
    - Delays aleatorios con ruido humano
    - Retry automático con backoff exponencial
    - Detección de CAPTCHA
    - Soporte para seguimiento de redirecciones (necesario para PDFs/docs en servidores gov)
    """

    def __init__(self, delay: float = 1.5):
        self.delay   = delay
        self.session = self._crear_session()
        self._ua_idx = 0

    def _crear_session(self) -> requests.Session:
        s = requests.Session()
        retry = Retry(
            total=3, backoff_factor=1.5,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET", "HEAD"]
        )
        s.mount("https://", HTTPAdapter(max_retries=retry))
        s.mount("http://",  HTTPAdapter(max_retries=retry))
        return s

    def _rotar_ua(self) -> str:
        """Rota User-Agent en orden para evitar patrones."""
        ua = USER_AGENTS[self._ua_idx % len(USER_AGENTS)]
        self._ua_idx += 1
        return ua

    def _delay_humano(self):
        """Delay con variación aleatoria para simular comportamiento humano."""
        base  = self.delay
        ruido = random.uniform(-0.3, 0.8)
        pausa = max(0.5, base + ruido)
        time.sleep(pausa)

    def _detectar_captcha(self, resp: requests.Response) -> bool:
        """Detecta si la respuesta contiene señales de CAPTCHA."""
        try:
            text_lower = resp.text[:3000].lower()
            return any(s in text_lower for s in CAPTCHA_SIGNALS)
        except Exception:
            return False

    def get(self, url: str, stream: bool = False, para_descarga: bool = False, **kwargs) -> requests.Response:
        """
        GET con anti-bot integrado.
        - para_descarga=True usa headers optimizados para archivos binarios
        - stream=True para descargar archivos grandes sin cargar todo en memoria
        - Si detecta CAPTCHA, cambia automáticamente a Selenium para resolverlo
        """
        self._delay_humano()
        headers_base = HEADERS_DESCARGA if para_descarga else HEADERS_BASE
        headers = {**headers_base, "User-Agent": self._rotar_ua()}
        resp = self.session.get(url, headers=headers, timeout=60,
                                stream=stream, allow_redirects=True, **kwargs)

        if not para_descarga and self._detectar_captcha(resp):
            print("\n  ⚠️  CAPTCHA detectado. Cambiando a Selenium para resolverlo automáticamente...")
            html_post_captcha = self._resolver_captcha_selenium(url)
            if html_post_captcha:
                # Devolver respuesta simulada con el HTML obtenido por Selenium
                resp._content = html_post_captcha.encode("utf-8")
                resp.status_code = 200
                return resp
            # Si Selenium también falla, pedir al usuario
            print("  ⚠️  Selenium no pudo resolverlo. Resuélvelo manualmente.")
            input("     → Presiona ENTER cuando hayas completado el CAPTCHA: ")
            resp = self.session.get(url, headers=headers, timeout=60,
                                    stream=stream, allow_redirects=True, **kwargs)

        return resp

    def _resolver_captcha_selenium(self, url: str) -> str:
        """
        Abre Chrome visible con undetected_chromedriver para pasar el CAPTCHA
        automáticamente. Espera hasta 60 segundos a que desaparezca el bloqueo.
        Retorna el HTML de la página ya desbloqueada, o '' si falla.
        """
        try:
            import undetected_chromedriver as uc
            print("  [Selenium] Abriendo navegador para evadir CAPTCHA...")
            opts = uc.ChromeOptions()
            # NO headless: necesitamos ventana visible para que el CAPTCHA funcione
            driver = uc.Chrome(options=opts)
            driver.get(url)

            print("  [Selenium] Esperando que el CAPTCHA se resuelva (máx. 60s)...")
            # Esperar hasta que desaparezca la señal de CAPTCHA
            for _ in range(60):
                time.sleep(1)
                page = driver.page_source.lower()
                if not any(s in page for s in CAPTCHA_SIGNALS):
                    print("  [Selenium] ✓ CAPTCHA superado.")
                    self.scroll_humano(driver)
                    html = driver.page_source
                    # Transferir cookies a la sesión requests para peticiones futuras
                    for cookie in driver.get_cookies():
                        self.session.cookies.set(cookie["name"], cookie["value"])
                    driver.quit()
                    return html

            # Tiempo agotado — devolver lo que haya
            html = driver.page_source
            driver.quit()
            return html

        except Exception as e:
            print(f"  [Selenium] Error: {e}")
            return ""

    def head(self, url: str, **kwargs) -> requests.Response:
        """HEAD request para verificar Content-Type sin descargar el cuerpo."""
        try:
            headers = {**HEADERS_BASE, "User-Agent": self._rotar_ua()}
            return self.session.head(url, headers=headers, timeout=15,
                                     allow_redirects=True, **kwargs)
        except Exception:
            return None

    def scroll_humano(self, driver):
        """Scrollea la página simulando lectura humana (para Selenium)."""
        altura = driver.execute_script("return document.body.scrollHeight")
        pasos  = random.randint(4, 8)
        for i in range(pasos):
            pos = (altura / pasos) * (i + 1)
            driver.execute_script(f"window.scrollTo(0, {pos});")
            time.sleep(random.uniform(0.4, 1.2))
        driver.execute_script("window.scrollTo(0, 0);")
        time.sleep(0.5)