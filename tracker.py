# -*- coding: utf-8 -*-
"""
tracker.py — Rastreador de precios de idealo.es con avisos por Telegram.

Rastrea una lista fija de productos (Google Pixel 9 / 9a / 10) en idealo.es,
guarda el último precio y el mínimo histórico en state.json y envía un aviso
por Telegram cuando el precio VARÍA (sube o baja) respecto al último valor
visto. Todas las variaciones de una ejecución se agrupan en UN único mensaje
combinado titulado "Variación en el precio".

Uso:
    python tracker.py           # rastreo normal
    python tracker.py --setup   # ayuda a configurar el chat_id de Telegram

Requiere: Python 3.13 + curl_cffi (ya instalados). Sin otras dependencias.
idealo.es devuelve 403 a clientes HTTP normales (Cloudflare), por eso se usa
curl_cffi impersonando Chrome.
"""

import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus

from curl_cffi import requests as creq

# Windows: la consola suele estar en cp1252; forzamos UTF-8 en stdout para
# que los emojis y el símbolo € no rompan la salida.
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# Rutas de los archivos auxiliares (junto al script).
BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
STATE_PATH = BASE_DIR / "state.json"
LOG_PATH = BASE_DIR / "tracker.log"

# Cabeceras aceptables para idealo (junto con impersonate="chrome").
HEADERS = {"Accept-Language": "es-ES,es;q=0.9,en;q=0.8"}

# Productos fijos a rastrear: nombre, URL de la ficha y query de búsqueda.
# Nombres EXACTOS de idealo (ojo: el Pixel 8 usa "128 GB" con espacio y el
# Pixel 9/9a "128GB" sin espacio; no normalizar). Solo variantes ROSA:
# el Pixel 10 se quedó fuera porque no existe en rosa.
PRODUCTS = [
    {
        "name": "Google Pixel 8 128 GB rosa",
        "url": "https://www.idealo.es/precios/203280670/google-pixel-8-128-gb-rosa.html",
        "query": "google pixel 8 rosa",
    },
    {
        "name": "Google Pixel 8 256 GB rosa",
        "url": "https://www.idealo.es/precios/203280675/google-pixel-8-256-gb-rosa.html",
        "query": "google pixel 8 rosa",
    },
    {
        "name": "Google Pixel 9 128GB rosa",
        "url": "https://www.idealo.es/precios/204671050/google-pixel-9-128gb-rosa.html",
        "query": "google pixel 9 rosa",
    },
    {
        "name": "Google Pixel 9 256GB rosa",
        "url": "https://www.idealo.es/precios/204671051/google-pixel-9-256gb-rosa.html",
        "query": "google pixel 9 rosa",
    },
    {
        "name": "Google Pixel 9a 128GB rosa",
        "url": "https://www.idealo.es/precios/206128918/google-pixel-9a-128gb-rosa.html",
        "query": "google pixel 9a rosa",
    },
]

# URL de búsqueda server-rendered de idealo (vía de respaldo).
SEARCH_URL = "https://www.idealo.es/resultados.html?q={}"

# API del bot de Telegram.
TELEGRAM_API = "https://api.telegram.org/bot{token}/{method}"

INTENTOS = 2   # intentos por vía de extracción
PAUSA_S = 5    # pausa en segundos entre intentos


# ---------------------------------------------------------------------------
# Utilidades genéricas
# ---------------------------------------------------------------------------

def log(mensaje: str) -> None:
    """Escribe un mensaje con timestamp ISO en consola y en tracker.log (UTF-8)."""
    linea = f"{datetime.now().isoformat(timespec='seconds')} {mensaje}"
    print(linea)
    with LOG_PATH.open("a", encoding="utf-8") as fichero:
        fichero.write(linea + "\n")


def load_json(path: Path, default):
    """Carga un JSON; si no existe o está corrupto, devuelve el valor por defecto."""
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        log(f"AVISO: no se pudo leer {path.name}: {exc}")
        return default


def save_json(path: Path, datos) -> None:
    """Guarda un JSON en UTF-8 (sin escapar caracteres no ASCII)."""
    path.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")


def aplicar_env(config: dict) -> None:
    """Sobrescribe bot_token/chat_id con las variables de entorno, si existen.

    Pensado para GitHub Actions, donde no hay config.json: las credenciales
    llegan como "secrets" del repositorio inyectadas en el entorno del job:
        BOT_TOKEN -> config["bot_token"]
        CHAT_ID   -> config["chat_id"]
    Solo sobrescribe si la variable existe y no está vacía; en local, sin
    esas variables definidas, el comportamiento es exactamente el de siempre
    (manda config.json).
    """
    if os.environ.get("BOT_TOKEN"):
        config["bot_token"] = os.environ["BOT_TOKEN"]
    if os.environ.get("CHAT_ID"):
        config["chat_id"] = os.environ["CHAT_ID"]


def parse_precio_es(texto: str):
    """Convierte un número español a float: '1.288,03' -> 1288.03, '495,99' -> 495.99.

    Quita los puntos de miles y cambia la coma decimal por punto.
    Devuelve None si el texto no es un número válido.
    """
    texto = texto.strip()
    try:
        return float(texto.replace(".", "").replace(",", "."))
    except ValueError:
        return None


def format_euros(precio: float) -> str:
    """Formatea un float al estilo español: 495.99 -> '495,99'."""
    return f"{precio:.2f}".replace(".", ",")


# ---------------------------------------------------------------------------
# Descarga de páginas
# ---------------------------------------------------------------------------

def fetch_text(url: str, etiqueta: str):
    """Descarga el HTML de una URL con curl_cffi (impersonando Chrome).

    Hasta INTENTOS intentos con una pausa de PAUSA_S segundos entre ellos.
    Devuelve el texto HTML o None si todos los intentos fallan.
    """
    for intento in range(1, INTENTOS + 1):
        try:
            resp = creq.get(url, impersonate="chrome", timeout=30, headers=HEADERS)
            if resp.status_code == 200:
                return resp.text
            log(f"AVISO: {etiqueta}: HTTP {resp.status_code} (intento {intento}/{INTENTOS})")
        except Exception as exc:  # errores de red, timeouts, etc.
            log(f"AVISO: {etiqueta}: error de red: {exc} (intento {intento}/{INTENTOS})")
        if intento < INTENTOS:
            time.sleep(PAUSA_S)
    return None


# ---------------------------------------------------------------------------
# Extracción de precios
# ---------------------------------------------------------------------------

def precio_desde_ficha(html: str):
    """VÍA PRIMARIA: extrae el precio del <title> de la ficha del producto.

    El title viene renderizado en servidor con el formato:
        'Google Pixel 9 desde 495,99€ € | Ofertas ... en idealo.es'
    La regex se aplica SOLO al contenido de la etiqueta <title>.
    Devuelve (precio, ofertas) — en esta vía el nº de ofertas no se conoce.
    """
    m = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
    if not m:
        return None, None
    title = m.group(1)
    pm = re.search(r"desde\s*([\d.,]+)", title)
    if not pm:
        return None, None
    return parse_precio_es(pm.group(1)), None


def precio_desde_busqueda(producto: dict, html: str):
    """VÍA DE RESPALDO: parsea la página de resultados de búsqueda.

    Divide el HTML por tiles 'data-testid="result-item"'; busca el tile cuyo
    'product-summary-title' sea EXACTAMENTE el nombre del producto (ojo con
    Pixel 9 Pro / Pro XL / Fold) y extrae de ese tile el precio y el nº de
    ofertas. Devuelve (precio, ofertas) o (None, None).
    """
    objetivo = producto["name"].strip()
    for tile in html.split('data-testid="result-item"')[1:]:
        m = re.search(r'data-testid="product-summary-title"[^>]*>([^<]+)<', tile)
        if not m or m.group(1).strip() != objetivo:
            continue
        pm = re.search(r'data-testid="detailed-price-info-price".*?<span>([\d.,]+)', tile, re.S)
        if not pm:
            continue
        precio = parse_precio_es(pm.group(1))
        ofertas = None
        om = re.search(r">(\d+)\s*ofertas<", tile)
        if om:
            ofertas = int(om.group(1))
        return precio, ofertas
    return None, None


def obtener_precio(producto: dict):
    """Obtiene (precio, ofertas) de un producto.

    Primero intenta la vía primaria (ficha del producto, precio en el <title>);
    si falla o no parsea, usa la vía de respaldo (búsqueda server-rendered).
    Cada vía tiene sus propios reintentos (ver fetch_text).
    """
    # Vía primaria: ficha del producto.
    html = fetch_text(producto["url"], f"ficha de {producto['name']}")
    if html:
        precio, _ = precio_desde_ficha(html)
        if precio is not None:
            return precio, None
        log(f"AVISO: no se pudo extraer el precio del title de la ficha de {producto['name']}")

    # Vía de respaldo: búsqueda.
    url_busqueda = SEARCH_URL.format(quote_plus(producto["query"]))
    html = fetch_text(url_busqueda, f"búsqueda de {producto['name']}")
    if html:
        precio, ofertas = precio_desde_busqueda(producto, html)
        if precio is not None:
            return precio, ofertas
        log(f"AVISO: no se pudo extraer el precio de la búsqueda de {producto['name']}")

    return None, None


# ---------------------------------------------------------------------------
# Telegram
# ---------------------------------------------------------------------------

def telegram_configurado(config: dict) -> bool:
    """True si bot_token y chat_id están rellenos en config.json."""
    return bool(config.get("bot_token")) and bool(config.get("chat_id"))


def enviar_telegram(config: dict, texto: str) -> bool:
    """Envía un mensaje de texto plano con la API del bot. True si tuvo éxito."""
    token = config["bot_token"]
    try:
        resp = creq.post(
            TELEGRAM_API.format(token=token, method="sendMessage"),
            json={"chat_id": config["chat_id"], "text": texto},
            timeout=30,
        )
        datos = resp.json()
        if datos.get("ok"):
            return True
        log(f"ERROR: Telegram rechazó el mensaje: {datos}")
    except Exception as exc:
        log(f"ERROR: no se pudo enviar el mensaje de Telegram: {exc}")
    return False


def bloque_variacion(nombre: str, anterior: float, nuevo: float,
                     minimo: float, ofertas, url: str) -> str:
    """Construye el bloque de mensaje para un producto que ha variado de precio.

    Bajada: '⬇️ {nombre}: {anterior} € → {nuevo} € (−{diferencia} €)'
    Subida: '⬆️ {nombre}: {anterior} € → {nuevo} € (+{diferencia} €)'
    Debajo: mínimo histórico, nº de ofertas (si se conoce) y URL de la ficha.
    """
    if nuevo < anterior:
        flecha, signo = "⬇️", "−"  # signo menos tipográfico
    else:
        flecha, signo = "⬆️", "+"
    diferencia = abs(anterior - nuevo)
    lineas = [
        f"{flecha} {nombre}: {format_euros(anterior)} € → {format_euros(nuevo)} €"
        f" ({signo}{format_euros(diferencia)} €)",
        f"Mínimo histórico: {format_euros(minimo)} €",
    ]
    if ofertas is not None:
        lineas.append(f"Ofertas: {ofertas}")
    lineas.append(url)
    return "\n".join(lineas)


def bloque_baseline(nombre: str, precio: float) -> str:
    """Bloque de mensaje para un producto visto por primera vez (primer registro)."""
    return f"{nombre}: {format_euros(precio)} € (primer registro)"


def mensaje_combinado(bloques: list) -> str:
    """Mensaje único de texto plano que agrupa todos los productos variados.

    Primera línea: 'Variación en el precio'. Después, un bloque por producto,
    separados entre sí por una línea en blanco.
    """
    return "Variación en el precio\n\n" + "\n\n".join(bloques)


def modo_setup() -> None:
    """Modo --setup: descubre el chat_id preguntando al bot por getUpdates."""
    config = load_json(CONFIG_PATH, {})
    if not isinstance(config, dict):
        config = {}
    aplicar_env(config)  # GitHub Actions: secrets como variables de entorno
    token = config.get("bot_token", "")
    if not token:
        log("Modo --setup: falta el bot_token en config.json.")
        log("Para conseguirlo: abre Telegram, habla con @BotFather, envía /newbot,")
        log("elige nombre y usuario para el bot, y copia el token que te da")
        log('(formato "123456789:ABCdef...") en el campo "bot_token" de config.json.')
        log("Después envía /start a tu bot desde Telegram y vuelve a ejecutar:")
        log("    python tracker.py --setup")
        return

    log("Modo --setup: consultando getUpdates del bot...")
    try:
        resp = creq.get(
            TELEGRAM_API.format(token=token, method="getUpdates"),
            timeout=30,
            headers=HEADERS,
        )
        datos = resp.json()
    except Exception as exc:
        log(f"ERROR: no se pudo consultar getUpdates: {exc}")
        return
    if not datos.get("ok"):
        log(f"ERROR: Telegram respondió: {datos}")
        return

    # Recolecta los chats que han escrito al bot: chat_id -> first_name.
    chats = {}
    for upd in datos.get("result", []):
        mensaje = upd.get("message") or {}
        chat = mensaje.get("chat") or {}
        chat_id = chat.get("id")
        if chat_id is not None:
            chats[chat_id] = chat.get("first_name") or "(sin nombre)"

    if not chats:
        log("El bot aún no ha recibido ningún mensaje.")
        log("Envía /start a tu bot desde Telegram y ejecuta --setup de nuevo.")
        return

    for chat_id, nombre in chats.items():
        log(f"Chat encontrado: {nombre} (chat_id {chat_id})")

    if len(chats) == 1:
        chat_id = next(iter(chats))
        config["chat_id"] = chat_id
        save_json(CONFIG_PATH, config)
        log(f"chat_id {chat_id} guardado automáticamente en config.json.")
    else:
        log("Se encontró más de un chat; edita config.json y escribe tú mismo")
        log('el "chat_id" correcto en ese archivo.')


# ---------------------------------------------------------------------------
# Programa principal
# ---------------------------------------------------------------------------

def main() -> None:
    if "--setup" in sys.argv[1:]:
        modo_setup()
        return

    config = load_json(CONFIG_PATH, {})
    if not isinstance(config, dict):
        config = {}
    aplicar_env(config)  # GitHub Actions: secrets como variables de entorno
    configurado = telegram_configurado(config)
    if not configurado:
        log("AVISO: Telegram no está configurado (bot_token o chat_id vacíos en config.json).")
        log("Se rastrearán los precios igualmente y se guardará el estado.")

    estado = load_json(STATE_PATH, {})
    if not isinstance(estado, dict):
        estado = {}
    nuevo_estado = dict(estado)
    ahora = datetime.now().isoformat(timespec="seconds")

    # Productos con variación o primer registro: entran en el mensaje combinado.
    # Cada pendiente es (nombre, precio, minimo); minimo es None para baselines.
    pendientes = []
    bloques = []  # bloques de texto del mensaje combinado

    for producto in PRODUCTS:
        nombre = producto["name"]
        precio, ofertas = obtener_precio(producto)
        if precio is None:
            # No se pudo rastrear: se mantiene su entrada anterior sin tocar.
            log(f"ERROR: no se pudo obtener el precio de {nombre}; se continúa con los demás.")
            continue

        detalle = f" ({ofertas} ofertas)" if ofertas is not None else ""
        log(f"{nombre}: {format_euros(precio)} €{detalle}")

        if nombre not in estado:
            # Primera vez que se ve este producto: primer registro (baseline).
            pendientes.append((nombre, precio, None))
            bloques.append(bloque_baseline(nombre, precio))
            continue

        previo = estado[nombre]
        anterior = previo["last"]
        minimo = min(previo.get("min", anterior), precio)

        if precio != anterior:
            # Variación (subida o bajada): entra en el mensaje combinado.
            if precio < anterior:
                log(f"BAJADA en {nombre}: {format_euros(anterior)} € → {format_euros(precio)} €")
            else:
                log(f"SUBIDA en {nombre}: {format_euros(anterior)} € → {format_euros(precio)} €")
            pendientes.append((nombre, precio, minimo))
            bloques.append(
                bloque_variacion(nombre, anterior, precio, minimo, ofertas, producto["url"])
            )
        else:
            # Sin variación: se actualiza en silencio (last_seen y min si procede).
            nuevo_estado[nombre] = {"last": precio, "min": minimo, "last_seen": ahora}

    # UN único mensaje combinado con todas las variaciones y primeros registros.
    if pendientes:
        if configurado:
            if enviar_telegram(config, mensaje_combinado(bloques)):
                for nombre, precio, minimo in pendientes:
                    # En un baseline el propio precio es el primer mínimo histórico.
                    nuevo_estado[nombre] = {
                        "last": precio,
                        "min": precio if minimo is None else minimo,
                        "last_seen": ahora,
                    }
                log("Mensaje de variación enviado.")
            else:
                # Si falla el envío no se actualiza 'last' de los productos
                # incluidos en el mensaje: la próxima ejecución reintentará.
                log("ERROR: no se envió el mensaje combinado; 'last' de los productos")
                log("incluidos en el mensaje no se ha actualizado.")
        else:
            # Telegram sin configurar: no hay envío que pueda fallar; se guarda igual.
            for nombre, precio, minimo in pendientes:
                nuevo_estado[nombre] = {
                    "last": precio,
                    "min": precio if minimo is None else minimo,
                    "last_seen": ahora,
                }

    save_json(STATE_PATH, nuevo_estado)
    log(f"Estado guardado en {STATE_PATH.name} ({len(nuevo_estado)} productos).")


if __name__ == "__main__":
    main()
