"""Sistema de pedidos con tickets: panel, formulario, canales privados, estados y cierre."""

from __future__ import annotations

import asyncio
import io
import logging
from datetime import datetime
from typing import TYPE_CHECKING, Optional

import discord
from discord import app_commands
from discord.ext import commands

import config
from db import ahora

if TYPE_CHECKING:
    from bot import PedidosBot

log = logging.getLogger("pedidos")


# ======================================================================
# Utilidades
# ======================================================================

def info_estado(estado: str) -> tuple[str, str, int]:
    return config.ESTADOS.get(estado, ("⚪", estado, 0x95A5A6))


def texto_estado(estado: str) -> str:
    emoji, nombre, _ = info_estado(estado)
    return f"{emoji} {nombre}"


def num(p) -> str:
    return f"#{p['numero']:04d}"


def recortar(texto: str, maximo: int = 1024) -> str:
    return texto if len(texto) <= maximo else texto[: maximo - 1] + "…"


def embed_pedido(p) -> discord.Embed:
    _, _, color = info_estado(p["estado"])
    e = discord.Embed(
        title=f"📦 Pedido {num(p)}",
        color=color,
        timestamp=datetime.fromisoformat(p["creado"]),
    )
    e.add_field(name="Cliente", value=f"<@{p['user_id']}>")
    e.add_field(name="Estado", value=texto_estado(p["estado"]))
    e.add_field(name="Atendido por", value=f"<@{p['atendido_por']}>" if p["atendido_por"] else "Sin asignar")
    e.add_field(name="Producto", value=recortar(p["producto"]), inline=False)
    e.add_field(name="Cantidad", value=p["cantidad"] or "1")
    if p["presupuesto"]:
        e.add_field(name="Presupuesto", value=recortar(p["presupuesto"]))
    if p["fecha_limite"]:
        e.add_field(name="Para cuándo", value=recortar(p["fecha_limite"]))
    if p["detalles"]:
        e.add_field(name="Detalles", value=recortar(p["detalles"]), inline=False)
    e.set_footer(text="Pedido creado")
    return e


def embed_panel() -> discord.Embed:
    return discord.Embed(
        title=config.PANEL_TITULO,
        description=config.PANEL_DESCRIPCION,
        color=config.COLOR_PRINCIPAL,
    )


# ======================================================================
# Vistas (botones, menús y formularios)
# ======================================================================

class PedidoModal(discord.ui.Modal, title="Nuevo pedido"):
    producto = discord.ui.TextInput(
        label="¿Qué quieres pedir?", placeholder="Ej: Logo para mi canal", max_length=200
    )
    cantidad = discord.ui.TextInput(label="Cantidad", default="1", max_length=20)
    detalles = discord.ui.TextInput(
        label="Detalles",
        style=discord.TextStyle.paragraph,
        placeholder="Colores, tamaño, referencias, lo que necesitemos saber…",
        required=False,
        max_length=1000,
    )
    presupuesto = discord.ui.TextInput(label="Presupuesto (opcional)", required=False, max_length=50)
    fecha_limite = discord.ui.TextInput(
        label="¿Para cuándo lo necesitas? (opcional)", required=False, max_length=50
    )

    def __init__(self, cog: Tickets):
        super().__init__()
        self.cog = cog

    async def on_submit(self, interaction: discord.Interaction):
        await self.cog.crear_pedido(
            interaction,
            producto=self.producto.value.strip(),
            cantidad=self.cantidad.value.strip() or "1",
            detalles=self.detalles.value.strip() or None,
            presupuesto=self.presupuesto.value.strip() or None,
            fecha_limite=self.fecha_limite.value.strip() or None,
        )

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        log.exception("Error en el formulario de pedido", exc_info=error)
        await responder_error(interaction, "Ha ocurrido un error al crear tu pedido. Avisa a un administrador.")


class PanelView(discord.ui.View):
    """Botón público para abrir un pedido. Persistente: sigue funcionando tras reiniciar el bot."""

    def __init__(self, cog: Tickets):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(label=config.PANEL_BOTON, emoji="🛒", style=discord.ButtonStyle.success,
                       custom_id="pedidos:abrir")
    async def abrir(self, interaction: discord.Interaction, button: discord.ui.Button):
        cfg = self.cog.db.get_config(interaction.guild_id)
        if not cfg:
            return await interaction.response.send_message(
                "⚠️ El sistema de pedidos no está configurado. Un administrador debe usar `/setup`.",
                ephemeral=True,
            )
        abiertos = self.cog.db.abiertos_de_usuario(interaction.guild_id, interaction.user.id)
        if len(abiertos) >= config.MAX_PEDIDOS_ABIERTOS:
            canales = ", ".join(f"<#{p['channel_id']}>" for p in abiertos)
            return await interaction.response.send_message(
                f"Ya tienes {len(abiertos)} pedido(s) abierto(s): {canales}\n"
                "Espera a que se cierre alguno antes de abrir otro.",
                ephemeral=True,
            )
        await interaction.response.send_modal(PedidoModal(self.cog))


class TicketView(discord.ui.View):
    """Controles dentro de cada canal de pedido. Persistente."""

    def __init__(self, cog: Tickets):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.select(
        custom_id="pedidos:estado",
        placeholder="📋 Cambiar estado del pedido (staff)",
        row=0,
        options=[
            discord.SelectOption(label=nombre, value=clave, emoji=emoji)
            for clave, (emoji, nombre, _) in config.ESTADOS.items()
        ],
    )
    async def estado(self, interaction: discord.Interaction, select: discord.ui.Select):
        await self.cog.cambiar_estado(interaction, select.values[0])

    @discord.ui.button(label="Reclamar", emoji="✋", style=discord.ButtonStyle.primary,
                       custom_id="pedidos:reclamar", row=1)
    async def reclamar(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.cog.reclamar(interaction)

    @discord.ui.button(label="Cerrar pedido", emoji="🔒", style=discord.ButtonStyle.danger,
                       custom_id="pedidos:cerrar", row=1)
    async def cerrar(self, interaction: discord.Interaction, button: discord.ui.Button):
        p = self.cog.db.por_canal(interaction.channel_id)
        if not p:
            return await interaction.response.send_message("Este canal ya no es un pedido abierto.", ephemeral=True)
        if not self.cog.puede_cerrar(interaction.user, p):
            return await interaction.response.send_message(
                "Solo el cliente o el staff pueden cerrar este pedido.", ephemeral=True
            )
        await interaction.response.send_message(
            f"¿Seguro que quieres cerrar el pedido {num(p)}? Se guardará una copia y el canal se borrará.",
            view=ConfirmarCierre(self.cog),
            ephemeral=True,
        )


class ConfirmarCierre(discord.ui.View):
    def __init__(self, cog: Tickets):
        super().__init__(timeout=60)
        self.cog = cog

    @discord.ui.button(label="Sí, cerrar", style=discord.ButtonStyle.danger)
    async def si(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(content="🔒 Cerrando pedido…", view=None)
        await self.cog.cerrar_pedido(interaction.channel, interaction.user)

    @discord.ui.button(label="Cancelar", style=discord.ButtonStyle.secondary)
    async def no(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(content="Cierre cancelado.", view=None)


async def responder_error(interaction: discord.Interaction, mensaje: str):
    try:
        if interaction.response.is_done():
            await interaction.followup.send(f"❌ {mensaje}", ephemeral=True)
        else:
            await interaction.response.send_message(f"❌ {mensaje}", ephemeral=True)
    except discord.HTTPException:
        pass


# ======================================================================
# Cog principal
# ======================================================================

ESTADO_CHOICES = [
    app_commands.Choice(name=f"{emoji} {nombre}", value=clave)
    for clave, (emoji, nombre, _) in config.ESTADOS.items()
]


class Tickets(commands.Cog):
    def __init__(self, bot: PedidosBot):
        self.bot = bot
        self.db = bot.db
        self.panel_view = PanelView(self)
        self.ticket_view = TicketView(self)

    async def cog_load(self):
        # Registrar las vistas persistentes para que los botones funcionen tras reiniciar
        self.bot.add_view(self.panel_view)
        self.bot.add_view(self.ticket_view)

    # ---------------- Permisos ----------------
    def es_staff(self, member: discord.abc.User) -> bool:
        if not isinstance(member, discord.Member):
            return False
        if member.guild_permissions.manage_guild:
            return True
        cfg = self.db.get_config(member.guild.id)
        return bool(cfg and cfg["staff_role_id"] and member.get_role(cfg["staff_role_id"]))

    def puede_cerrar(self, member: discord.abc.User, p) -> bool:
        return member.id == p["user_id"] or self.es_staff(member)

    # ---------------- Registro (canal de logs) ----------------
    async def enviar_log(self, guild: discord.Guild, **kwargs):
        cfg = self.db.get_config(guild.id)
        if not cfg or not cfg["log_channel_id"]:
            return
        canal = guild.get_channel(cfg["log_channel_id"])
        if isinstance(canal, discord.TextChannel):
            try:
                await canal.send(allowed_mentions=discord.AllowedMentions.none(), **kwargs)
            except discord.HTTPException:
                log.warning("No pude escribir en el canal de logs de %s", guild.name)

    async def avisar_cliente(self, p, **kwargs):
        if not config.AVISAR_POR_MD:
            return
        try:
            user = self.bot.get_user(p["user_id"]) or await self.bot.fetch_user(p["user_id"])
            await user.send(**kwargs)
        except discord.HTTPException:
            pass  # El usuario tiene los MD cerrados

    # ---------------- Crear pedido ----------------
    async def crear_pedido(self, interaction: discord.Interaction, **datos):
        await interaction.response.defer(ephemeral=True, thinking=True)
        guild = interaction.guild
        user = interaction.user
        cfg = self.db.get_config(guild.id)
        if not cfg:
            return await interaction.followup.send("⚠️ El sistema no está configurado (`/setup`).", ephemeral=True)

        categoria = guild.get_channel(cfg["category_id"])
        if not isinstance(categoria, discord.CategoryChannel):
            categoria = None
        staff = guild.get_role(cfg["staff_role_id"]) if cfg["staff_role_id"] else None

        permisos_miembro = discord.PermissionOverwrite(
            view_channel=True, send_messages=True, read_message_history=True,
            attach_files=True, embed_links=True,
        )
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            user: permisos_miembro,
            guild.me: discord.PermissionOverwrite(
                view_channel=True, send_messages=True, read_message_history=True,
                attach_files=True, embed_links=True, manage_channels=True, manage_messages=True,
            ),
        }
        if staff:
            overwrites[staff] = discord.PermissionOverwrite(
                view_channel=True, send_messages=True, read_message_history=True,
                attach_files=True, embed_links=True, manage_messages=True,
            )

        numero = self.db.siguiente_numero(guild.id)
        try:
            canal = await guild.create_text_channel(
                name=f"pedido-{numero:04d}",
                category=categoria,
                overwrites=overwrites,
                topic=recortar(f"Pedido #{numero:04d} de {user} · {datos['producto']}", 1024),
                reason=f"Nuevo pedido de {user}",
            )
        except discord.Forbidden:
            return await interaction.followup.send(
                "❌ No tengo permisos para crear canales. Avisa a un administrador "
                "(necesito *Gestionar canales* y *Gestionar roles*).",
                ephemeral=True,
            )

        pedido_id = self.db.crear_pedido(
            guild_id=guild.id, numero=numero, user_id=user.id, channel_id=canal.id,
            estado=config.ESTADO_INICIAL, **datos,
        )
        p = self.db.obtener(pedido_id)

        menciones = user.mention + (f" {staff.mention}" if staff else "")
        mensaje = await canal.send(
            content=(
                f"{menciones}\n¡Gracias por tu pedido! El equipo lo revisará pronto. "
                "Puedes enviar aquí imágenes, referencias o cualquier detalle extra."
            ),
            embed=embed_pedido(p),
            view=self.ticket_view,
            allowed_mentions=discord.AllowedMentions(users=True, roles=True),
        )
        self.db.actualizar(pedido_id, message_id=mensaje.id)
        try:
            await mensaje.pin()
        except discord.HTTPException:
            pass

        await interaction.followup.send(f"✅ ¡Pedido creado! Síguelo aquí: {canal.mention}", ephemeral=True)

        e = embed_pedido(p)
        e.title = f"🆕 Nuevo pedido {num(p)}"
        e.add_field(name="Canal", value=canal.mention, inline=False)
        await self.enviar_log(guild, embed=e)

    # ---------------- Cambiar estado ----------------
    async def cambiar_estado(self, interaction: discord.Interaction, estado: str):
        p = self.db.por_canal(interaction.channel_id)
        if not p or not self.es_staff(interaction.user):
            # Reiniciamos el menú para que no se quede marcada la opción
            await interaction.response.edit_message(view=self.ticket_view)
            motivo = "Este canal ya no es un pedido abierto." if not p else "Solo el staff puede cambiar el estado."
            return await interaction.followup.send(motivo, ephemeral=True)

        if estado == p["estado"]:
            await interaction.response.edit_message(view=self.ticket_view)
            return await interaction.followup.send(f"El pedido ya está en {texto_estado(estado)}.", ephemeral=True)

        anterior = p["estado"]
        self.db.actualizar(p["id"], estado=estado)
        p = self.db.obtener(p["id"])
        await interaction.response.edit_message(embed=embed_pedido(p), view=self.ticket_view)
        await interaction.channel.send(
            f"{texto_estado(estado)} — estado actualizado por {interaction.user.mention}",
            allowed_mentions=discord.AllowedMentions.none(),
        )
        await self.avisar_cliente(
            p,
            embed=discord.Embed(
                title=f"📦 Tu pedido {num(p)} ha cambiado de estado",
                description=f"**{texto_estado(anterior)} → {texto_estado(estado)}**\n"
                            f"Producto: {recortar(p['producto'], 200)}\n"
                            f"Canal: <#{p['channel_id']}>",
                color=info_estado(estado)[2],
            ).set_footer(text=interaction.guild.name),
        )
        await self.enviar_log(
            interaction.guild,
            embed=discord.Embed(
                description=f"📋 Pedido {num(p)} (<#{p['channel_id']}>): "
                            f"{texto_estado(anterior)} → {texto_estado(estado)} por {interaction.user.mention}",
                color=info_estado(estado)[2],
            ),
        )

    # ---------------- Reclamar ----------------
    async def reclamar(self, interaction: discord.Interaction):
        p = self.db.por_canal(interaction.channel_id)
        if not p:
            return await interaction.response.send_message("Este canal ya no es un pedido abierto.", ephemeral=True)
        if not self.es_staff(interaction.user):
            return await interaction.response.send_message("Solo el staff puede reclamar pedidos.", ephemeral=True)

        if p["atendido_por"] and p["atendido_por"] != interaction.user.id:
            return await interaction.response.send_message(
                f"Este pedido ya lo atiende <@{p['atendido_por']}>.", ephemeral=True
            )

        if p["atendido_por"] == interaction.user.id:
            self.db.actualizar(p["id"], atendido_por=None)
            aviso = f"👋 {interaction.user.mention} ha dejado de atender este pedido."
        else:
            self.db.actualizar(p["id"], atendido_por=interaction.user.id)
            aviso = f"✋ {interaction.user.mention} se encarga de este pedido."

        p = self.db.obtener(p["id"])
        await interaction.response.edit_message(embed=embed_pedido(p), view=self.ticket_view)
        await interaction.channel.send(aviso, allowed_mentions=discord.AllowedMentions.none())

    # ---------------- Cerrar ----------------
    async def transcripcion(self, canal: discord.TextChannel, p) -> bytes:
        lineas = [
            f"Transcripción del pedido {num(p)}",
            f"Servidor: {canal.guild.name}",
            f"Cliente (ID): {p['user_id']}",
            f"Producto: {p['producto']}",
            f"Cantidad: {p['cantidad']}",
            f"Estado final: {info_estado(p['estado'])[1]}",
            f"Creado: {p['creado']}",
            "=" * 60,
            "",
        ]
        async for m in canal.history(limit=None, oldest_first=True):
            hora = m.created_at.strftime("%Y-%m-%d %H:%M")
            contenido = m.content
            if not contenido and m.embeds:
                emb = m.embeds[0]
                contenido = f"[embed] {emb.title or ''} {emb.description or ''}".strip()
            lineas.append(f"[{hora}] {m.author.display_name}: {contenido}")
            for adjunto in m.attachments:
                lineas.append(f"    📎 {adjunto.filename}: {adjunto.url}")
        return "\n".join(lineas).encode("utf-8")

    async def cerrar_pedido(self, canal: discord.abc.GuildChannel, cerrado_por: discord.abc.User,
                            motivo: Optional[str] = None):
        p = self.db.por_canal(canal.id)
        if not p:
            return
        self.db.actualizar(p["id"], cerrado=ahora())

        texto = f"🔒 Pedido cerrado por {cerrado_por.mention}."
        if motivo:
            texto += f"\n**Motivo:** {motivo}"
        texto += f"\nEl canal se borrará en {config.SEGUNDOS_ANTES_DE_BORRAR} segundos."
        await canal.send(texto, allowed_mentions=discord.AllowedMentions.none())

        datos = await self.transcripcion(canal, p)
        nombre_archivo = f"pedido-{p['numero']:04d}.txt"

        resumen = discord.Embed(
            title=f"🔒 Pedido {num(p)} cerrado",
            color=info_estado(p["estado"])[2],
        )
        resumen.add_field(name="Cliente", value=f"<@{p['user_id']}>")
        resumen.add_field(name="Cerrado por", value=cerrado_por.mention)
        resumen.add_field(name="Estado final", value=texto_estado(p["estado"]))
        resumen.add_field(name="Producto", value=recortar(p["producto"]), inline=False)
        if motivo:
            resumen.add_field(name="Motivo", value=recortar(motivo), inline=False)

        await self.enviar_log(canal.guild, embed=resumen,
                              file=discord.File(io.BytesIO(datos), filename=nombre_archivo))
        await self.avisar_cliente(
            p,
            content=f"Tu pedido {num(p)} en **{canal.guild.name}** se ha cerrado. Aquí tienes una copia de la conversación.",
            embed=resumen,
            file=discord.File(io.BytesIO(datos), filename=nombre_archivo),
        )

        await asyncio.sleep(config.SEGUNDOS_ANTES_DE_BORRAR)
        try:
            await canal.delete(reason=f"Pedido {num(p)} cerrado por {cerrado_por}")
        except discord.HTTPException:
            log.warning("No pude borrar el canal %s", canal.id)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, canal: discord.abc.GuildChannel):
        # Si alguien borra a mano un canal de pedido, lo marcamos como cerrado
        p = self.db.por_canal(canal.id)
        if p:
            self.db.actualizar(p["id"], cerrado=ahora())

    # ==================================================================
    # Comandos de barra (/)
    # ==================================================================

    @app_commands.command(name="setup", description="Configura el sistema de pedidos y publica el panel")
    @app_commands.describe(
        canal_panel="Canal donde se publicará el botón de pedidos",
        categoria="Categoría donde se crearán los canales de pedido",
        rol_staff="Rol que atiende los pedidos",
        canal_logs="Canal (privado) donde se registran los pedidos y las transcripciones",
    )
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def setup(self, interaction: discord.Interaction, canal_panel: discord.TextChannel,
                    categoria: discord.CategoryChannel, rol_staff: discord.Role,
                    canal_logs: Optional[discord.TextChannel] = None):
        self.db.set_config(interaction.guild_id, rol_staff.id, categoria.id, canal_logs.id if canal_logs else None)
        try:
            await canal_panel.send(embed=embed_panel(), view=self.panel_view)
        except discord.Forbidden:
            return await interaction.response.send_message(
                f"Configuración guardada, pero no puedo escribir en {canal_panel.mention}. "
                "Dame permisos ahí y usa `/panel`.",
                ephemeral=True,
            )
        await interaction.response.send_message(
            "✅ **Sistema de pedidos configurado**\n"
            f"• Panel: {canal_panel.mention}\n"
            f"• Categoría de pedidos: **{categoria.name}**\n"
            f"• Staff: {rol_staff.mention}\n"
            f"• Logs: {canal_logs.mention if canal_logs else 'ninguno'}",
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @app_commands.command(name="panel", description="Vuelve a publicar el panel de pedidos")
    @app_commands.describe(canal="Canal donde publicarlo (por defecto, este)")
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def panel(self, interaction: discord.Interaction, canal: Optional[discord.TextChannel] = None):
        if not self.db.get_config(interaction.guild_id):
            return await interaction.response.send_message("Primero usa `/setup`.", ephemeral=True)
        destino = canal or interaction.channel
        await destino.send(embed=embed_panel(), view=self.panel_view)
        await interaction.response.send_message(f"✅ Panel publicado en {destino.mention}.", ephemeral=True)

    @app_commands.command(name="pedidos", description="(Staff) Lista los pedidos abiertos")
    @app_commands.describe(estado="Filtrar por estado", incluir_cerrados="Mostrar también los cerrados")
    @app_commands.choices(estado=ESTADO_CHOICES)
    @app_commands.guild_only()
    async def pedidos(self, interaction: discord.Interaction, estado: Optional[app_commands.Choice[str]] = None,
                      incluir_cerrados: bool = False):
        if not self.es_staff(interaction.user):
            return await interaction.response.send_message("Solo el staff puede ver todos los pedidos.", ephemeral=True)
        filas = self.db.listar(interaction.guild_id, estado.value if estado else None, incluir_cerrados)
        if not filas:
            return await interaction.response.send_message("No hay pedidos que mostrar. 🎉", ephemeral=True)
        lineas = []
        for p in filas:
            donde = f"<#{p['channel_id']}>" if not p["cerrado"] else "*(cerrado)*"
            quien = f" · ✋ <@{p['atendido_por']}>" if p["atendido_por"] else ""
            lineas.append(
                f"**{num(p)}** {texto_estado(p['estado'])} · {recortar(p['producto'], 60)} · "
                f"<@{p['user_id']}> · {donde}{quien}"
            )
        e = discord.Embed(
            title=f"📋 Pedidos{' — ' + estado.name if estado else ''}",
            description=recortar("\n".join(lineas), 4096),
            color=config.COLOR_PRINCIPAL,
        )
        e.set_footer(text=f"Mostrando {len(filas)} (máx. 25)")
        await interaction.response.send_message(embed=e, ephemeral=True)

    @app_commands.command(name="mispedidos", description="Muestra tus últimos pedidos y su estado")
    @app_commands.guild_only()
    async def mispedidos(self, interaction: discord.Interaction):
        filas = self.db.de_usuario(interaction.guild_id, interaction.user.id)
        if not filas:
            return await interaction.response.send_message("Todavía no has hecho ningún pedido.", ephemeral=True)
        lineas = [
            f"**{num(p)}** {texto_estado(p['estado'])} · {recortar(p['producto'], 60)} · "
            + (f"<#{p['channel_id']}>" if not p["cerrado"] else "*cerrado*")
            for p in filas
        ]
        e = discord.Embed(title="📦 Tus pedidos", description="\n".join(lineas), color=config.COLOR_PRINCIPAL)
        await interaction.response.send_message(embed=e, ephemeral=True)

    @app_commands.command(name="cerrar", description="Cierra el pedido de este canal")
    @app_commands.describe(motivo="Motivo del cierre (opcional)")
    @app_commands.guild_only()
    async def cerrar(self, interaction: discord.Interaction, motivo: Optional[str] = None):
        p = self.db.por_canal(interaction.channel_id)
        if not p:
            return await interaction.response.send_message("Este canal no es un pedido abierto.", ephemeral=True)
        if not self.puede_cerrar(interaction.user, p):
            return await interaction.response.send_message("No puedes cerrar este pedido.", ephemeral=True)
        await interaction.response.send_message("🔒 Cerrando pedido…", ephemeral=True)
        await self.cerrar_pedido(interaction.channel, interaction.user, motivo)

    @app_commands.command(name="agregar", description="(Staff) Añade a alguien al pedido de este canal")
    @app_commands.describe(usuario="Usuario que podrá ver y escribir en el pedido")
    @app_commands.guild_only()
    async def agregar(self, interaction: discord.Interaction, usuario: discord.Member):
        if not self.db.por_canal(interaction.channel_id):
            return await interaction.response.send_message("Este canal no es un pedido abierto.", ephemeral=True)
        if not self.es_staff(interaction.user):
            return await interaction.response.send_message("Solo el staff puede añadir personas.", ephemeral=True)
        await interaction.channel.set_permissions(
            usuario, view_channel=True, send_messages=True, read_message_history=True,
            attach_files=True, embed_links=True,
        )
        await interaction.response.send_message(f"➕ {usuario.mention} se ha añadido al pedido.")

    @app_commands.command(name="quitar", description="(Staff) Quita a alguien del pedido de este canal")
    @app_commands.describe(usuario="Usuario que dejará de ver el pedido")
    @app_commands.guild_only()
    async def quitar(self, interaction: discord.Interaction, usuario: discord.Member):
        p = self.db.por_canal(interaction.channel_id)
        if not p:
            return await interaction.response.send_message("Este canal no es un pedido abierto.", ephemeral=True)
        if not self.es_staff(interaction.user):
            return await interaction.response.send_message("Solo el staff puede quitar personas.", ephemeral=True)
        if usuario.id == p["user_id"]:
            return await interaction.response.send_message("No puedes quitar al cliente de su propio pedido.",
                                                           ephemeral=True)
        await interaction.channel.set_permissions(usuario, overwrite=None)
        await interaction.response.send_message(f"➖ {usuario.mention} ya no tiene acceso a este pedido.",
                                                allowed_mentions=discord.AllowedMentions.none())

    async def cog_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        original = getattr(error, "original", error)
        if isinstance(original, discord.Forbidden):
            return await responder_error(interaction, "Me faltan permisos para hacer eso.")
        log.exception("Error en comando /%s", interaction.command and interaction.command.name, exc_info=error)
        await responder_error(interaction, "Ha ocurrido un error inesperado.")
