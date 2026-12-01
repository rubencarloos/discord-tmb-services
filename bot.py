"""Punto de entrada del bot de pedidos. Ejecuta:  python bot.py"""

import logging
import os
import sys
from pathlib import Path

import discord
from discord.ext import commands
from dotenv import load_dotenv

from db import Database
import formulario
from pedidos import Pedidos

CARPETA = Path(__file__).resolve().parent
load_dotenv(CARPETA / ".env")

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
log = logging.getLogger("pedidos")


class PedidosBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True  # Necesario para guardar el texto de los mensajes en la transcripción
        super().__init__(command_prefix=commands.when_mentioned, intents=intents)
        # En Railway pon DB_PATH=/data/pedidos.db y monta un volumen en /data para no perder los pedidos
        ruta_db = Path(os.getenv("DB_PATH", "").strip() or CARPETA / "pedidos.db")
        ruta_db.parent.mkdir(parents=True, exist_ok=True)
        log.info("Base de datos: %s", ruta_db)
        self.db = Database(str(ruta_db))

    async def setup_hook(self):
        await self.add_cog(Pedidos(self))

        guild_id = os.getenv("GUILD_ID", "").strip()
        if guild_id:
            # Sincronizar en un servidor concreto: los comandos aparecen al instante
            guild = discord.Object(id=int(guild_id))
            self.tree.copy_global_to(guild=guild)
            comandos = await self.tree.sync(guild=guild)
            log.info("Comandos sincronizados en el servidor %s: %d", guild_id, len(comandos))
        else:
            # Global: puede tardar hasta 1 hora en aparecer la primera vez
            comandos = await self.tree.sync()
            log.info("Comandos sincronizados globalmente: %d", len(comandos))

    async def on_ready(self):
        log.info("Conectado como %s (ID %s) en %d servidor(es)", self.user, self.user.id, len(self.guilds))
        await self.change_presence(activity=discord.Activity(type=discord.ActivityType.watching,
                                                             name="los pedidos 📦"))


def main():
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token or token == "pon_aqui_tu_token":
        sys.exit("Falta el token. Copia .env.example como .env y pon tu DISCORD_TOKEN.")
    try:
        formulario.validar()
    except ValueError as e:
        sys.exit(f"Error en formulario.py: {e}")
    try:
        PedidosBot().run(token, log_handler=None)
    except discord.LoginFailure:
        sys.exit("El token no es válido. Revísalo en el portal de desarrolladores de Discord.")
    except discord.PrivilegedIntentsRequired:
        sys.exit("Activa 'MESSAGE CONTENT INTENT' en el portal de desarrolladores (sección Bot) y vuelve a intentarlo.")


if __name__ == "__main__":
    main()
