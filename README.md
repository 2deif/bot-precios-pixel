# bot-precios (GitHub Actions)

Rastreador de precios de móviles **Google Pixel rosa** en **idealo.es** que
avisa por **Telegram**, ejecutado en la nube con **GitHub Actions** (gratis,
sin dejar el PC encendido).

Este paquete es la versión para GitHub del proyecto: los scripts son los
mismos (`tracker.py` y `responder.py`), pero las credenciales de Telegram no
viven en `config.json`, sino en los **secrets** del repositorio, inyectados
como variables de entorno `BOT_TOKEN` y `CHAT_ID` (si existen, sobrescriben
`config.json`; en local, sin esas variables, todo funciona como siempre).

## Qué hace

- **Rastreo precios idealo** (`tracker.yml`): a las **05:00 y 17:00 hora de
  Madrid**, comprueba el menor precio ("desde") de las 5 variantes rosa
  (Pixel 8 128/256 GB, Pixel 9 128/256 GB, Pixel 9a 128 GB) y, si alguna
  **varió** desde la última vez, envía UN mensaje combinado
  **"Variación en el precio"** con un bloque por producto (⬇️ bajada,
  ⬆️ subida, diferencia, mínimo histórico, nº de ofertas y enlace).
- **Oido Telegram** (`responder.yml`): cada **5 minutos** comprueba si el
  dueño ha escrito cualquier cosa al bot y responde con los precios actuales
  y su tendencia frente al último registrado.
- Extracción: precio del `<title>` de la ficha de idealo (vía primaria, con
  `curl_cffi` impersonando Chrome porque idealo devuelve 403 a clientes
  normales) o de su página de resultados (vía de respaldo).

## Horario Madrid

GitHub Actions programa sus cron en **UTC**, y Madrid es UTC+1 en invierno
y UTC+2 en verano. El workflow dispara a las 03, 04, 15 y 16 UTC y una
"puerta horaria" deja pasar solo la ejecución que coincide con las 05:00 o
17:00 de Madrid en cada época del año. La ejecución manual
(**Run workflow**) ignora la puerta y corre siempre.

## Persistencia

GitHub Actions no conserva disco entre ejecuciones, así que la memoria del
bot se guarda **en el propio repositorio**, commiteada tras cada corrida:

- `state.json` (último precio, mínimo histórico y fecha de cada producto) —
  la sube `tracker.yml`.
- `responder_offset.json` (mensajes de Telegram ya leídos) — la sube
  `responder.yml`.

Los logs (`tracker.log`, `responder.log`) y `config.json` están en
`.gitignore`; los secretos nunca se suben al repositorio.

## Archivos

| Archivo                          | Descripción                                     |
| -------------------------------- | ----------------------------------------------- |
| `tracker.py`                     | Rastreo y avisos de variación                   |
| `responder.py`                   | Respuesta a mensajes del dueño                  |
| `requirements.txt`               | Dependencias (`curl_cffi`)                      |
| `.github/workflows/tracker.yml`  | Workflow de rastreo (05:00/17:00 Madrid)        |
| `.github/workflows/responder.yml`| Workflow del oído (cada 5 min)                  |
| `state.json`                     | Estado persistente (se crea solo, versionado)   |
| `responder_offset.json`          | Offset del oído (se crea solo, versionado)      |

## Despliegue

Ver **DEPLOY.md**: guía paso a paso para crear el repositorio, subir estos
archivos y configurar los secrets `BOT_TOKEN` y `CHAT_ID`.
