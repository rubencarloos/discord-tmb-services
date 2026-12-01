"""Base de datos SQLite: configuración de cada servidor y pedidos."""

import sqlite3
from datetime import datetime, timezone


def ahora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


_CAMPOS_EDITABLES = {"channel_id", "message_id", "estado", "atendido_por", "cerrado"}


class Database:
    def __init__(self, ruta: str):
        self.conn = sqlite3.connect(ruta)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS config (
                guild_id       INTEGER PRIMARY KEY,
                staff_role_id  INTEGER,
                category_id    INTEGER,
                log_channel_id INTEGER,
                contador       INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS pedidos (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id     INTEGER NOT NULL,
                numero       INTEGER NOT NULL,
                user_id      INTEGER NOT NULL,
                channel_id   INTEGER,
                message_id   INTEGER,
                producto     TEXT NOT NULL,
                cantidad     TEXT,
                detalles     TEXT,
                presupuesto  TEXT,
                fecha_limite TEXT,
                estado       TEXT NOT NULL,
                atendido_por INTEGER,
                creado       TEXT NOT NULL,
                cerrado      TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_pedidos_canal ON pedidos(channel_id);
            CREATE INDEX IF NOT EXISTS idx_pedidos_usuario ON pedidos(guild_id, user_id);
            """
        )
        self.conn.commit()

    # ---------- Configuración ----------
    def get_config(self, guild_id: int):
        return self.conn.execute("SELECT * FROM config WHERE guild_id = ?", (guild_id,)).fetchone()

    def set_config(self, guild_id: int, staff_role_id: int, category_id: int, log_channel_id: int | None):
        self.conn.execute(
            """
            INSERT INTO config (guild_id, staff_role_id, category_id, log_channel_id)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
                staff_role_id = excluded.staff_role_id,
                category_id = excluded.category_id,
                log_channel_id = excluded.log_channel_id
            """,
            (guild_id, staff_role_id, category_id, log_channel_id),
        )
        self.conn.commit()

    def siguiente_numero(self, guild_id: int) -> int:
        self.conn.execute("UPDATE config SET contador = contador + 1 WHERE guild_id = ?", (guild_id,))
        self.conn.commit()
        return self.conn.execute("SELECT contador FROM config WHERE guild_id = ?", (guild_id,)).fetchone()[0]

    # ---------- Pedidos ----------
    def crear_pedido(self, *, guild_id, numero, user_id, channel_id, producto, cantidad,
                     detalles, presupuesto, fecha_limite, estado) -> int:
        cur = self.conn.execute(
            """
            INSERT INTO pedidos (guild_id, numero, user_id, channel_id, producto, cantidad,
                                 detalles, presupuesto, fecha_limite, estado, creado)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (guild_id, numero, user_id, channel_id, producto, cantidad,
             detalles, presupuesto, fecha_limite, estado, ahora()),
        )
        self.conn.commit()
        return cur.lastrowid

    def obtener(self, pedido_id: int):
        return self.conn.execute("SELECT * FROM pedidos WHERE id = ?", (pedido_id,)).fetchone()

    def por_canal(self, channel_id: int):
        return self.conn.execute(
            "SELECT * FROM pedidos WHERE channel_id = ? AND cerrado IS NULL", (channel_id,)
        ).fetchone()

    def actualizar(self, pedido_id: int, **campos):
        desconocidos = set(campos) - _CAMPOS_EDITABLES
        if desconocidos:
            raise ValueError(f"Campos no editables: {desconocidos}")
        sets = ", ".join(f"{k} = ?" for k in campos)
        self.conn.execute(f"UPDATE pedidos SET {sets} WHERE id = ?", (*campos.values(), pedido_id))
        self.conn.commit()

    def abiertos_de_usuario(self, guild_id: int, user_id: int):
        return self.conn.execute(
            "SELECT * FROM pedidos WHERE guild_id = ? AND user_id = ? AND cerrado IS NULL ORDER BY numero",
            (guild_id, user_id),
        ).fetchall()

    def de_usuario(self, guild_id: int, user_id: int, limite: int = 10):
        return self.conn.execute(
            "SELECT * FROM pedidos WHERE guild_id = ? AND user_id = ? ORDER BY numero DESC LIMIT ?",
            (guild_id, user_id, limite),
        ).fetchall()

    def listar(self, guild_id: int, estado: str | None = None, incluir_cerrados: bool = False, limite: int = 25):
        sql = "SELECT * FROM pedidos WHERE guild_id = ?"
        args: list = [guild_id]
        if not incluir_cerrados:
            sql += " AND cerrado IS NULL"
        if estado:
            sql += " AND estado = ?"
            args.append(estado)
        sql += " ORDER BY numero DESC LIMIT ?"
        args.append(limite)
        return self.conn.execute(sql, args).fetchall()
