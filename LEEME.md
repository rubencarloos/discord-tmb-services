# 📦 Bot de pedidos con tickets para Discord

## Cómo funciona

1. En el canal del panel hay un botón **🛒 Iniciar pedido**.
2. Al pulsarlo se crea un canal privado **`orden-de-pedido-usuario`** (solo lo ve el cliente) con un formulario:
   - **¿Qué servicio deseas contratar?** → elige uno o varios: **Mapas**, **Plugins**, **TexturePacks**.
   - Preguntas de cada servicio (menús o respuestas escritas). Hay botón **Atrás**.
3. Al terminar ve **«Tu pedido contiene…»** con el **coste aproximado** y puede:
   - **✏️ Modificar** cualquier respuesta o los servicios elegidos.
   - **✅ Solicitar pedido**.
4. Se crea **`orden-de-pedido-0001-26`** (cliente + staff) para negociar el precio y los detalles. El canal del formulario se borra.
5. El staff decide:
   - **`/aceptarpedido [precio]`** → se crea **`pedido-0001`** con el resumen y el precio acordado. El canal de negociación se borra; su conversación se guarda y solo la ve el staff (se adjunta al pasar el pedido al registro).
   - **`/rechazarpedido`** → se abre una ventana para escribir el motivo, al cliente le llega por MD *«Su pedido ha sido rechazado por: …»* y el canal se borra.
6. En **`pedido-0001`**: menú para cambiar el **estado**, botón **Reclamar** y botón **Cerrar**. Al cerrar, el canal **no se borra**: se mueve tal cual a la categoría del **registro** (`CATEGORIA_REGISTRO_ID`), el cliente deja de verlo y el staff solo puede leerlo. El cliente recibe una copia de la conversación por MD.

La numeración es por año: `0001/26`, `0002/26`… y en 2027 vuelve a `0001/27`.

> Los nombres de canal de Discord no admiten `/` ni mayúsculas, por eso «Orden de pedido-0001/26» se ve como `orden-de-pedido-0001-26`. Dentro de los mensajes sí aparece `0001/26`.

## Qué archivo tocar

| Quiero cambiar… | Archivo |
|---|---|
| Servicios, preguntas, opciones y **precios** | `formulario.py` |
| IDs de canales/categorías, rol de staff, canal de logs, textos del panel, estados | `config.py` |

Después de cambiar algo: `git add .` → `git commit -m "..."` → `git push` y Railway lo actualiza solo.

## Comandos

| Comando | Quién | Dónde | Qué hace |
|---|---|---|---|
| `/aceptarpedido [precio]` | Staff | Orden de pedido | Acepta y crea el canal `pedido-XXXX` |
| `/rechazarpedido` | Staff | Orden de pedido | Pide el motivo, avisa al cliente y borra el canal |
| `/cerrar [motivo]` | Cliente / staff | Orden o pedido | Cierra el pedido y pasa el canal al registro |
| `/agregar @usuario` | Staff | Orden o pedido | Da acceso a otra persona |
| `/quitar @usuario` | Staff | Orden o pedido | Le quita el acceso |
| `/pedidos [fase]` | Staff | Cualquiera | Lista de pedidos abiertos |
| `/mispedidos` | Todos | Cualquiera | Tus pedidos y su estado |
| `/panel` | Admin | Cualquiera | Vuelve a publicar el panel |

«Staff» = el rol `ROL_STAFF_ID` de `config.py`, o quien tenga el permiso *Gestionar servidor*.

## Instalación (10 minutos)

### 1. Crear el bot en Discord
1. Entra en <https://discord.com/developers/applications> → **New Application**.
2. En **Bot**: pulsa **Reset Token** y copia el token (no lo compartas con nadie).
3. En **Bot**, activa **MESSAGE CONTENT INTENT** (sirve para guardar las transcripciones).
4. En **OAuth2 → URL Generator** marca `bot` y `applications.commands`. En permisos marca **Administrator** (o, como mínimo: *Gestionar canales, Gestionar roles, Ver canales, Enviar mensajes, Gestionar mensajes, Insertar enlaces, Adjuntar archivos, Leer historial*).
5. Abre la URL generada e invita el bot a tu servidor.

### 2. Arrancarlo
1. Haz doble clic en **`iniciar.bat`**. La primera vez instala lo necesario y abre el archivo `.env`.
2. Pega tu token en `DISCORD_TOKEN=` y, si quieres que los comandos aparezcan al instante, el ID de tu servidor en `GUILD_ID=` (activa *Modo desarrollador* en Discord → clic derecho en el servidor → *Copiar ID*).
3. Guarda y vuelve a ejecutar `iniciar.bat`. Verás «Conectado como …».

### 3. Configurarlo en tu servidor
1. Pon los IDs de tus canales y categorías en `config.py` (ya están puestos los tuyos) y, si quieres, `ROL_STAFF_ID` y `CANAL_LOGS_ID`.
2. Asegúrate de que el rol del bot está **por encima** del rol de staff y de que puede ver las tres categorías y el canal del panel.
3. Arranca el bot: el panel con el botón **Iniciar pedido** se publica solo en `CANAL_PANEL_ID`.

## Personalizar

Preguntas y precios en `formulario.py` (está explicado dentro). Textos, IDs, estados y límites en `config.py`. Reinicia el bot (o haz `git push`) después de guardar.

> El bot solo funciona mientras `iniciar.bat` esté abierto. Para tenerlo encendido 24/7 necesitas un servidor o un hosting (VPS, Raspberry Pi, etc.).

---

## ☁️ Subirlo a GitHub y tenerlo 24/7 en Railway

> ⚠️ **El token nunca va a GitHub.** El archivo `.env` está en `.gitignore`, así que no se sube. En Railway el token se pone en *Variables*.

### Parte 1 — Subir el código a GitHub
1. Crea una cuenta en <https://github.com> (si no la tienes).
2. Arriba a la derecha: **+ → New repository**. Nombre: `bot-pedidos`. Márcalo como **Private**. **No** marques «Add a README». Pulsa **Create repository**.
3. Abre PowerShell **en la carpeta del bot** y ejecuta (solo la primera vez, con tu nombre y el email de GitHub):
   ```powershell
   git config --global user.name "Tu nombre"
   git config --global user.email "tu-email-de-github@ejemplo.com"
   ```
4. Después:
   ```powershell
   git init
   git add .
   git commit -m "Bot de pedidos con tickets"
   git branch -M main
   git remote add origin https://github.com/TU_USUARIO/bot-pedidos.git
   git push -u origin main
   ```
   La primera vez se abrirá una ventana para iniciar sesión en GitHub.
5. Recarga la página del repositorio: deben aparecer los archivos (y **no** `.env` ni `pedidos.db`).

Cada vez que cambies algo: `git add .` → `git commit -m "qué cambié"` → `git push`. Railway lo redesplegará solo.

### Parte 2 — Desplegarlo en Railway
1. Entra en <https://railway.com> e inicia sesión **con GitHub**.
2. **New Project → Deploy from GitHub repo** → elige `bot-pedidos` (si no aparece, pulsa *Configure GitHub App* y dale acceso a ese repositorio).
3. Abre el servicio → pestaña **Variables** → **New Variable** y añade:
   | Variable | Valor |
   |---|---|
   | `DISCORD_TOKEN` | tu token del bot |
   | `GUILD_ID` | el ID de tu servidor (opcional, recomendado) |
   | `DB_PATH` | `/data/pedidos.db` |
4. **Volumen para no perder los pedidos**: en el lienzo del proyecto, clic derecho sobre el servicio (o *Settings*) → **Attach Volume / Add Volume** → *Mount path*: `/data`. Sin esto, la base de datos se borra en cada despliegue.
5. Railway desplegará automáticamente. En **Deployments → View Logs** deberías ver `Conectado como …`.
6. No hace falta dominio ni puerto: es un bot, no una web.

Railway lee `railway.json` (comando de arranque y reinicio automático si falla) y `.python-version` (Python 3.12).

### Problemas típicos
- **«Falta el token» / «El token no es válido»** → revisa la variable `DISCORD_TOKEN` (sin espacios ni comillas).
- **«Activa MESSAGE CONTENT INTENT»** → portal de desarrolladores → Bot → activa el intent.
- **Los comandos `/` no aparecen** → pon `GUILD_ID`, o espera hasta 1 hora si no lo usas.
- **El bot responde dos veces** → lo tienes encendido a la vez en tu PC y en Railway. Cierra el de tu PC.
