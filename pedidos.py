"""
Sistema de pedidos:

  1. Panel con botón «Iniciar pedido»
  2. Canal privado «orden-de-pedido-usuario» con el formulario (servicios → preguntas → resumen)
  3. «Solicitar pedido» → canal «orden-de-pedido-0001-26» para negociar con el staff
  4. /aceptarpedido → canal «pedido-0001»   ·   /rechazarpedido → se avisa al cliente y se borra
"""

from __future__ import annotations

import asyncio
import io
import logging
import re
from datetime import datetime
from typing import TYPE_CHECKING, Optional

import discord
from discord import app_commands
from discord.ext import commands

import config
import formulario as F
from db import ahora

if TYPE_CHECKING:
    from bot import PedidosBot

log = logging.getLogger("pedidos")

ID_BOTON_PANEL = "pedidos:iniciar"
PREFIJO_FORM = "f:"  # custom_id de los botones/menús del formulario


# ======================================================================
# Utilidades
# ======================================================================

def recortar(texto, maximo: int = 1024) -> str:
    texto = str(texto)
    return texto if len(texto) <= maximo else texto[: maximo - 1] + "…"


def info_estado(estado) -> tuple[str, str, int]:
    return config.ESTADOS.get(estado, ("⚪", estado or "—", 0x95A5A6))


def texto_estado(p) -> str:
    if p["fase"] == "solicitud":
        return "🕓 En negociación"
    if p["fase"] == "rechazado":
        return "❌ Rechazado"
    emoji, nombre, _ = info_estado(p["estado"])
    return f"{emoji} {nombre}"


def color_pedido(p) -> int:
    if p["fase"] == "solicitud":
        return config.COLOR_PRINCIPAL
    if p["fase"] == "rechazado":
        return 0xE74C3C
    return info_estado(p["estado"])[2]


def num(p) -> str:
    return f"{p['numero']:04d}/{p['anio'] % 100:02d}"


def slug(texto: str) -> str:
    return re.sub(r"[^a-z0-9_-]+", "", texto.lower())[:70]


def nombres_servicios(servicios) -> str:
    return ", ".join(F.SERVICIOS[s]["nombre"] for s in F.ordenar_servicios(servicios)) or "—"


def respuestas_visibles(servicios, respuestas) -> list[tuple[str, str]]:
    """(título, texto) de cada respuesta que el cliente ha escrito, en orden. Se omiten las que saltó."""
    filas = []
    for clave in F.lista_preguntas(servicios):
        r = respuestas.get(clave)
        if r in (None, "", []):
            continue
        q = F.pregunta(clave)
        emoji, nombre = F.nombre_seccion(F.seccion_de(clave))
        titulo = f"{emoji} {F.etiqueta(q)}" if F.seccion_de(clave) == F.GENERAL else f"{emoji} {nombre} · {F.etiqueta(q)}"
        filas.append((titulo, F.texto_respuesta(q, r)))
    return filas


def anadir_resumen(e: discord.Embed, servicios, respuestas, precio_final=None) -> bool:
    """Añade al embed lo que ha escrito el cliente y el coste. Devuelve True si tuvo que recortar algún texto."""
    filas = respuestas_visibles(servicios, respuestas)
    # Un embed admite 6000 caracteres en total: repartimos el espacio entre las respuestas
    limite = min(1024, 4200 // max(len(filas), 1))
    recortado = False
    for titulo, texto in filas:
        recortado |= len(texto) > limite
        e.add_field(name=recortar(titulo, 256), value=recortar(texto, limite), inline=False)
    e.add_field(name="💰 Coste aproximado", value=f"**{F.fmt(F.total(servicios, respuestas))}**", inline=True)
    if precio_final:
        e.add_field(name="🤝 Precio acordado", value=f"**{recortar(precio_final, 200)}**", inline=True)
    return recortado


def texto_detalles(p) -> bytes:
    """Todo lo que escribió el cliente, sin recortar (se adjunta si no cabe en el mensaje)."""
    lineas = [f"Orden de pedido {num(p)}", f"Servicios: {nombres_servicios(p['servicios'])}", ""]
    for titulo, texto in respuestas_visibles(p["servicios"], p["respuestas"]):
        lineas += [titulo, texto, ""]
    lineas.append(f"Coste aproximado: {F.fmt(p['coste'])}")
    return "\n".join(lineas).encode("utf-8")


def embed_pedido(p) -> discord.Embed:
    if p["fase"] == "aceptado":
        titulo = f"📦 Pedido {num(p)}"
        texto = ("Este pedido está cerrado." if p["cerrado"] else
                 "Tu pedido está en marcha. Te mantendremos informado del progreso en este canal.")
    else:
        titulo = f"📋 Orden de pedido {num(p)}"
        texto = ("Hemos recibido tu solicitud y un miembro del equipo la revisará lo antes posible.\n"
                 "Puedes usar este canal para añadir cualquier detalle, referencia o archivo.")
    e = discord.Embed(title=titulo, description=texto, color=color_pedido(p),
                      timestamp=datetime.fromisoformat(p["creado"]))
    e.add_field(name="Cliente", value=f"<@{p['user_id']}>")
    e.add_field(name="Servicios", value=nombres_servicios(p["servicios"]))
    if p["fase"] == "aceptado":
        e.add_field(name="Estado", value=texto_estado(p))
        e.add_field(name="Atendido por", value=f"<@{p['atendido_por']}>" if p["atendido_por"] else "Sin asignar")
    anadir_resumen(e, p["servicios"], p["respuestas"], p["precio_final"])
    e.set_footer(text="Solicitado")
    return e


def embed_panel() -> discord.Embed:
    return discord.Embed(title=config.PANEL_TITULO, description=config.PANEL_DESCRIPCION, color=config.COLOR_PRINCIPAL)


def boton(label, custom_id, style=discord.ButtonStyle.secondary, emoji=None, row=None, disabled=False):
    return discord.ui.Button(label=label, custom_id=custom_id, style=style, emoji=emoji, row=row, disabled=disabled)


async def responder_error(interaction: discord.Interaction, mensaje: str):
    try:
        if interaction.response.is_done():
            await interaction.followup.send(f"❌ {mensaje}", ephemeral=True)
        else:
            await interaction.response.send_message(f"❌ {mensaje}", ephemeral=True)
    except discord.HTTPException:
        pass


# ======================================================================
# Pantallas del formulario (se guardan en la base de datos, así que
# siguen funcionando aunque el bot se reinicie a mitad)
# ======================================================================

Pantalla = tuple[Optional[str], Optional[discord.Embed], discord.ui.View]


def pantalla(b) -> Pantalla:
    servicios, respuestas, editando = b["servicios"], b["respuestas"], b["editando"]
    if editando == "servicios" or not servicios:
        return pantalla_servicios(b)
    if editando and F.pregunta(editando) and editando in F.lista_preguntas(servicios):
        return pantalla_pregunta(b, editando)
    pendiente = F.primera_pendiente(servicios, respuestas)
    if pendiente:
        return pantalla_pregunta(b, pendiente)
    return pantalla_resumen(b)


def pantalla_servicios(b) -> Pantalla:
    seleccion = b["seleccion"] or b["servicios"]
    e = discord.Embed(
        title="¿Qué servicio deseas contratar?",
        description="Elige **uno o varios** servicios en el menú y pulsa **Continuar**.",
        color=config.COLOR_PRINCIPAL,
    )
    v = discord.ui.View(timeout=60)
    v.add_item(discord.ui.Select(
        custom_id=f"{PREFIJO_FORM}serv",
        placeholder="Selecciona uno o varios servicios",
        min_values=1,
        max_values=len(F.SERVICIOS),
        options=[
            discord.SelectOption(label=s["nombre"], value=k, emoji=s.get("emoji"),
                                 description=s.get("descripcion") or None, default=k in seleccion)
            for k, s in F.SERVICIOS.items()
        ],
        row=0,
    ))
    v.add_item(boton("Continuar", f"{PREFIJO_FORM}serv_ok", discord.ButtonStyle.success, "➡️", 1, not seleccion))
    v.add_item(boton("Cancelar pedido", f"{PREFIJO_FORM}cancel", discord.ButtonStyle.danger, "🗑️", 1))
    return None, e, v


def pantalla_pregunta(b, clave: str) -> Pantalla:
    q = F.pregunta(clave)
    lista = F.lista_preguntas(b["servicios"])
    emoji, seccion = F.nombre_seccion(F.seccion_de(clave))
    actual = b["respuestas"].get(clave)

    e = discord.Embed(title=f"{emoji} {seccion}", description=f"### {q['pregunta']}", color=config.COLOR_PRINCIPAL)
    if q["tipo"] == "texto" and q.get("opcional"):
        e.description += "\n*Esta pregunta es opcional.*"
    if clave in b["respuestas"]:
        e.add_field(name="Respuesta actual", value=recortar(F.texto_respuesta(q, actual)))
    e.set_footer(text=f"Pregunta {lista.index(clave) + 1} de {len(lista)}")

    v = discord.ui.View(timeout=60)
    if q["tipo"] in ("opcion", "multiple"):
        elegidas = actual if isinstance(actual, list) else [actual]
        v.add_item(discord.ui.Select(
            custom_id=f"{PREFIJO_FORM}r:{clave}",
            placeholder="Elige una opción" if q["tipo"] == "opcion" else "Elige una o varias opciones",
            min_values=1,
            max_values=1 if q["tipo"] == "opcion" else len(q["opciones"]),
            options=[
                discord.SelectOption(
                    label=o["texto"], value=str(i), emoji=o.get("emoji"),
                    description=f"+{F.fmt(o['precio'])}" if o.get("precio") else None,
                    default=o["texto"] in elegidas,
                )
                for i, o in enumerate(q["opciones"])
            ],
            row=0,
        ))
    else:
        v.add_item(boton("Responder", f"{PREFIJO_FORM}t:{clave}", discord.ButtonStyle.primary, "✍️", 0))
        if q.get("opcional"):
            v.add_item(boton("Saltar", f"{PREFIJO_FORM}s:{clave}", discord.ButtonStyle.secondary, "⏭️", 0))
    v.add_item(boton("Atrás", f"{PREFIJO_FORM}back:{clave}", discord.ButtonStyle.secondary, "⬅️", 1))
    v.add_item(boton("Cancelar pedido", f"{PREFIJO_FORM}cancel", discord.ButtonStyle.danger, "🗑️", 1))
    return None, e, v


def pantalla_resumen(b) -> Pantalla:
    e = discord.Embed(title="📋 Resumen de tu pedido", description="**Tu pedido contiene:**", color=config.COLOR_PRINCIPAL)
    anadir_resumen(e, b["servicios"], b["respuestas"])

    opciones = [discord.SelectOption(label="Servicios elegidos", value="servicios", emoji="🧩",
                                     description=recortar(nombres_servicios(b["servicios"]), 100))]
    for clave in F.lista_preguntas(b["servicios"])[:24]:
        q = F.pregunta(clave)
        emoji, _ = F.nombre_seccion(F.seccion_de(clave))
        opciones.append(discord.SelectOption(
            label=recortar(F.etiqueta(q), 100), value=clave, emoji=emoji,
            description=recortar(F.texto_respuesta(q, b["respuestas"].get(clave)), 100),
        ))

    v = discord.ui.View(timeout=60)
    v.add_item(discord.ui.Select(custom_id=f"{PREFIJO_FORM}mod", placeholder="✏️ Elige qué quieres modificar",
                                 options=opciones, row=0))
    v.add_item(boton("Solicitar pedido", f"{PREFIJO_FORM}pedir", discord.ButtonStyle.success, "✅", 1))
    v.add_item(boton("Cancelar pedido", f"{PREFIJO_FORM}cancel", discord.ButtonStyle.danger, "🗑️", 1))
    contenido = ("**¿Quieres modificar tu pedido?** Elige en el menú qué quieres cambiar, "
                 "o pulsa **Solicitar pedido** si está todo bien.")
    return contenido, e, v


def pantalla_cancelar() -> Pantalla:
    v = discord.ui.View(timeout=60)
    v.add_item(boton("Sí, cancelar", f"{PREFIJO_FORM}cancel_si", discord.ButtonStyle.danger, "🗑️"))
    v.add_item(boton("No, volver", f"{PREFIJO_FORM}cancel_no", discord.ButtonStyle.secondary, "↩️"))
    return "**¿Seguro que quieres cancelar el pedido?** Se borrará este canal y lo que hayas respondido.", None, v


# ======================================================================
# Ventanas emergentes (modals)
# ======================================================================

class RespuestaModal(discord.ui.Modal):
    def __init__(self, cog: Pedidos, clave: str, actual: Optional[str]):
        q = F.pregunta(clave)
        _, seccion = F.nombre_seccion(F.seccion_de(clave))
        super().__init__(title=recortar(seccion, 45), timeout=900)
        self.cog, self.clave = cog, clave
        self.campo = discord.ui.TextInput(
            label=recortar(F.etiqueta(q), 45),
            style=discord.TextStyle.paragraph if q.get("largo") else discord.TextStyle.short,
            required=not q.get("opcional"),
            default=actual or None,
            max_length=1000 if q.get("largo") else 200,
            placeholder=recortar(q["placeholder"], 100) if q.get("placeholder") else None,
        )
        self.add_item(self.campo)

    async def on_submit(self, interaction: discord.Interaction):
        await self.cog.guardar_respuesta(interaction, self.clave, self.campo.value.strip())

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        log.exception("Error en la respuesta de texto", exc_info=error)
        await responder_error(interaction, "No se pudo guardar tu respuesta. Inténtalo otra vez.")


class MotivoRechazoModal(discord.ui.Modal, title="Rechazar pedido"):
    motivo = discord.ui.TextInput(
        label="Motivo del rechazo",
        style=discord.TextStyle.paragraph,
        max_length=1000,
        placeholder="Se le enviará al cliente: «Su pedido ha sido rechazado por: …»",
    )

    def __init__(self, cog: Pedidos, pedido_id: int):
        super().__init__()
        self.cog, self.pedido_id = cog, pedido_id

    async def on_submit(self, interaction: discord.Interaction):
        await self.cog.rechazar(interaction, self.pedido_id, self.motivo.value.strip())

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        log.exception("Error al rechazar", exc_info=error)
        await responder_error(interaction, "No se pudo rechazar el pedido.")


# ======================================================================
# Vistas persistentes (siguen funcionando tras reiniciar el bot)
# ======================================================================

class PanelView(discord.ui.View):
    def __init__(self, cog: Pedidos):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(label=config.PANEL_BOTON, emoji="🛒", style=discord.ButtonStyle.success, custom_id=ID_BOTON_PANEL)
    async def iniciar(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.cog.iniciar_borrador(interaction)


class TicketView(discord.ui.View):
    """Controles dentro del canal «pedido-0001» (pedido aceptado)."""

    def __init__(self, cog: Pedidos):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.select(
        custom_id="pedidos:estado",
        placeholder="📋 Cambiar estado del pedido (staff)",
        row=0,
        options=[discord.SelectOption(label=n, value=k, emoji=em) for k, (em, n, _) in config.ESTADOS.items()],
    )
    async def estado(self, interaction: discord.Interaction, select: discord.ui.Select):
        await self.cog.cambiar_estado(interaction, select.values[0])

    @discord.ui.button(label="Reclamar", emoji="✋", style=discord.ButtonStyle.primary, custom_id="pedidos:reclamar", row=1)
    async def reclamar(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.cog.reclamar(interaction)

    @discord.ui.button(label="Cerrar pedido", emoji="🔒", style=discord.ButtonStyle.danger, custom_id="pedidos:cerrar", row=1)
    async def cerrar(self, interaction: discord.Interaction, button: discord.ui.Button):
        p = self.cog.db.por_canal(interaction.channel_id)
        if not p:
            return await interaction.response.send_message("Este canal ya no es un pedido abierto.", ephemeral=True)
        if not self.cog.puede_cerrar(interaction.user, p):
            return await interaction.response.send_message("Solo el cliente o el staff pueden cerrar este pedido.", ephemeral=True)
        await interaction.response.send_message(
            f"¿Seguro que quieres cerrar el pedido {num(p)}? "
            + ("El canal pasará al registro y el cliente dejará de verlo." if config.CATEGORIA_REGISTRO_ID
               else "Se guardará una copia y el canal se borrará."),
            view=ConfirmarCierre(self.cog), ephemeral=True,
        )


class ConfirmarCierre(discord.ui.View):
    def __init__(self, cog: Pedidos):
        super().__init__(timeout=60)
        self.cog = cog

    @discord.ui.button(label="Sí, cerrar", style=discord.ButtonStyle.danger)
    async def si(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(content="🔒 Cerrando pedido…", view=None)
        await self.cog.cerrar_pedido(interaction.channel, interaction.user)

    @discord.ui.button(label="Cancelar", style=discord.ButtonStyle.secondary)
    async def no(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(content="Cierre cancelado.", view=None)


# ======================================================================
# Cog principal
# ======================================================================

class Pedidos(commands.Cog):
    def __init__(self, bot: PedidosBot):
        self.bot = bot
        self.db = bot.db
        self.panel_view = PanelView(self)
        self.ticket_view = TicketView(self)
        self._listo = False

    async def cog_load(self):
        self.bot.add_view(self.panel_view)
        self.bot.add_view(self.ticket_view)

    # ---------------- Permisos y ayudas ----------------
    def es_staff(self, member) -> bool:
        if not isinstance(member, discord.Member):
            return False
        if member.guild_permissions.manage_guild:
            return True
        return bool(config.ROL_STAFF_ID and member.get_role(config.ROL_STAFF_ID))

    def puede_cerrar(self, member, p) -> bool:
        return member.id == p["user_id"] or self.es_staff(member)

    def rol_staff(self, guild: discord.Guild) -> Optional[discord.Role]:
        return guild.get_role(config.ROL_STAFF_ID) if config.ROL_STAFF_ID else None

    def permisos_ticket(self, guild: discord.Guild, cliente: discord.abc.Snowflake, staff: Optional[discord.Role]):
        escribir = dict(view_channel=True, send_messages=True, read_message_history=True,
                        attach_files=True, embed_links=True)
        ow = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            cliente: discord.PermissionOverwrite(**escribir),
            guild.me: discord.PermissionOverwrite(**escribir, manage_channels=True, manage_messages=True),
        }
        if staff:
            ow[staff] = discord.PermissionOverwrite(**escribir, manage_messages=True)
        return ow

    async def enviar_log(self, **kwargs):
        if not config.CANAL_LOGS_ID:
            return
        canal = self.bot.get_channel(config.CANAL_LOGS_ID)
        if isinstance(canal, discord.TextChannel):
            try:
                await canal.send(allowed_mentions=discord.AllowedMentions.none(), **kwargs)
            except discord.HTTPException:
                log.warning("No pude escribir en el canal de logs")

    async def avisar_cliente(self, user_id: int, **kwargs):
        if not config.AVISAR_POR_MD:
            return
        try:
            user = self.bot.get_user(user_id) or await self.bot.fetch_user(user_id)
            await user.send(**kwargs)
        except discord.HTTPException:
            pass  # MD cerrados

    async def borrar_canal_luego(self, canal, motivo: str):
        await asyncio.sleep(config.SEGUNDOS_ANTES_DE_BORRAR)
        try:
            await canal.delete(reason=motivo)
        except discord.HTTPException:
            log.warning("No pude borrar el canal %s", getattr(canal, "id", "?"))

    # ---------------- Arranque: comprobar IDs y publicar el panel ----------------
    @commands.Cog.listener()
    async def on_ready(self):
        if self._listo:
            return
        self._listo = True
        for nombre, cid in [
            ("CATEGORIA_FORMULARIO_ID", config.CATEGORIA_FORMULARIO_ID),
            ("CATEGORIA_SOLICITUDES_ID", config.CATEGORIA_SOLICITUDES_ID),
            ("CATEGORIA_PEDIDOS_ID", config.CATEGORIA_PEDIDOS_ID),
            ("CATEGORIA_REGISTRO_ID", config.CATEGORIA_REGISTRO_ID),
        ]:
            if cid and not isinstance(self.bot.get_channel(cid), discord.CategoryChannel):
                log.warning("⚠️  %s (%s) no es una categoría que el bot pueda ver. Revisa config.py y los permisos.",
                            nombre, cid)
        try:
            await self.asegurar_panel()
        except discord.HTTPException:
            log.exception("No pude publicar el panel")

    async def canal_panel(self):
        """Dónde va el panel. CANAL_PANEL_ID puede ser el ID de un canal o el de un mensaje de ese canal."""
        cid = config.CANAL_PANEL_ID
        resuelto = self.db.ajuste("panel_canal_resuelto")  # "idconfig:idcanal", para no buscar en cada arranque
        if resuelto and resuelto.startswith(f"{cid}:"):
            canal = self.bot.get_channel(int(resuelto.partition(":")[2]))
            if canal:
                return canal

        canal = self.bot.get_channel(cid)
        if canal is None:
            try:
                canal = await self.bot.fetch_channel(cid)
            except discord.Forbidden:
                log.warning("⚠️  CANAL_PANEL_ID (%s): el canal existe pero el bot no tiene acceso. "
                            "Dale «Ver canal», «Enviar mensajes» e «Insertar enlaces» en ese canal.", cid)
                return None
            except discord.HTTPException:
                canal = None

        if canal is not None:
            if not isinstance(canal, (discord.TextChannel, discord.Thread, discord.VoiceChannel)):
                log.warning("⚠️  CANAL_PANEL_ID (%s) es «%s», de tipo %s: ahí no se pueden enviar mensajes. "
                            "Usa un canal de texto normal.", cid, canal.name, type(canal).__name__)
                return None
        else:
            # No es un canal: ¿es el ID de un mensaje? Lo buscamos y usamos el canal donde está.
            for guild in self.bot.guilds:
                for ch in guild.text_channels:
                    permisos = ch.permissions_for(guild.me)
                    if not (permisos.view_channel and permisos.read_message_history):
                        continue
                    try:
                        await ch.fetch_message(cid)
                    except discord.HTTPException:
                        continue
                    log.info("CANAL_PANEL_ID (%s) es un mensaje de #%s: publico el panel en ese canal.", cid, ch.name)
                    canal = ch
                    break
                if canal:
                    break
            if canal is None:
                log.warning("⚠️  CANAL_PANEL_ID (%s) no es ningún canal ni mensaje que el bot pueda ver. "
                            "Copia el ID del CANAL (clic derecho en su nombre → Copiar ID del canal) "
                            "y comprueba que el bot puede verlo.", cid)
                return None

        permisos = canal.permissions_for(canal.guild.me)
        faltan = [n for n, ok in [("Ver canal", permisos.view_channel), ("Enviar mensajes", permisos.send_messages),
                                  ("Insertar enlaces", permisos.embed_links),
                                  ("Leer el historial", permisos.read_message_history)] if not ok]
        if faltan:
            log.warning("⚠️  En #%s al bot le faltan permisos: %s.", canal.name, ", ".join(faltan))
            return None
        self.db.set_ajuste("panel_canal_resuelto", f"{cid}:{canal.id}")
        return canal

    async def asegurar_panel(self, forzar: bool = False) -> Optional[discord.Message]:
        """Publica el panel en CANAL_PANEL_ID, o actualiza el que ya existe (sin duplicarlo)."""
        canal = await self.canal_panel()
        if canal is None:
            return None
        msg = None
        guardado = self.db.ajuste("panel_message_id")
        if guardado:
            try:
                msg = await canal.fetch_message(int(guardado))
            except discord.HTTPException:
                msg = None
        if msg is None:
            async for m in canal.history(limit=50):
                if m.author.id == self.bot.user.id and any(
                    getattr(c, "custom_id", None) == ID_BOTON_PANEL
                    for fila in m.components for c in getattr(fila, "children", [])
                ):
                    msg = m
                    break
        if msg and forzar:
            try:
                await msg.delete()
            except discord.HTTPException:
                pass
            msg = None
        if msg:
            await msg.edit(embed=embed_panel(), view=self.panel_view)
        else:
            msg = await canal.send(embed=embed_panel(), view=self.panel_view)
            log.info("Panel publicado en #%s", canal.name)
        self.db.set_ajuste("panel_message_id", msg.id)
        return msg

    # ==================================================================
    # 1. Iniciar pedido → canal privado con el formulario
    # ==================================================================
    async def iniciar_borrador(self, interaction: discord.Interaction):
        user, guild = interaction.user, interaction.guild
        b = self.db.borrador_de_usuario(user.id)
        if b:
            canal = guild.get_channel(b["channel_id"])
            if canal:
                return await interaction.response.send_message(
                    f"Ya tienes un pedido a medias: {canal.mention}", ephemeral=True)
            self.db.borrar_borrador(user.id)

        abiertos = self.db.abiertos_de_usuario(user.id)
        if len(abiertos) >= config.MAX_PEDIDOS_ABIERTOS:
            return await interaction.response.send_message(
                f"Ya tienes {len(abiertos)} pedido(s) abierto(s) "
                f"({', '.join(num(p) for p in abiertos)}). Espera a que se cierre alguno.",
                ephemeral=True,
            )

        categoria = guild.get_channel(config.CATEGORIA_FORMULARIO_ID)
        if not isinstance(categoria, discord.CategoryChannel):
            return await interaction.response.send_message(
                "⚠️ El sistema de pedidos no está bien configurado. Avisa a un administrador.", ephemeral=True)

        await interaction.response.defer(ephemeral=True, thinking=True)
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            # El cliente ve el canal y usa los botones, pero no escribe (así el formulario queda limpio)
            user: discord.PermissionOverwrite(view_channel=True, read_message_history=True, send_messages=False),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True,
                                                  embed_links=True, manage_channels=True, manage_messages=True),
        }
        try:
            canal = await guild.create_text_channel(
                name=f"orden-de-pedido-{slug(user.name) or user.id}",
                category=categoria, overwrites=overwrites, reason=f"Formulario de pedido de {user}",
            )
        except discord.Forbidden:
            return await interaction.followup.send(
                "❌ No tengo permisos para crear canales. Avisa a un administrador.", ephemeral=True)

        self.db.crear_borrador(user.id, canal.id)
        await canal.send(
            f"👋 ¡Hola {user.mention}! Responde a estas preguntas para preparar tu pedido.\n"
            "Al final verás un resumen con el coste aproximado y podrás cambiar lo que quieras antes de enviarlo."
        )
        contenido, embed, view = pantalla(self.db.borrador_de_usuario(user.id))
        await canal.send(content=contenido, embed=embed, view=view)
        await interaction.followup.send(f"📝 Tu formulario de pedido está aquí: {canal.mention}", ephemeral=True)

    # ---------------- Botones y menús del formulario ----------------
    @commands.Cog.listener()
    async def on_interaction(self, interaction: discord.Interaction):
        if interaction.type != discord.InteractionType.component:
            return
        cid = (interaction.data or {}).get("custom_id", "")
        if not cid.startswith(PREFIJO_FORM):
            return
        try:
            await self.manejar_formulario(interaction, cid[len(PREFIJO_FORM):])
        except Exception:
            log.exception("Error en el formulario (%s)", cid)
            await responder_error(interaction, "Ha ocurrido un error. Inténtalo otra vez.")

    async def mostrar(self, interaction: discord.Interaction, b, aviso: Optional[str] = None):
        contenido, embed, view = pantalla(b)
        if aviso:
            contenido = f"{aviso}\n\n{contenido}" if contenido else aviso
        await interaction.response.edit_message(content=contenido, embed=embed, view=view)

    async def manejar_formulario(self, interaction: discord.Interaction, accion_completa: str):
        b = self.db.borrador_por_canal(interaction.channel_id)
        if not b:
            return await interaction.response.send_message("Este formulario ya no está activo.", ephemeral=True)
        if interaction.user.id != b["user_id"]:
            return await interaction.response.send_message("Este formulario no es tuyo.", ephemeral=True)

        accion, _, arg = accion_completa.partition(":")
        valores = interaction.data.get("values", [])
        uid = b["user_id"]

        def guardar(**campos):
            self.db.guardar_borrador(uid, **campos)
            b.update(campos)

        if accion == "serv":  # cambia la selección de servicios (aún sin confirmar)
            guardar(seleccion=F.ordenar_servicios(valores))
            await interaction.response.edit_message(view=pantalla_servicios(b)[2])

        elif accion == "serv_ok":  # confirma los servicios
            nuevos = F.ordenar_servicios(b["seleccion"] or b["servicios"])
            if not nuevos:
                return await self.mostrar(interaction, b)
            respuestas = {c: r for c, r in b["respuestas"].items()
                          if F.seccion_de(c) in nuevos or F.seccion_de(c) == F.GENERAL}
            guardar(servicios=nuevos, seleccion=[], respuestas=respuestas, editando=None)
            await self.mostrar(interaction, b)

        elif accion == "r":  # respuesta de un menú de opciones
            q = F.pregunta(arg)
            if not q or arg not in F.lista_preguntas(b["servicios"]) or q["tipo"] == "texto":
                return await self.mostrar(interaction, b)
            try:
                elegidas = [q["opciones"][int(v)]["texto"] for v in valores]
            except (ValueError, IndexError):
                return await self.mostrar(interaction, b, "⚠️ Esa opción ya no existe, elige otra.")
            if not elegidas:
                return await self.mostrar(interaction, b)
            respuestas = dict(b["respuestas"])
            respuestas[arg] = elegidas[0] if q["tipo"] == "opcion" else elegidas
            guardar(respuestas=respuestas, editando=None)
            await self.mostrar(interaction, b)

        elif accion == "t":  # abrir la ventana para escribir
            q = F.pregunta(arg)
            if not q or q["tipo"] != "texto":
                return await self.mostrar(interaction, b)
            await interaction.response.send_modal(RespuestaModal(self, arg, b["respuestas"].get(arg)))

        elif accion == "s":  # saltar pregunta opcional
            respuestas = dict(b["respuestas"])
            respuestas[arg] = ""
            guardar(respuestas=respuestas, editando=None)
            await self.mostrar(interaction, b)

        elif accion == "back":  # volver a la pregunta anterior
            lista = F.lista_preguntas(b["servicios"])
            i = lista.index(arg) if arg in lista else 0
            guardar(editando=lista[i - 1] if i > 0 else "servicios",
                    seleccion=b["servicios"] if i == 0 else b["seleccion"])
            await self.mostrar(interaction, b)

        elif accion == "mod":  # modificar algo desde el resumen
            elegido = valores[0] if valores else None
            if elegido == "servicios":
                guardar(editando="servicios", seleccion=b["servicios"])
            elif elegido in F.lista_preguntas(b["servicios"]):
                guardar(editando=elegido)
            await self.mostrar(interaction, b)

        elif accion == "pedir":
            await self.solicitar(interaction, b)

        elif accion == "cancel":
            contenido, embed, view = pantalla_cancelar()
            await interaction.response.edit_message(content=contenido, embed=embed, view=view)

        elif accion == "cancel_no":
            await self.mostrar(interaction, b)

        elif accion == "cancel_si":
            self.db.borrar_borrador(uid)
            await interaction.response.edit_message(
                content=f"🗑️ Pedido cancelado. Este canal se borrará en {config.SEGUNDOS_ANTES_DE_BORRAR} segundos.",
                embed=None, view=None)
            await self.borrar_canal_luego(interaction.channel, "Formulario de pedido cancelado")

        else:
            await self.mostrar(interaction, b)

    async def guardar_respuesta(self, interaction: discord.Interaction, clave: str, valor: str):
        """Respuesta de texto (viene de la ventana emergente)."""
        b = self.db.borrador_por_canal(interaction.channel_id)
        if not b or b["user_id"] != interaction.user.id:
            return await responder_error(interaction, "Este formulario ya no está activo.")
        respuestas = dict(b["respuestas"])
        respuestas[clave] = valor
        self.db.guardar_borrador(b["user_id"], respuestas=respuestas, editando=None)
        b.update(respuestas=respuestas, editando=None)
        await self.mostrar(interaction, b)

    # ==================================================================
    # 2. Solicitar pedido → canal de negociación
    # ==================================================================
    async def solicitar(self, interaction: discord.Interaction, b):
        if not b["servicios"] or F.primera_pendiente(b["servicios"], b["respuestas"]):
            return await self.mostrar(interaction, b)
        await interaction.response.edit_message(content="⏳ Enviando tu pedido…", view=None)

        async def volver(aviso):
            contenido, embed, view = pantalla(b)
            await interaction.edit_original_response(content=f"{aviso}\n\n{contenido or ''}", embed=embed, view=view)

        guild, user = interaction.guild, interaction.user
        categoria = guild.get_channel(config.CATEGORIA_SOLICITUDES_ID)
        if not isinstance(categoria, discord.CategoryChannel):
            return await volver("⚠️ No se pudo enviar: el sistema no está bien configurado. Avisa a un administrador.")

        anio = datetime.now().year
        numero = self.db.siguiente_numero(anio)
        staff = self.rol_staff(guild)
        try:
            canal = await guild.create_text_channel(
                name=f"orden-de-pedido-{numero:04d}-{anio % 100:02d}",
                category=categoria, overwrites=self.permisos_ticket(guild, user, staff),
                topic=f"Orden de pedido {numero:04d}/{anio % 100:02d} de {user} · {nombres_servicios(b['servicios'])}",
                reason=f"Orden de pedido de {user}",
            )
        except discord.Forbidden:
            return await volver("⚠️ No se pudo enviar: no tengo permisos para crear canales. Avisa a un administrador.")

        pid = self.db.crear_pedido(
            numero=numero, anio=anio, user_id=user.id, servicios=b["servicios"], respuestas=b["respuestas"],
            coste=F.total(b["servicios"], b["respuestas"]), solicitud_channel_id=canal.id,
        )
        self.db.borrar_borrador(user.id)
        p = self.db.obtener(pid)

        e = embed_pedido(p)
        recortado = anadir_resumen(discord.Embed(), p["servicios"], p["respuestas"])
        mensaje = await canal.send(
            content=f"Hola {user.mention}, gracias por confiar en **{guild.name}**."
                    + (f"\n{staff.mention}" if staff else ""),
            embed=e,
            # Si algún texto no cabía en el mensaje, se adjunta completo
            file=discord.File(io.BytesIO(texto_detalles(p)), filename=f"detalles-{numero:04d}.txt") if recortado else discord.utils.MISSING,
            allowed_mentions=discord.AllowedMentions(users=True, roles=True),
        )
        try:
            await mensaje.pin()
        except discord.HTTPException:
            pass

        await interaction.edit_original_response(
            content=f"✅ ¡Pedido enviado! Continúa en {canal.mention}.\n"
                    f"Este canal se borrará en {config.SEGUNDOS_ANTES_DE_BORRAR} segundos.",
            embed=None, view=None,
        )
        e = embed_pedido(p)
        e.title = f"🆕 Nueva orden de pedido {num(p)}"
        await self.enviar_log(embed=e)
        await self.borrar_canal_luego(interaction.channel, "Pedido solicitado")

    # ==================================================================
    # 3. Aceptar / rechazar
    # ==================================================================
    @app_commands.command(name="aceptarpedido", description="(Staff) Acepta la orden de pedido de este canal")
    @app_commands.describe(precio="Precio final acordado con el cliente (opcional)")
    @app_commands.guild_only()
    async def aceptarpedido(self, interaction: discord.Interaction, precio: Optional[str] = None):
        p = self.db.por_canal(interaction.channel_id)
        if not p or p["fase"] != "solicitud":
            return await interaction.response.send_message(
                "Usa este comando dentro de un canal de orden de pedido.", ephemeral=True)
        if not self.es_staff(interaction.user):
            return await interaction.response.send_message("Solo el staff puede aceptar pedidos.", ephemeral=True)

        guild = interaction.guild
        categoria = guild.get_channel(config.CATEGORIA_PEDIDOS_ID)
        if not isinstance(categoria, discord.CategoryChannel):
            return await interaction.response.send_message(
                "⚠️ CATEGORIA_PEDIDOS_ID no es una categoría válida (revisa config.py).", ephemeral=True)
        await interaction.response.defer(thinking=True)

        cliente = guild.get_member(p["user_id"]) or discord.Object(id=p["user_id"])
        staff = self.rol_staff(guild)
        try:
            canal = await guild.create_text_channel(
                name=f"pedido-{p['numero']:04d}",
                category=categoria, overwrites=self.permisos_ticket(guild, cliente, staff),
                topic=f"Pedido {num(p)} · {nombres_servicios(p['servicios'])}",
                reason=f"Pedido {num(p)} aceptado por {interaction.user}",
            )
        except discord.Forbidden:
            return await interaction.followup.send("❌ No tengo permisos para crear el canal del pedido.")

        # La conversación de la negociación NO se enseña al cliente: se guarda y se adjunta
        # cuando el pedido pasa al registro (y en el canal de logs, si hay).
        transcripcion = await self.transcripcion(interaction.channel, p)
        self.db.actualizar(p["id"], fase="aceptado", estado=config.ESTADO_INICIAL, pedido_channel_id=canal.id,
                           atendido_por=interaction.user.id, precio_final=(precio or "").strip() or None,
                           negociacion=transcripcion.decode("utf-8"))
        p = self.db.obtener(p["id"])

        mensaje = await canal.send(
            content=f"Hola <@{p['user_id']}>, tu pedido **{num(p)}** ha sido aceptado.",
            embed=embed_pedido(p), view=self.ticket_view,
            allowed_mentions=discord.AllowedMentions(users=True),
        )
        self.db.actualizar(p["id"], message_id=mensaje.id)
        try:
            await mensaje.pin()
        except discord.HTTPException:
            pass

        await interaction.followup.send(
            f"✅ Pedido **{num(p)}** aceptado por {interaction.user.mention} → {canal.mention}\n"
            f"Este canal se borrará en {config.SEGUNDOS_ANTES_DE_BORRAR} segundos.",
            allowed_mentions=discord.AllowedMentions.none(),
        )
        await self.avisar_cliente(p["user_id"], embed=discord.Embed(
            title=f"🎉 Tu pedido {num(p)} ha sido aceptado",
            description=f"Síguelo en {canal.mention}"
                        + (f"\n**Precio acordado:** {p['precio_final']}" if p["precio_final"] else ""),
            color=info_estado(p["estado"])[2],
        ).set_footer(text=guild.name))
        e = embed_pedido(p)
        e.title = f"✅ Pedido {num(p)} aceptado"
        await self.enviar_log(embed=e, file=discord.File(io.BytesIO(transcripcion),
                                                         filename=f"negociacion-{p['numero']:04d}.txt"))
        await self.borrar_canal_luego(interaction.channel, f"Pedido {num(p)} aceptado")

    @app_commands.command(name="rechazarpedido", description="(Staff) Rechaza la orden de pedido de este canal")
    @app_commands.guild_only()
    async def rechazarpedido(self, interaction: discord.Interaction):
        p = self.db.por_canal(interaction.channel_id)
        if not p or p["fase"] != "solicitud":
            return await interaction.response.send_message(
                "Usa este comando dentro de un canal de orden de pedido.", ephemeral=True)
        if not self.es_staff(interaction.user):
            return await interaction.response.send_message("Solo el staff puede rechazar pedidos.", ephemeral=True)
        await interaction.response.send_modal(MotivoRechazoModal(self, p["id"]))

    async def rechazar(self, interaction: discord.Interaction, pedido_id: int, motivo: str):
        p = self.db.obtener(pedido_id)
        if not p or p["cerrado"] or p["fase"] != "solicitud":
            return await responder_error(interaction, "Este pedido ya no está en negociación.")
        self.db.actualizar(p["id"], fase="rechazado", motivo_rechazo=motivo, cerrado=ahora())

        await interaction.response.send_message(
            f"❌ Pedido **{num(p)}** rechazado por {interaction.user.mention}.\n**Motivo:** {motivo}\n"
            f"Este canal se borrará en {config.SEGUNDOS_ANTES_DE_BORRAR} segundos.",
            allowed_mentions=discord.AllowedMentions.none(),
        )
        transcripcion = await self.transcripcion(interaction.channel, p)
        await self.avisar_cliente(p["user_id"], embed=discord.Embed(
            title=f"❌ Pedido {num(p)} rechazado",
            description=f"Su pedido ha sido rechazado por:\n> {recortar(motivo, 3900)}",
            color=0xE74C3C,
        ).set_footer(text=interaction.guild.name))
        e = discord.Embed(title=f"❌ Pedido {num(p)} rechazado", color=0xE74C3C)
        e.add_field(name="Cliente", value=f"<@{p['user_id']}>")
        e.add_field(name="Rechazado por", value=interaction.user.mention)
        e.add_field(name="Motivo", value=recortar(motivo), inline=False)
        await self.enviar_log(embed=e, file=discord.File(io.BytesIO(transcripcion),
                                                         filename=f"orden-{p['numero']:04d}.txt"))
        await self.borrar_canal_luego(interaction.channel, f"Pedido {num(p)} rechazado")

    # ==================================================================
    # 4. Canal del pedido aceptado: estado, reclamar, cerrar
    # ==================================================================
    async def cambiar_estado(self, interaction: discord.Interaction, estado: str):
        p = self.db.por_canal(interaction.channel_id)
        if not p or p["fase"] != "aceptado" or not self.es_staff(interaction.user):
            await interaction.response.edit_message(view=self.ticket_view)  # reinicia el menú
            motivo = "Este canal ya no es un pedido abierto." if not p else "Solo el staff puede cambiar el estado."
            return await interaction.followup.send(motivo, ephemeral=True)
        if estado == p["estado"]:
            await interaction.response.edit_message(view=self.ticket_view)
            return await interaction.followup.send("El pedido ya está en ese estado.", ephemeral=True)

        anterior = texto_estado(p)
        self.db.actualizar(p["id"], estado=estado)
        p = self.db.obtener(p["id"])
        await interaction.response.edit_message(embed=embed_pedido(p), view=self.ticket_view)
        await interaction.channel.send(f"{texto_estado(p)} — estado actualizado por {interaction.user.mention}",
                                       allowed_mentions=discord.AllowedMentions.none())
        await self.avisar_cliente(p["user_id"], embed=discord.Embed(
            title=f"📦 Tu pedido {num(p)} ha cambiado de estado",
            description=f"**{anterior} → {texto_estado(p)}**\nCanal: <#{p['pedido_channel_id']}>",
            color=color_pedido(p),
        ).set_footer(text=interaction.guild.name))
        await self.enviar_log(embed=discord.Embed(
            description=f"📋 Pedido {num(p)}: {anterior} → {texto_estado(p)} por {interaction.user.mention}",
            color=color_pedido(p),
        ))

    async def reclamar(self, interaction: discord.Interaction):
        p = self.db.por_canal(interaction.channel_id)
        if not p:
            return await interaction.response.send_message("Este canal ya no es un pedido abierto.", ephemeral=True)
        if not self.es_staff(interaction.user):
            return await interaction.response.send_message("Solo el staff puede reclamar pedidos.", ephemeral=True)
        if p["atendido_por"] and p["atendido_por"] != interaction.user.id:
            return await interaction.response.send_message(
                f"Este pedido ya lo atiende <@{p['atendido_por']}>.", ephemeral=True)
        if p["atendido_por"] == interaction.user.id:
            self.db.actualizar(p["id"], atendido_por=None)
            aviso = f"👋 {interaction.user.mention} ha dejado de atender este pedido."
        else:
            self.db.actualizar(p["id"], atendido_por=interaction.user.id)
            aviso = f"✋ {interaction.user.mention} se encarga de este pedido."
        await interaction.response.edit_message(embed=embed_pedido(self.db.obtener(p["id"])), view=self.ticket_view)
        await interaction.channel.send(aviso, allowed_mentions=discord.AllowedMentions.none())

    async def transcripcion(self, canal: discord.TextChannel, p) -> bytes:
        lineas = [
            f"Pedido {num(p)}",
            f"Servidor: {canal.guild.name}",
            f"Cliente (ID): {p['user_id']}",
            f"Servicios: {nombres_servicios(p['servicios'])}",
            f"Coste aproximado: {F.fmt(p['coste'])}",
            f"Precio acordado: {p['precio_final'] or '—'}",
            f"Canal: #{canal.name}",
            "=" * 60,
            "",
        ]
        async for m in canal.history(limit=None, oldest_first=True):
            if m.type not in (discord.MessageType.default, discord.MessageType.reply,
                              discord.MessageType.chat_input_command):
                continue  # «ha fijado un mensaje», etc.
            contenido = m.content
            if m.embeds:
                emb = m.embeds[0]
                contenido = f"{contenido} [{emb.title or 'embed'}]".strip()
            if not contenido and not m.attachments:
                continue  # p. ej. el «pensando…» de un comando
            lineas.append(f"[{m.created_at:%Y-%m-%d %H:%M}] {m.author.display_name}: {contenido}")
            for adjunto in m.attachments:
                lineas.append(f"    📎 {adjunto.filename}: {adjunto.url}")
        return "\n".join(lineas).encode("utf-8")

    async def cerrar_pedido(self, canal, cerrado_por, motivo: Optional[str] = None):
        p = self.db.por_canal(canal.id)
        if not p:
            return
        self.db.actualizar(p["id"], cerrado=ahora())
        texto = f"🔒 Pedido cerrado por {cerrado_por.mention}."
        if motivo:
            texto += f"\n**Motivo:** {motivo}"
        if config.CATEGORIA_REGISTRO_ID:
            texto += "\n🗄️ El canal pasa al registro de pedidos: el cliente ya no podrá verlo."
        else:
            texto += f"\nEl canal se borrará en {config.SEGUNDOS_ANTES_DE_BORRAR} segundos."
        await canal.send(texto, allowed_mentions=discord.AllowedMentions.none())

        datos = await self.transcripcion(canal, p)
        archivo = f"pedido-{p['numero']:04d}.txt"
        resumen = discord.Embed(title=f"🔒 Pedido {num(p)} cerrado", color=color_pedido(p))
        resumen.add_field(name="Cliente", value=f"<@{p['user_id']}>")
        resumen.add_field(name="Cerrado por", value=cerrado_por.mention)
        resumen.add_field(name="Estado final", value=texto_estado(p))
        if motivo:
            resumen.add_field(name="Motivo", value=recortar(motivo), inline=False)
        await self.enviar_log(embed=resumen, file=discord.File(io.BytesIO(datos), filename=archivo))
        await self.avisar_cliente(
            p["user_id"],
            content=f"Tu pedido {num(p)} en **{canal.guild.name}** se ha cerrado. Aquí tienes una copia de la conversación.",
            embed=resumen, file=discord.File(io.BytesIO(datos), filename=archivo),
        )
        if not (config.CATEGORIA_REGISTRO_ID and await self.archivar(canal, p, cerrado_por)):
            await self.borrar_canal_luego(canal, f"Pedido {num(p)} cerrado por {cerrado_por}")

    async def adjuntar_negociacion(self, canal, p):
        """Ya sin el cliente en el canal, deja la conversación de la negociación para el staff."""
        if not p.get("negociacion"):
            return
        try:
            await canal.send("📎 Conversación de la negociación (solo staff):", file=discord.File(
                io.BytesIO(p["negociacion"].encode("utf-8")), filename=f"negociacion-{p['numero']:04d}.txt"))
        except discord.HTTPException:
            log.warning("No pude adjuntar la negociación del pedido %s", num(p))

    async def archivar(self, canal, p, cerrado_por) -> bool:
        """Mueve el canal al registro tal cual: fuera clientes e invitados, el staff solo puede leer."""
        guild = canal.guild
        registro = guild.get_channel(config.CATEGORIA_REGISTRO_ID)
        if not isinstance(registro, discord.CategoryChannel):
            log.warning("⚠️  CATEGORIA_REGISTRO_ID (%s) no es una categoría: borro el canal en vez de archivarlo.",
                        config.CATEGORIA_REGISTRO_ID)
            return False

        permisos = {}
        for objetivo, ow in canal.overwrites.items():
            if objetivo.id == guild.me.id:
                permisos[objetivo] = ow
            elif isinstance(objetivo, discord.Role) or getattr(objetivo, "type", None) is discord.Role:
                if objetivo.id != guild.default_role.id:
                    ow.update(send_messages=False, add_reactions=False)  # el staff puede leerlo, no escribir
                permisos[objetivo] = ow
            # Cualquier usuario (el cliente y los añadidos con /agregar) se queda fuera
        try:
            await canal.edit(
                category=registro, sync_permissions=False, overwrites=permisos,
                topic=f"🗄️ Registro · Pedido {num(p)} · cliente {p['user_id']} · cerrado {ahora()[:10]}",
                reason=f"Pedido {num(p)} cerrado por {cerrado_por}: archivado en el registro",
            )
        except discord.HTTPException as e:
            # Lo más habitual: la categoría ya tiene 50 canales (el máximo de Discord)
            log.warning("No pude mover el pedido %s al registro (%s). Lo dejo donde está, sin el cliente.", num(p), e)
            try:
                await canal.edit(overwrites=permisos, reason=f"Pedido {num(p)} cerrado")
            except discord.HTTPException:
                return False
            await canal.send("⚠️ No he podido moverlo al registro (¿la categoría tiene ya 50 canales?). "
                             "El cliente ya no lo ve; muévelo a mano cuando puedas.")
            await self.adjuntar_negociacion(canal, p)
            return True

        await self.adjuntar_negociacion(canal, p)
        # Quitar los controles del mensaje del pedido para que nadie lo toque más
        if p.get("message_id"):
            try:
                mensaje = await canal.fetch_message(p["message_id"])
                await mensaje.edit(embed=embed_pedido(self.db.obtener(p["id"])), view=None)
            except discord.HTTPException:
                pass
        return True

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, canal):
        # Si alguien borra a mano un canal, limpiamos la base de datos
        self.db.borrar_borrador_por_canal(canal.id)
        p = self.db.por_canal(canal.id)
        if p:
            self.db.actualizar(p["id"], cerrado=ahora())

    # ==================================================================
    # Otros comandos
    # ==================================================================
    @app_commands.command(name="panel", description="Vuelve a publicar el panel de pedidos")
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def panel(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        msg = await self.asegurar_panel(forzar=True)
        if msg:
            await interaction.followup.send(f"✅ Panel publicado en {msg.channel.mention}.", ephemeral=True)
        else:
            await interaction.followup.send(
                f"⚠️ No puedo publicar el panel con el ID {config.CANAL_PANEL_ID}: o no es un canal/mensaje que "
                "vea, o me faltan permisos ahí. El motivo exacto está en los logs del bot.", ephemeral=True)

    @app_commands.command(name="pedidos", description="(Staff) Lista los pedidos abiertos")
    @app_commands.describe(fase="Filtrar por fase", incluir_cerrados="Mostrar también los cerrados y rechazados")
    @app_commands.choices(fase=[
        app_commands.Choice(name="🕓 En negociación", value="solicitud"),
        app_commands.Choice(name="📦 Aceptados", value="aceptado"),
        app_commands.Choice(name="❌ Rechazados", value="rechazado"),
    ])
    @app_commands.guild_only()
    async def pedidos(self, interaction: discord.Interaction, fase: Optional[app_commands.Choice[str]] = None,
                      incluir_cerrados: bool = False):
        if not self.es_staff(interaction.user):
            return await interaction.response.send_message("Solo el staff puede ver todos los pedidos.", ephemeral=True)
        filas = self.db.listar(fase.value if fase else None, incluir_cerrados or (fase and fase.value == "rechazado"))
        if not filas:
            return await interaction.response.send_message("No hay pedidos que mostrar. 🎉", ephemeral=True)
        lineas = []
        for p in filas:
            canal = p["pedido_channel_id"] if p["fase"] == "aceptado" else p["solicitud_channel_id"]
            donde = "*(cerrado)*" if p["cerrado"] else f"<#{canal}>"
            lineas.append(f"**{num(p)}** {texto_estado(p)} · {nombres_servicios(p['servicios'])} · "
                          f"<@{p['user_id']}> · {donde}")
        e = discord.Embed(title="📋 Pedidos", description=recortar("\n".join(lineas), 4096), color=config.COLOR_PRINCIPAL)
        e.set_footer(text=f"Mostrando {len(filas)} (máx. 25)")
        await interaction.response.send_message(embed=e, ephemeral=True)

    @app_commands.command(name="mispedidos", description="Muestra tus últimos pedidos y su estado")
    @app_commands.guild_only()
    async def mispedidos(self, interaction: discord.Interaction):
        filas = self.db.de_usuario(interaction.user.id)
        if not filas:
            return await interaction.response.send_message("Todavía no has hecho ningún pedido.", ephemeral=True)
        lineas = []
        for p in filas:
            canal = p["pedido_channel_id"] if p["fase"] == "aceptado" else p["solicitud_channel_id"]
            lineas.append(f"**{num(p)}** {texto_estado(p)} · {nombres_servicios(p['servicios'])} · "
                          + ("*cerrado*" if p["cerrado"] else f"<#{canal}>"))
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
        await interaction.channel.set_permissions(usuario, view_channel=True, send_messages=True,
                                                  read_message_history=True, attach_files=True, embed_links=True)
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
            return await interaction.response.send_message("No puedes quitar al cliente de su propio pedido.", ephemeral=True)
        await interaction.channel.set_permissions(usuario, overwrite=None)
        await interaction.response.send_message(f"➖ {usuario.mention} ya no tiene acceso a este pedido.",
                                                allowed_mentions=discord.AllowedMentions.none())

    async def cog_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        original = getattr(error, "original", error)
        if isinstance(original, discord.Forbidden):
            return await responder_error(interaction, "Me faltan permisos para hacer eso.")
        log.exception("Error en comando /%s", interaction.command and interaction.command.name, exc_info=error)
        await responder_error(interaction, "Ha ocurrido un error inesperado.")
