# 📦 Bot de pedidos con tickets para Discord

Un usuario pulsa **«Hacer pedido»**, rellena un formulario y el bot le abre un **canal privado** (`pedido-0001`) solo para él y el staff. Ahí el staff puede reclamar el pedido, cambiar su estado y cerrarlo. Al cerrar, se guarda una transcripción y el canal se borra.

## Qué hace

- **Panel con botón** para hacer pedidos (sigue funcionando aunque reinicies el bot).
- **Formulario**: qué quiere, cantidad, detalles, presupuesto y para cuándo.
- **Canal privado por pedido**, numerado (`pedido-0001`, `pedido-0002`…).
- **Estados**: 🟡 Pendiente → 🟠 Aceptado → 🔵 En proceso → 🟢 Completado / 🔴 Cancelado (editables en `config.py`).
- **Reclamar**: un miembro del staff se asigna el pedido.
- **Cerrar** con confirmación → transcripción `.txt` al canal de logs y al cliente por MD.
- **Avisos por MD** al cliente cuando cambia el estado de su pedido.
- **Límite** de pedidos abiertos por usuario (2 por defecto).
- Todo se guarda en `pedidos.db` (SQLite), no hace falta instalar nada más.

## Comandos

| Comando | Quién | Qué hace |
|---|---|---|
| `/setup` | Admin | Configura canal del panel, categoría, rol de staff y canal de logs, y publica el panel |
| `/panel [canal]` | Admin | Vuelve a publicar el panel |
| `/pedidos [estado]` | Staff | Lista los pedidos abiertos (filtrables) |
| `/mispedidos` | Todos | Tus pedidos y su estado |
| `/cerrar [motivo]` | Cliente / staff | Cierra el pedido del canal actual |
| `/agregar @usuario` | Staff | Da acceso al pedido a otra persona |
| `/quitar @usuario` | Staff | Le quita el acceso |

Dentro de cada pedido también hay un **menú para cambiar el estado** y botones **Reclamar** y **Cerrar pedido**.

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
1. Crea una **categoría** (p. ej. «📦 Pedidos»), un **rol** para el staff y un canal privado de **logs**.
2. Asegúrate de que el rol del bot está **por encima** del rol de staff en la lista de roles.
3. Escribe `/setup` y elige el canal del panel, la categoría, el rol y el canal de logs.

¡Listo! El panel aparecerá en el canal que elegiste.

## Personalizar

Abre `config.py` para cambiar textos del panel, color, estados, límite de pedidos abiertos, si se avisa por MD, etc. Reinicia el bot después de guardar.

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
