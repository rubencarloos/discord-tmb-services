"""
Ajustes del bot de pedidos. Edita este archivo para cambiar IDs, textos, colores y estados.
Las preguntas del formulario y los precios están en formulario.py.
(El token NO va aquí: va en el archivo .env o en las variables de Railway)
"""

# ---------------------------------------------------------------------------
# IDs de tu servidor
# (En Discord: Ajustes > Avanzado > Modo desarrollador, y luego clic derecho > Copiar ID)
# ---------------------------------------------------------------------------

# Canal donde el bot publica el mensaje con el botón «Iniciar pedido».
# También vale el ID de un mensaje: el bot publica el panel en el canal de ese mensaje.
CANAL_PANEL_ID = 1577076859487780964

# Categoría donde se crea el canal privado del formulario: «orden-de-pedido-usuario»
CATEGORIA_FORMULARIO_ID = 1577064212327305238

# Categoría donde se crea la orden para negociar con el staff: «orden-de-pedido-0001-26»
CATEGORIA_SOLICITUDES_ID = 1577259740000419920

# Categoría donde se crea el pedido aceptado: «pedido-0001»
CATEGORIA_PEDIDOS_ID = 1577068179291771100

# Categoría del REGISTRO: al cerrar un pedido, su canal se mueve aquí tal cual, sin los clientes.
# 0 = en vez de archivarlo, el canal se borra.
CATEGORIA_REGISTRO_ID = 1577257129339785216

# Rol que atiende los pedidos (puede aceptar, rechazar, cambiar estados…).
# 0 = solo quienes tengan el permiso «Gestionar servidor» (administradores).
ROL_STAFF_ID = 0

# Canal privado donde se guardan registros y transcripciones. 0 = sin registros.
CANAL_LOGS_ID = 0

# ---------------------------------------------------------------------------
# Textos y comportamiento
# ---------------------------------------------------------------------------

COLOR_PRINCIPAL = 0x5865F2

PANEL_TITULO = "🛒 Haz tu pedido"
PANEL_DESCRIPCION = (
    "¿Quieres encargarnos un **mapa**, un **plugin** o un **texture pack**?\n\n"
    "Pulsa **Iniciar pedido**: se abrirá un canal privado con unas preguntas. "
    "Al terminar verás un resumen con el **coste aproximado** y podrás modificar "
    "lo que quieras antes de enviarlo."
)
PANEL_BOTON = "Iniciar pedido"

# Pedidos abiertos (en negociación o aceptados) que puede tener cada usuario a la vez
MAX_PEDIDOS_ABIERTOS = 2

# Segundos que espera el bot antes de borrar un canal que ya no se usa
SEGUNDOS_ANTES_DE_BORRAR = 10

# Avisar al cliente por mensaje privado (aceptado, rechazado, cambios de estado, cierre)
AVISAR_POR_MD = True

# Estados de un pedido aceptado: clave interna -> (emoji, nombre visible, color)
# El primero es el estado con el que empieza el pedido al aceptarlo.
ESTADOS = {
    "aceptado": ("🟠", "Aceptado", 0xE67E22),
    "en_proceso": ("🔵", "En proceso", 0x3498DB),
    "en_revision": ("🟣", "En revisión del cliente", 0x9B59B6),
    "completado": ("🟢", "Completado", 0x2ECC71),
    "cancelado": ("🔴", "Cancelado", 0xE74C3C),
}
ESTADO_INICIAL = next(iter(ESTADOS))
