"""
Ajustes del bot de pedidos. Edita este archivo para cambiar textos, colores y estados.
(El token NO va aquí: va en el archivo .env)
"""

# Color principal de los mensajes (formato hexadecimal 0xRRGGBB)
COLOR_PRINCIPAL = 0x5865F2

# --- Panel de pedidos (el mensaje con el botón) ---
PANEL_TITULO = "🛒 Haz tu pedido"
PANEL_DESCRIPCION = (
    "¿Quieres encargarnos algo? Pulsa el botón de abajo y rellena el formulario.\n\n"
    "Se abrirá un **canal privado** solo para ti y el equipo, donde podrás "
    "seguir el estado de tu pedido, enviar imágenes y resolver dudas."
)
PANEL_BOTON = "Hacer pedido"

# Cuántos pedidos abiertos puede tener a la vez cada usuario
MAX_PEDIDOS_ABIERTOS = 2

# Segundos que espera el bot antes de borrar el canal al cerrar un pedido
SEGUNDOS_ANTES_DE_BORRAR = 5

# Avisar al cliente por mensaje privado cuando cambia el estado o se cierra su pedido
AVISAR_POR_MD = True

# Estados posibles: clave interna -> (emoji, nombre visible, color)
# Puedes añadir, quitar o renombrar estados. El primero es el estado inicial.
ESTADOS = {
    "pendiente": ("🟡", "Pendiente", 0xF1C40F),
    "aceptado": ("🟠", "Aceptado", 0xE67E22),
    "en_proceso": ("🔵", "En proceso", 0x3498DB),
    "completado": ("🟢", "Completado", 0x2ECC71),
    "cancelado": ("🔴", "Cancelado", 0xE74C3C),
}
ESTADO_INICIAL = next(iter(ESTADOS))
