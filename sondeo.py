#!/usr/bin/env python3
# ═══════════════════════════════════════════════════════════════
#  sondeo.py — Scanner MEJORADO: detecta todos los recursos
#              (docs, PDFs, Excel, Word, ZIP, imágenes, etc.)
#              Inspirado en la lógica del scraper SENAMHI:
#              primero sondea todo, luego el usuario elige qué bajar.
# ═══════════════════════════════════════════════════════════════

import time
import re
from urllib.parse import urljoin, urlparse, unquote
from datetime import datetime

import requests
from bs4 import BeautifulSoup

from antibot import AntibotSession
from utils   import Logger, normalizar_url, ext_de_url


# ── Extensiones que SIEMPRE deben capturarse como documentos ──
# Estas se buscan también dentro del texto de los links (href que
# contengan la extensión aunque tengan parámetros ?download=1, etc.)
EXTENSIONES_DOCUMENTO = {
    "pdf", "xlsx", "xls", "csv", "ods",
    "doc", "docx", "odt", "rtf", "ppt", "pptx",
    "zip", "rar", "7z", "tar", "gz", "bz2",
    "mp3", "wav", "ogg", "flac",
    "mp4", "avi", "mkv", "mov", "webm",
}

# ── Patrones en la URL que indican descarga aunque no haya extensión ──
# Cubre servidores como datos.gob.pe, SENAMHI, etc.
PATRONES_DESCARGA = [
    r'download', r'descargar', r'descarga',
    r'getfile', r'get_file', r'get-file',
    r'attachment', r'adjunto',
    r'export', r'exportar',
    r'reporte', r'report',
    r'archivo', r'fichero',
    r'documento', r'document',
    r'/dl/', r'/files/', r'/archivos/', r'/documentos/', r'/docs/',
]

# ── Content-Types que indican documento descargable ───────────
CONTENT_TYPE_DOC = {
    "application/pdf"                        : "pdf",
    "application/msword"                     : "word",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "word",
    "application/vnd.ms-excel"               : "excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "excel",
    "application/vnd.ms-powerpoint"          : "otros",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "otros",
    "text/csv"                               : "excel",
    "application/zip"                        : "zip",
    "application/x-rar-compressed"           : "zip",
    "application/x-7z-compressed"           : "zip",
    "application/octet-stream"               : "otros",
    "audio/mpeg"                             : "audio",
    "audio/wav"                              : "audio",
    "video/mp4"                              : "video",
    "video/x-msvideo"                        : "video",
}


class Sondeador:
    """
    Fase 1: Recorre la página (y sub-páginas si el usuario lo pide)
    y clasifica TODOS los recursos encontrados sin descargar ninguno.

    MEJORAS respecto a la versión original:
    ─────────────────────────────────────────────────────────────
    1. Detecta documentos por Content-Type (HEAD request) cuando la
       URL no tiene extensión reconocible.
    2. Detecta links de descarga por patrones en la URL
       (download, descargar, export, getfile, etc.)
    3. Sigue paginación y sub-páginas del mismo dominio para
       encontrar todos los recursos, igual que SENAMHI recorre
       todos los departamentos y estaciones.
    4. Extrae links de data-href, onclick="location.href=..." y
       botones <button> con data-url (común en portales gov).
    5. Detecta <meta> refresh / og:image para recursos ocultos.
    6. Verifica Content-Disposition: attachment en headers.
    """

    def __init__(self, url: str, args, tipos: dict):
        self.url_inicial = url
        self.args        = args
        self.tipos       = tipos
        self.log         = Logger()
        self.dominio     = urlparse(url).netloc
        self.session     = AntibotSession(delay=args.delay)

        # Control de páginas ya visitadas (como SENAMHI controla
        # qué estaciones ya procesó)
        self._visitadas: set = set()
        self._max_paginas = getattr(args, 'max_paginas', 50)

    # ─────────────────────────────────────────────────────────
    #  Clasificación
    # ─────────────────────────────────────────────────────────

    def _clasificar_por_ext(self, url: str) -> str:
        """Clasifica por extensión en la URL."""
        ext = ext_de_url(url).lower()
        for tipo, exts in self.tipos.items():
            if ext in exts:
                return tipo
        return ""

    def _clasificar_por_patron(self, url: str) -> bool:
        """True si la URL parece un enlace de descarga por su ruta."""
        url_lower = url.lower()
        return any(re.search(p, url_lower) for p in PATRONES_DESCARGA)

    def _clasificar_por_content_type(self, url: str) -> str:
        """
        Hace un HEAD request y determina el tipo por Content-Type.
        Retorna el tipo o '' si no es un documento descargable.
        Solo se llama cuando la extensión no fue suficiente.
        """
        try:
            resp = self.session.head(url)
            if resp is None or resp.status_code >= 400:
                return ""

            # Revisar Content-Disposition: attachment
            cd = resp.headers.get("Content-Disposition", "")
            if "attachment" in cd.lower():
                # Intentar sacar extensión del filename=
                m = re.search(r'filename=["\']?([^"\';\s]+)', cd, re.IGNORECASE)
                if m:
                    ext = m.group(1).rsplit(".", 1)[-1].lower()
                    tipo = self._clasificar_por_ext(f"archivo.{ext}")
                    if tipo:
                        return tipo
                return "otros"

            ct = resp.headers.get("Content-Type", "").split(";")[0].strip().lower()
            return CONTENT_TYPE_DOC.get(ct, "")
        except Exception:
            return ""

    def _clasificar(self, url: str, verificar_head: bool = True) -> str:
        """
        Clasificación completa:
        1. Por extensión directa
        2. Por patrón en URL
        3. Por Content-Type (HEAD) — solo si verificar_head=True
        """
        # 1. Extensión directa
        tipo = self._clasificar_por_ext(url)
        if tipo:
            return tipo

        # 2. Patrón en URL → probable documento, verificar con HEAD
        if self._clasificar_por_patron(url):
            if verificar_head:
                tipo_ct = self._clasificar_por_content_type(url)
                return tipo_ct if tipo_ct else "otros"
            return "otros"

        return ""  # No es un recurso descargable

    # ─────────────────────────────────────────────────────────
    #  Extracción de recursos del HTML
    # ─────────────────────────────────────────────────────────

    def _extraer_recursos(self, html: str, base_url: str) -> tuple:
        """
        Extrae dos listas:
        - recursos: URLs de archivos descargables
        - sub_paginas: URLs de páginas internas para seguir sondeando

        MEJORAS vs original:
        - Extrae data-href, onclick, data-url (botones de descarga en portales gov)
        - Detecta <a> con texto como "Descargar", "Download", "Ver PDF"
        - Extrae links de paginación para seguir escaneando
        - Detecta og:image y meta refresh
        """
        soup = BeautifulSoup(html, "html.parser")
        recursos   = set()
        sub_paginas = set()

        ext_descargables = set()
        for exts in self.tipos.values():
            ext_descargables.update(exts)

        def _safe_srcset(srcset_val):
            if not srcset_val or not isinstance(srcset_val, str):
                return
            for parte in srcset_val.split(","):
                tokens = parte.strip().split()
                if tokens:
                    u = normalizar_url(tokens[0], base_url)
                    if u:
                        recursos.add(("img", u))

        # ── 1. Imágenes ──────────────────────────────────────
        for tag in soup.find_all("img"):
            try:
                for attr in ["src", "data-src", "data-lazy-src",
                              "data-original", "data-url"]:
                    val = tag.get(attr)
                    if val:
                        u = normalizar_url(val, base_url)
                        if u:
                            recursos.add(("img", u))
                for ss_attr in ["srcset", "data-srcset"]:
                    _safe_srcset(tag.get(ss_attr, ""))
            except Exception:
                pass

        for tag in soup.find_all("source"):
            try:
                val = tag.get("src")
                if val:
                    u = normalizar_url(val, base_url)
                    if u:
                        recursos.add(("media", u))
                _safe_srcset(tag.get("srcset", ""))
            except Exception:
                pass

        # ── 2. Links <a href> ────────────────────────────────
        # MEJORADO: también captura links sin extensión clara pero
        # con texto o clase que sugieren descarga
        textos_descarga = re.compile(
            r'descargar|download|descarga|bajar|pdf|excel|xlsx|word|doc|zip|ver archivo|'
            r'adjunto|documento|reporte|informe|data|datos|archivo',
            re.IGNORECASE
        )

        for tag in soup.find_all("a", href=True):
            href = (tag.get("href") or "").strip()
            if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
                continue

            url_abs = normalizar_url(href, base_url)
            if not url_abs:
                continue

            ext = ext_de_url(href).lower()

            # Caso A: extensión descargable directa
            if ext in ext_descargables:
                recursos.add(("link", url_abs))
                continue

            # Caso B: patrón de descarga en la URL
            if self._clasificar_por_patron(url_abs):
                recursos.add(("link_patron", url_abs))
                continue

            # Caso C: texto o atributos del link sugieren descarga
            texto_tag  = (tag.get_text(strip=True) or "").lower()
            clase_tag  = " ".join(tag.get("class", [])).lower()
            title_tag  = (tag.get("title") or "").lower()
            if textos_descarga.search(texto_tag) or \
               textos_descarga.search(clase_tag) or \
               textos_descarga.search(title_tag):
                recursos.add(("link_texto", url_abs))
                continue

            # Caso D: sub-página del mismo dominio para seguir escaneando
            parsed = urlparse(url_abs)
            if parsed.netloc == self.dominio and not ext:
                sub_paginas.add(url_abs)

        # ── 3. data-href y onclick en cualquier elemento ─────
        # Común en botones de portales gov peruanos
        for tag in soup.find_all(True):
            # data-href
            dh = tag.get("data-href") or tag.get("data-url") or tag.get("data-link")
            if dh:
                u = normalizar_url(dh, base_url)
                if u:
                    recursos.add(("data_attr", u))

            # onclick="window.location='...'" o "location.href='...'"
            onclick = tag.get("onclick", "")
            if onclick:
                m = re.search(r"""(?:window\.location|location\.href)\s*=\s*['"]([^'"]+)['"]""",
                              onclick)
                if m:
                    u = normalizar_url(m.group(1), base_url)
                    if u:
                        recursos.add(("onclick", u))

        # ── 4. Formularios de descarga (action + input file) ─
        for form in soup.find_all("form"):
            action = form.get("action", "")
            if action and self._clasificar_por_patron(action):
                u = normalizar_url(action, base_url)
                if u:
                    recursos.add(("form_action", u))

        # ── 5. Video y audio ─────────────────────────────────
        for tag in soup.find_all(["video", "audio"]):
            src = tag.get("src")
            if src:
                u = normalizar_url(src, base_url)
                if u:
                    recursos.add(("media", u))
            for source in tag.find_all("source"):
                src2 = source.get("src")
                if src2:
                    u = normalizar_url(src2, base_url)
                    if u:
                        recursos.add(("media", u))

        # ── 6. CSS background-image y url() ──────────────────
        for style in soup.find_all("style"):
            for m in re.findall(r'url\(["\']?([^"\')\s]+)["\']?\)',
                                style.string or ""):
                u = normalizar_url(m, base_url)
                if u:
                    recursos.add(("css", u))

        # ── 7. Meta og:image ──────────────────────────────────
        for meta in soup.find_all("meta"):
            prop = (meta.get("property") or meta.get("name") or "").lower()
            if "image" in prop or "thumbnail" in prop:
                content = meta.get("content", "")
                if content:
                    u = normalizar_url(content, base_url)
                    if u:
                        recursos.add(("meta", u))

        # Filtrar solo URLs válidas
        recursos_validos   = [(origen, u) for origen, u in recursos
                              if u and u.startswith("http")]
        sub_paginas_validas = {u for u in sub_paginas if u and u.startswith("http")}

        return recursos_validos, sub_paginas_validas

    # ─────────────────────────────────────────────────────────
    #  Obtención de HTML
    # ─────────────────────────────────────────────────────────

    def _obtener_html(self, url: str) -> str:
        """Obtiene HTML ya sea con requests o Selenium según args."""
        if self.args.selenium:
            return self._obtener_con_selenium(url)
        return self._obtener_con_requests(url)

    def _obtener_con_requests(self, url: str) -> str:
        try:
            resp = self.session.get(url)
            resp.raise_for_status()
            return resp.text
        except Exception as e:
            self.log.error(f"requests falló ({url}): {e}")
            return ""

    def _obtener_con_selenium(self, url: str) -> str:
        try:
            import undetected_chromedriver as uc
            opts = uc.ChromeOptions()
            if self.args.headless:
                opts.add_argument("--headless=new")
            driver = uc.Chrome(options=opts)
            driver.get(url)
            self.session.scroll_humano(driver)
            html = driver.page_source
            driver.quit()
            return html
        except Exception as e:
            self.log.error(f"Selenium falló ({url}): {e}")
            return ""

    # ─────────────────────────────────────────────────────────
    #  Sondeo principal (fase 1 — igual que SENAMHI)
    # ─────────────────────────────────────────────────────────

    def sondear(self) -> dict:
        """
        Recorre la URL inicial y sub-páginas del mismo dominio.
        Retorna inventario completo sin haber descargado nada.

        Estructura del inventario:
        {
          "url": "...", "dominio": "...", "fecha_sondeo": "...",
          "recursos": {
            "imagenes": [{"url":..., "nombre":..., "ext":...}, ...],
            "pdf":      [...],
            "excel":    [...],
            ...
          }
        }
        """
        print(f"\n{'═'*60}")
        print(f"  SONDEANDO: {self.url_inicial}")
        print(f"  Modo: {'Selenium (JS)' if self.args.selenium else 'requests (estático)'}")
        print(f"{'═'*60}")

        recursos_acumulados = {tipo: {} for tipo in self.tipos}  # url → item
        cola   = [self.url_inicial]
        pagina = 0

        while cola and pagina < self._max_paginas:
            url_actual = cola.pop(0)
            if url_actual in self._visitadas:
                continue
            self._visitadas.add(url_actual)
            pagina += 1

            print(f"\n  [{pagina}] Escaneando: {url_actual}")

            html = self._obtener_html(url_actual)
            if not html:
                continue

            candidatos, sub_paginas = self._extraer_recursos(html, url_actual)
            print(f"      Candidatos encontrados: {len(candidatos)}")

            # Clasificar cada candidato
            nuevos = 0
            for origen, url_c in candidatos:
                # Ya clasificado en la extracción si tiene extensión clara
                tipo = self._clasificar_por_ext(url_c)

                if not tipo:
                    # Verificar con HEAD solo para links sospechosos de ser docs
                    if origen in ("link_patron", "data_attr", "onclick",
                                  "form_action", "link_texto"):
                        print(f"      [HEAD] Verificando: {url_c[:80]}...")
                        tipo = self._clasificar_por_content_type(url_c)
                    elif origen == "img":
                        tipo = "imagenes"
                    elif origen in ("media",):
                        # Intentar clasificar por extensión de nuevo
                        tipo = self._clasificar_por_ext(url_c) or "otros"

                if not tipo:
                    continue  # No es un recurso descargable reconocido

                # Evitar duplicados por URL
                if url_c not in recursos_acumulados.get(tipo, {}):
                    if tipo not in recursos_acumulados:
                        recursos_acumulados[tipo] = {}
                    ext    = ext_de_url(url_c)
                    nombre = unquote(url_c.split("/")[-1].split("?")[0]) or f"archivo_{nuevos}"
                    if not nombre or "." not in nombre:
                        nombre = f"recurso_{pagina}_{nuevos}.{ext or 'bin'}"
                    recursos_acumulados[tipo][url_c] = {
                        "url"    : url_c,
                        "nombre" : nombre,
                        "ext"    : ext,
                        "origen" : origen,
                        "tamaño" : None,
                    }
                    nuevos += 1

            print(f"      Recursos nuevos clasificados: {nuevos}")

            # Agregar sub-páginas a la cola (como SENAMHI agrega estaciones)
            for sp in sub_paginas:
                if sp not in self._visitadas:
                    cola.append(sp)

        # Convertir de dict a list para el inventario final
        recursos_final = {tipo: list(items.values())
                          for tipo, items in recursos_acumulados.items()}

        # ── Resumen ──────────────────────────────────────────
        print(f"\n{'─'*60}")
        total = 0
        iconos = {"imagenes": "🖼️ ", "pdf": "📄", "excel": "📊", "zip": "🗜️ ",
                  "word": "📝", "audio": "🎵", "video": "🎬", "otros": "📦"}
        for tipo, items in recursos_final.items():
            if items:
                icono = iconos.get(tipo, "📁")
                print(f"  {icono} {tipo:<12} → {len(items):>4} recursos")
                total += len(items)
        print(f"{'─'*60}")
        print(f"  Total detectado → {total} recursos")
        print(f"  Páginas escaneadas → {pagina}\n")

        return {
            "url"          : self.url_inicial,
            "dominio"      : self.dominio,
            "fecha_sondeo" : datetime.now().isoformat(timespec="seconds"),
            "paginas_escaneadas": pagina,
            "recursos"     : recursos_final,
        }

    def _inventario_vacio(self) -> dict:
        return {
            "url": self.url_inicial, "dominio": self.dominio,
            "fecha_sondeo": datetime.now().isoformat(),
            "paginas_escaneadas": 0,
            "recursos": {t: [] for t in self.tipos},
        }