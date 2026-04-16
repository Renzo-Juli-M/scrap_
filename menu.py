#!/usr/bin/env python3
# ═══════════════════════════════════════════════════════════════
#  menu.py — Menú interactivo de selección de recursos
#  Inspirado en el menú departamentos/estaciones del scraper SENAMHI
# ═══════════════════════════════════════════════════════════════

# Iconos y nombres amigables por tipo
TIPO_META = {
    "imagenes" : {"icono": "🖼️  ", "label": "Imágenes",          "exts": "jpg png webp gif svg"},
    "pdf"      : {"icono": "📄  ", "label": "Documentos PDF",     "exts": "pdf"},
    "excel"    : {"icono": "📊  ", "label": "Hojas de cálculo",   "exts": "xlsx xls csv ods"},
    "zip"      : {"icono": "🗜️  ", "label": "Archivos ZIP/RAR",   "exts": "zip rar 7z tar gz"},
    "word"     : {"icono": "📝  ", "label": "Documentos Word",    "exts": "doc docx odt rtf"},
    "audio"    : {"icono": "🎵  ", "label": "Audio",              "exts": "mp3 wav ogg flac"},
    "video"    : {"icono": "🎬  ", "label": "Video",              "exts": "mp4 avi mkv mov"},
    "otros"    : {"icono": "📦  ", "label": "Otros archivos",     "exts": "variado"},
}


def mostrar_inventario(inventario: dict):
    """Imprime el inventario completo de forma legible."""
    recursos  = inventario.get("recursos", {})
    dominio   = inventario.get("dominio", "desconocido")
    fecha     = inventario.get("fecha_sondeo", "—")
    paginas   = inventario.get("paginas_escaneadas", "—")
    total_gen = sum(len(v) for v in recursos.values())

    print("\n" + "═"*65)
    print(f"  INVENTARIO DE RECURSOS — {dominio.upper()}")
    print(f"  Sondeo: {fecha}  |  Páginas escaneadas: {paginas}  |  Total: {total_gen}")
    print("═"*65)

    for tipo, items in recursos.items():
        if not items:
            continue
        meta   = TIPO_META.get(tipo, {"icono": "📁 ", "label": tipo, "exts": ""})
        icono  = meta["icono"]
        label  = meta["label"]
        exts   = meta["exts"]
        print(f"\n  {icono}{label:<22} ({len(items)} archivos)  [{exts}]")
        for i, item in enumerate(items[:5], 1):
            print(f"    {i:>3}. {item['nombre']}")
        if len(items) > 5:
            print(f"         ... y {len(items)-5} más")
    print("\n" + "═"*65)


def menu_seleccion(inventario: dict) -> dict:
    """
    Menú interactivo de 2 niveles (igual que SENAMHI):
      Nivel 1 → elegir tipo de recurso (o todos)
      Nivel 2 → elegir archivo individual (o todos del tipo)
    Devuelve: { tipo: [lista_de_items], ... }
    """
    recursos = inventario.get("recursos", {})

    # Solo tipos que tienen contenido
    tipos_con_datos = [(t, items) for t, items in recursos.items() if items]

    if not tipos_con_datos:
        print("[!] El inventario está vacío. No hay nada que descargar.")
        return {}

    # ── NIVEL 1: elegir tipo ─────────────────────────────────
    print("\n¿Qué tipo de recursos deseas descargar?\n")
    total_todo = sum(len(i) for _, i in tipos_con_datos)
    print(f"  [0] TODOS los recursos  ({total_todo} archivos)")

    for idx, (tipo, items) in enumerate(tipos_con_datos, 1):
        meta = TIPO_META.get(tipo, {"icono": "📁 ", "label": tipo})
        print(f"  [{idx}] {meta['icono']}{meta['label']:<22} ({len(items)} archivos)")

    tipo_elegido = None
    items_elegidos = None

    while True:
        resp = input("\nEscribe el número de tu elección: ").strip()
        if resp == "0":
            print("  ✓ Seleccionado: TODOS los recursos")
            return {t: items for t, items in tipos_con_datos}
        try:
            i = int(resp)
            if 1 <= i <= len(tipos_con_datos):
                tipo_elegido, items_elegidos = tipos_con_datos[i - 1]
                break
            print(f"  [!] Escribe entre 0 y {len(tipos_con_datos)}.")
        except ValueError:
            print("  [!] Entrada inválida.")

    # ── NIVEL 2: todos del tipo o uno específico ─────────────
    meta = TIPO_META.get(tipo_elegido, {"label": tipo_elegido, "icono": "📁 "})
    print(f"\n  Tipo: {meta['icono']}{meta['label']}\n")
    print(f"  [0] TODOS ({len(items_elegidos)} archivos)")
    for j, item in enumerate(items_elegidos, 1):
        print(f"  [{j:>3}] {item['nombre']}")

    while True:
        resp2 = input("\nEscribe número (0=todos): ").strip()
        if resp2 == "0":
            print(f"  ✓ Seleccionado: todos los {meta['label']}")
            return {tipo_elegido: items_elegidos}
        try:
            j = int(resp2)
            if 1 <= j <= len(items_elegidos):
                elegido = items_elegidos[j - 1]
                print(f"  ✓ Seleccionado: {elegido['nombre']}")
                return {tipo_elegido: [elegido]}
            print(f"  [!] Escribe entre 0 y {len(items_elegidos)}.")
        except ValueError:
            print("  [!] Entrada inválida.")