# -*- coding: utf-8 -*-
"""
responder.py — Responde a los mensajes del dueño con los precios actuales.

Complementa a tracker.py (avisos de variación a las 05:00 y 17:00): si el
dueño le escribe CUALQUIER mensaje al bot de Telegram, este script comprueba
los precios de los 3 móviles EN ESE MOMENTO y responde con su valor actual y
la tendencia frente al último registrado en state.json.

Diseñado para ejecutarse cada 30 segundos desde una automatización (sin
modelo residente): cada ejecución es ultraligera y termina rápido.

Reglas:
- Sin bot_token/chat_id en config.json: termina en silencio (sin log).
- Sin mensajes nuevos: termina en silencio (sin log, sin tocar el offset).
- Solo responde al chat_id de config.json; los demás chats se ignoran.
- state.json se lee PERO NUNCA se escribe desde aquí: las notificaciones de
  variación son responsabilidad exclusiva de tracker.py.
- El offset de getUpdates se persiste en responder_offset.json para no
  reprocesar mensajes entre ejecuciones.

Requiere: Python 3.13 + curl_cffi (ya instalados). Sin otras dependencias.
"""

import json
import sys
from datetime import datetime
from pathlib import Path

from curl_cffi import requests as creq

# Reutiliza del tracker los productos y la lógica de extracción de precios.
# Importar tracker NO ejecuta main() (está protegido con if __name__);
# solo reconfigura stdout a UTF-8, lo cual es aceptable.
from tracker import PRODUCTS, aplicar_env, format_euros, load_json, obtener_precio

# Por si este archivo se usara sin importar tracker antes.
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# Rutas de los archivos auxiliares (junto al script, la misma carpeta que
# tracker.py, así que config.json y state.json son los mismos).
BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
STATE_PATH = BASE_DIR / "state.json"
OFFSET_PATH = BASE_DIR / "responder_offset.json"
LOG_PATH = BASE_DIR / "responder.log"

# API del bot de Telegram (misma forma que en tracker.py).
TELEGRAM_API = "https://api.telegram.org/bot{token}/{method}"


def log(mensaje: str) -> None:
    """Escribe en responder.log (y consola) con timestamp ISO, como tracker.

    Solo se llama cuando hay algo que contar: mensaje atendido o error.
    """
    linea = f"{datetime.now().isoformat(timespec='seconds')} {mensaje}"
    print(linea)
    with LOG_PATH.open("a", encoding="utf-8") as fichero:
        fichero.write(linea + "\n")


def enviar_respuesta(token: str, chat_id, texto: str) -> bool:
    """Envía un sendMessage de texto plano al chat indicado. True si fue bien."""
    try:
        resp = creq.post(
            TELEGRAM_API.format(token=token, method="sendMessage"),
            json={"chat_id": chat_id, "text": texto},
            timeout=15,
        )
        datos = resp.json()
        if datos.get("ok"):
            return True
        log(f"ERROR: Telegram rechazó la respuesta: {datos}")
    except Exception as exc:
        log(f"ERROR: no se pudo enviar la respuesta: {exc}")
    return False


def construir_mensaje() -> str:
    """Comprueba los precios AHORA y construye el texto de la respuesta.

    Compara cada precio actual con el 'last' guardado en state.json
    (SOLO LECTURA; responder.py jamás escribe state.json):
      ⬇️ actual < last, ⬆️ actual > last, ➡️ igual, ❓ sin registro previo.
    Si un producto no se puede rastrear en este momento:
      '{nombre}: no disponible ahora'.
    """
    estado = load_json(STATE_PATH, {})
    if not isinstance(estado, dict):
        estado = {}
    lineas = ["Precios ahora"]
    for producto in PRODUCTS:
        nombre = producto["name"]
        precio, _ofertas = obtener_precio(producto)
        if precio is None:
            lineas.append(f"{nombre}: no disponible ahora")
            continue
        previo = estado.get(nombre)
        if not isinstance(previo, dict) or "last" not in previo:
            lineas.append(f"❓ {nombre}: {format_euros(precio)} € (sin registro previo)")
            continue
        last = previo["last"]
        if precio < last:
            emoji = "⬇️"
        elif precio > last:
            emoji = "⬆️"
        else:
            emoji = "➡️"
        lineas.append(
            f"{emoji} {nombre}: {format_euros(precio)} €"
            f" (último registrado: {format_euros(last)} €)"
        )
    return "\n".join(lineas)


def main() -> None:
    config = load_json(CONFIG_PATH, {})
    if not isinstance(config, dict):
        config = {}
    # GitHub Actions: las credenciales llegan como variables de entorno
    # (secrets del repositorio) y sobrescriben config.json si están definidas.
    aplicar_env(config)
    token = config.get("bot_token", "")
    chat_id = config.get("chat_id", "")
    if not token or not chat_id:
        return  # Telegram sin configurar: silencio total (ni log)

    # Offset persistido: primer update no procesado todavía.
    offset = load_json(OFFSET_PATH, 0)
    if not isinstance(offset, int):
        offset = 0

    # Consulta de mensajes nuevos para el bot (sin long-polling: timeout corto).
    try:
        params = {"offset": offset} if offset > 0 else None
        resp = creq.get(
            TELEGRAM_API.format(token=token, method="getUpdates"),
            params=params,
            timeout=15,
        )
        datos = resp.json()
        if not datos.get("ok"):
            log(f"ERROR: Telegram respondió: {datos}")
            return
    except Exception as exc:
        log(f"ERROR: no se pudo consultar getUpdates: {exc}")
        return

    recibidos = datos.get("result", [])
    if not recibidos:
        return  # no hay mensajes nuevos: silencio, sin tocar el offset

    # Atiende solo los mensajes del dueño (chat_id de config.json).
    for upd in recibidos:
        if upd.get("update_id", 0) < offset:
            continue  # ya procesado en una ejecución anterior
        mensaje = upd.get("message") or {}
        chat = mensaje.get("chat") or {}
        # Compara como texto: el chat_id de config puede ser string o número.
        if str(chat.get("id")) != str(chat_id):
            continue  # mensajes de otros chats: ignorados
        first_name = chat.get("first_name") or "(sin nombre)"
        if enviar_respuesta(token, chat_id, construir_mensaje()):
            log(f"Mensaje de {first_name} atendido")

    # Avanza el offset por encima de TODOS los updates recibidos (también los
    # ignorados, para no reprocesarlos) y lo persiste. Nunca retrocede.
    nuevo_offset = max(u.get("update_id", 0) for u in recibidos) + 1
    OFFSET_PATH.write_text(json.dumps(max(offset, nuevo_offset)), encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # último recurso: loguear y salir con exit 0
        try:
            log(f"ERROR inesperado: {exc}")
        except Exception:
            pass
