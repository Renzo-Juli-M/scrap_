# =============================================================
#  antibot.py — Estrategias anti-bot y anti-bloqueo
# =============================================================

import time
import random
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# Intentamos usar fake-useragent; si no está, usamos lista interna
try:
    from fake_useragent import UserAgent
    _UA = UserAgent()
    def _get_ua(): return _UA.random
except:
    _AGENTS = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) Gecko/20100101 Firefox/125.0",
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4_1) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4.1 Safari/605.1.15",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 Edg/124.0.0.0",
    ]
    def _get_ua(): return random.choice(_AGENTS)


# ═══════════════════════════════════════════════════════════════
#  ANTI-BOT MANAGER
# ═══════════════════════════════════════════════════════════════
class AntiBotManager:
    """Gestiona User-Agents, delays, sesiones y headers para evitar bloqueos."""

    def __init__(self, delay_base: float = 1.5):
        self.delay_base = delay_base
        self._ultimo_request = 0.0

    # ── User-Agent aleatorio ──────────────────────────────────
    def user_agent(self) -> str:
        return _get_ua()

    # ── Headers realistas ─────────────────────────────────────
    def headers_aleatorios(self, referer: str = "") -> dict:
        ua = self.user_agent()
        h = {
            "User-Agent":      ua,
            "Accept":           "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language":  "es-ES,es;q=0.9,en;q=0.8",
            "Accept-Encoding":  "gzip, deflate, br",
            "Connection":       "keep-alive",
            "Upgrade-Insecure-Requests": "1",
            "DNT":              "1",
            "Sec-Fetch-Dest":   "document",
            "Sec-Fetch-Mode":   "navigate",
            "Sec-Fetch-Site":   "none",
            "Sec-Fetch-User":   "?1",
        }
        if referer:
            h["Referer"] = referer
        return h

    # ── Delay inteligente ─────────────────────────────────────
    def esperar(self, factor: float = 1.0):
        """Espera adaptativa para no hacer requests agresivos."""
        ahora = time.time()
        transcurrido = ahora - self._ultimo_request

        # Jitter aleatorio entre 0.5x y 1.5x el delay base
        delay_necesario = self.delay_base * factor * random.uniform(0.5, 1.5)

        if transcurrido < delay_necesario:
            time.sleep(delay_necesario - transcurrido)

        self._ultimo_request = time.time()

    # ── Sesión con retry automático ───────────────────────────
    def crear_sesion(self) -> requests.Session:
        """Crea sesión con retry, cookies y headers base."""
        session = requests.Session()

        # Estrategia de retry con backoff
        retry = Retry(
            total=3,
            backoff_factor=0.8,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["HEAD", "GET", "OPTIONS"]
        )
        adapter = HTTPAdapter(max_retries=retry)
        session.mount("https://", adapter)
        session.mount("http://",  adapter)

        # Headers base de la sesión
        session.headers.update(self.headers_aleatorios())

        # Cookies vacías (se llenarán automáticamente)
        session.cookies.clear()

        return session

    # ── Estrategia para Selenium ──────────────────────────────
    def configurar_selenium(self, driver):
        """Aplica evasión de detección en el driver Selenium."""
        ua = self.user_agent()
        driver.execute_cdp_cmd("Network.setUserAgentOverride", {
            "userAgent": ua
        })
        # Eliminar WebDriver fingerprint
        driver.execute_script("""
            Object.defineProperty(navigator, 'webdriver', {
                get: () => undefined
            });
        """)
        # Viewport realista
        driver.execute_cdp_cmd("Emulation.setDeviceMetricsOverride", {
            "width": random.choice([1280, 1366, 1440, 1920]),
            "height": random.choice([768, 800, 900, 1080]),
            "deviceScaleFactor": 1,
            "mobile": False
        })

    # ── Simular scroll humano (Selenium) ─────────────────────
    def scroll_humano(self, driver):
        """Hace scroll gradual para simular lectura humana."""
        total_height = driver.execute_script("return document.body.scrollHeight")
        current = 0
        step = random.randint(200, 400)
        while current < total_height:
            current = min(current + step, total_height)
            driver.execute_script(f"window.scrollTo(0, {current});")
            time.sleep(random.uniform(0.1, 0.4))
        # Scroll de vuelta arriba
        driver.execute_script("window.scrollTo(0, 0);")
        time.sleep(random.uniform(0.3, 0.7))
