# Guía de despliegue en GitHub Actions (para no técnicos)

Esta guía lleva el bot de precios del PC a la nube de GitHub para que
funcione sin dejar el ordenador encendido. Solo hay que hacer estos pasos
UNA vez. Tarda unos 15 minutos.

Antes de empezar necesitas a mano:

- El **token del bot** de Telegram (el que dio @BotFather, con formato
  `123456789:ABCdef...`).
- Tu **chat_id** (el número que se guardó en `config.json` del PC).

---

## 1. Crear una cuenta en GitHub

1. Abre el navegador y entra en **https://github.com**.
2. Pulsa **Sign up** (arriba a la derecha).
3. Rellena tu correo, una contraseña y un nombre de usuario.
4. Sigue los pasos que te pida (te mandarán un código de verificación al
   correo) hasta llegar a tu página principal de GitHub.

## 2. Crear el repositorio

1. Arriba a la derecha, pulsa el icono **+** y elige **New repository**.
2. En **Repository name** escribe: `bot-precios-pixel`
   (puedes poner otro, pero en esta guía usaremos este nombre).
3. Déjalo **Público** (Public). Motivos:
   - En repositorios públicos las ejecuciones de GitHub Actions son
     **ilimitadas y gratis**; en los privados hay una cuota mensual que
     obligaría a espaciar el "oído" (hoy mira el Telegram cada 5 minutos).
   - El código que vas a subir **no contiene ningún secreto**: el token y el
     chat_id se guardan aparte, en un cofre cifrado que solo usa el bot
     (paso 4).
4. **No** marques ninguna casilla de "Add a README", ".gitignore" o
   "license": subiremos archivos propios.
5. Pulsa **Create repository**.

## 3. Subir los archivos

Vas a subir el **contenido de la carpeta `cloud/`** a la **raíz** del
repositorio (no la carpeta `cloud` en sí: los archivos `tracker.py`,
`responder.py`, etc. deben quedar sueltos, y la carpeta `.github` también
en la raíz, tal cual).

1. En la página del repositorio recién creado, pulsa el enlace
   **uploading an existing file** (o el botón **Add file → Upload files**).
2. Abre el Explorador de archivos, entra en la carpeta `cloud/` y
   **arrastra a la página** estos archivos y carpetas:
   - `tracker.py`
   - `responder.py`
   - `requirements.txt`
   - `.gitignore`
   - `README.md`
   - la carpeta `.github` (con sus workflows dentro)
3. Si el navegador no arrastra carpetas ocultas (las que empiezan por
   punto, como `.github`), créala a mano:
   1. Pulsa **Add file → Create new file**.
   2. En el nombre del archivo escribe:
      `.github/workflows/tracker.yml` (al escribir las `/` se crean las
      carpetas solas).
   3. Abre el archivo `cloud/.github/workflows/tracker.yml` con el Bloc de
      notas, copia TODO su contenido y pégalo en la página.
   4. Pulsa **Commit changes**.
   5. Repite lo mismo con `.github/workflows/responder.yml`.
4. Escribe un título cualquiera (p. ej. "Subida inicial") y pulsa
   **Commit changes**.

Al terminar, en la página principal del repositorio deben verse, como
mínimo: `tracker.py`, `responder.py`, `requirements.txt`, `.gitignore`,
`README.md` y la carpeta `.github`.

## 4. Guardar los secretos (token y chat_id)

1. En la página del repositorio, pulsa la pestaña **Settings** (arriba).
2. En el menú de la izquierda, entra en **Secrets and variables** →
   **Actions**.
3. Pulsa el botón verde **New repository secret**.
4. En **Name** escribe exactamente: `BOT_TOKEN`
   En **Secret** pega el token del bot que dio @BotFather.
   Pulsa **Add secret**.
5. Vuelve a pulsar **New repository secret**.
6. En **Name** escribe exactamente: `CHAT_ID`
   En **Secret** escribe tu número de chat_id (el que estaba en el
   `config.json` del PC).
   Pulsa **Add secret**.

Estos dos valores quedan cifrados: nadie que vea el repositorio puede
leerlos, ni siquiera tú otra vez.

## 5. Primera ejecución (a mano)

1. En el repositorio, pulsa la pestaña **Actions** (arriba, al lado de
   Settings). Si es la primera vez, GitHub te pedirá activar los workflows:
   pulsa **I understand my workflows, go ahead and enable them**.
2. En la columna de la izquierda, haz clic en **Oido Telegram**.
3. Pulsa el botón **Run workflow** (a la derecha) y confírmalo con
   **Run workflow** otra vez.
4. Haz lo mismo con **Rastreo precios idealo**.

**Qué esperar:**

- Del **rastreo**: un mensaje de Telegram tuyo con el título
  **"Variación en el precio"** y las 5 variantes rosa terminadas en
  **"(primer registro)"**, porque es la primera vez que las ve. A partir de
  la segunda corrida solo avisará cuando algo cambie de precio.
- Del **oído**: nada visible… hasta que le escribas. Mándale cualquier cosa
  (por ejemplo "hola") a tu bot desde Telegram y en menos de 5 minutos te
  responderá con **"Precios ahora"** y los 5 precios actuales.
- En el repositorio aparecerá un commit del usuario **bot-precios** con
  "Actualizar estado de precios": es el bot guardando su memoria
  (`state.json`) para la siguiente ejecución. Es normal y necesario.

## 6. Verificación final y apagar las automatizaciones del PC

1. Comprueba en la pestaña **Actions** que las corridas aparecen en verde.
2. Escribe un mensaje al bot y espera la respuesta "Precios ahora".
3. **Importante**: el mismo bot no puede estar funcionando a la vez en el
   PC y en GitHub, o recibirás avisos duplicados (y el oído del PC se
   "comería" los mensajes del de GitHub o al revés). **Pausa o borra las
   automatizaciones del PC** (tareas programadas del tracker y del
   responder, y las automatizaciones de OpenCode que las ejecutaban).
   Si no sabes cómo, pídeselo al asistente: lo hará por ti.

## 7. Ver los registros (logs) de cada ejecución

Si algún día el bot no responde o quieres curiosear:

1. Entra en el repositorio → pestaña **Actions**.
2. Haz clic en la corrida que quieras revisar (aparecen en orden
   cronológico, con su hora y su tilde verde o cruz roja).
3. Dentro de la corrida, haz clic en el job (**rastrear** u **oir**) y luego
   en cada paso (por ejemplo **Rastrear precios**) para ver todo lo que
   imprimió el programa, igual que el `tracker.log` del PC.

---

## Resumen del funcionamiento diario

| Cuándo (hora Madrid) | Qué pasa |
| -------------------- | -------- |
| 05:00 y 17:00        | `tracker.py` rastrea las 5 variantes rosa y, si algo varió, envía "Variación en el precio" |
| Cada 5 minutos       | `responder.py` mira si le has escrito al bot y responde "Precios ahora" |
| Tras cada corrida    | El bot commitea su memoria (`state.json` / `responder_offset.json`) al repositorio |
