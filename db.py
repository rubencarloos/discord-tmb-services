"""Base de datos SQLite: formularios a medias (borradores), pedidos y ajustes."""

import json
import sqlite3
from datetime import datetime, timezone


def ahora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


_JSON_LISTA = {"servicios", "seleccion"}
_JSON_DICT = {"respuestas"}
_EDITABLES_BORRADOR = {"servicios", "seleccion", "respuestas", "editando"}
_EDITABLES_PEDIDO = {"pedido_channel_id", "message_id", "fase", "estado", "atendido_por",
                     "precio_final", "motivo_rechazo", "cerrado", "negociacion"}


def _dict(row):
    if row is None:
        return None
    d = dict(row)
    for k in _JSON_LISTA & d.keys():
        d[k] = json.loads(d[k]) if d[k] else []
    for k in _JSON_DICT & d.keys():
        d[k] = json.loads(d[k]) if d[k] else {}
    return d


def _serializar(campos: dict) -> dict:
    return {k: (json.dumps(v, ensure_ascii=False) if k in _JSON_LISTA | _JSON_DICT else v)
            for k, v in campos.items()}


class Database:
    def __init__(self, ruta: str):
        self.conn = sqlite3.connect(ruta)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS ajustes (
                clave TEXT PRIMARY KEY,
                valor TEXT
            );
            CREATE TABLE IF NOT EXISTS contadores (
                anio INTEGER PRIMARY KEY,
                n    INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS borradores (
                user_id    INTEGER PRIMARY KEY,
                channel_id INTEGER NOT NULL,
                servicios  TEXT NOT NULL DEFAULT '[]',
                seleccion  TEXT NOT NULL DEFAULT '[]',
                respuestas TEXT NOT NULL DEFAULT '{}',
                editando   TEXT,
                creado     TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS pedidos (
                id                   INTEGER PRIMARY KEY AUTOINCREMENT,
                numero               INTEGER NOT NULL,
                anio                 INTEGER NOT NULL,
                user_id              INTEGER NOT NULL,
                servicios            TEXT NOT NULL,
                respuestas           TEXT NOT NULL,
                coste                REAL NOT NULL,
                precio_final         TEXT,
                fase                 TEXT NOT NULL,      -- solicitud | aceptado | rechazado
                estado               TEXT,               -- estado dentro de la fase «aceptado»
                solicitud_channel_id INTEGER,
                pedido_channel_id    INTEGER,
                message_id           INTEGER,
                atendido_por         INTEGER,
                motivo_rechazo       TEXT,
                creado               TEXT NOT NULL,
                cerrado              TEXT,
                negociacion          TEXT                -- conversación de la negociación (solo staff)
            );
            CREATE INDEX IF NOT EXISTS idx_pedidos_usuario ON pedidos(user_id);
            """
        )
        # Bases de datos creadas con una versión anterior del bot
        columnas = {c[1] for c in self.conn.execute("PRAGMA table_info(pedidos)")}
        if "negociacion" not in columnas:
            self.conn.execute("ALTER TABLE pedidos ADD COLUMN negociacion TEXT")
        self.conn.commit()

    # ---------- Ajustes ----------
    def ajuste(self, clave: str):
        row = self.conn.execute("SELECT valor FROM ajustes WHERE clave = ?", (clave,)).fetchone()
        return row[0] if row else None

    def set_ajuste(self, clave: str, valor):
        self.conn.execute(
            "INSERT INTO ajustes (clave, valor) VALUES (?, ?) "
            "ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor",
            (clave, None if valor is None else str(valor)),
        )
        self.conn.commit()

    def siguiente_numero(self, anio: int) -> int:
        """Numeración por año: 0001/26, 0002/26… y vuelve a 0001 en 2027."""
        self.conn.execute(
            "INSERT INTO contadores (anio, n) VALUES (?, 1) ON CONFLICT(anio) DO UPDATE SET n = n + 1",
            (anio,),
        )
        self.conn.commit()
        return self.conn.execute("SELECT n FROM contadores WHERE anio = ?", (anio,)).fetchone()[0]

    # ---------- Borradores (formulario a medias) ----------
    def crear_borrador(self, user_id: int, channel_id: int):
        self.conn.execute(
            "INSERT OR REPLACE INTO borradores (user_id, channel_id, creado) VALUES (?, ?, ?)",
            (user_id, channel_id, ahora()),
        )
        self.conn.commit()

    def borrador_de_usuario(self, user_id: int):
        return _dict(self.conn.execute("SELECT * FROM borradores WHERE user_id = ?", (user_id,)).fetchone())

    def borrador_por_canal(self, channel_id: int):
        return _dict(self.conn.execute("SELECT * FROM borradores WHERE channel_id = ?", (channel_id,)).fetchone())

    def guardar_borrador(self, user_id: int, **campos):
        desconocidos = set(campos) - _EDITABLES_BORRADOR
        if desconocidos:
            raise ValueError(f"Campos no editables: {desconocidos}")
        campos = _serializar(campos)
        sets = ", ".join(f"{k} = ?" for k in campos)
        self.conn.execute(f"UPDATE borradores SET {sets} WHERE user_id = ?", (*campos.values(), user_id))
        self.conn.commit()

    def borrar_borrador(self, user_id: int):
        self.conn.execute("DELETE FROM borradores WHERE user_id = ?", (user_id,))
        self.conn.commit()

    def borrar_borrador_por_canal(self, channel_id: int):
        self.conn.execute("DELETE FROM borradores WHERE channel_id = ?", (channel_id,))
        self.conn.commit()

    # ---------- Pedidos ----------
    def crear_pedido(self, *, numero, anio, user_id, servicios, respuestas, coste, solicitud_channel_id) -> int:
        cur = self.conn.execute(
            """
            INSERT INTO pedidos (numero, anio, user_id, servicios, respuestas, coste, fase,
                                 solicitud_channel_id, creado)
            VALUES (?, ?, ?, ?, ?, ?, 'solicitud', ?, ?)
            """,
            (numero, anio, user_id, json.dumps(servicios, ensure_ascii=False),
             json.dumps(respuestas, ensure_ascii=False), coste, solicitud_channel_id, ahora()),
        )
        self.conn.commit()
        return cur.lastrowid

    def obtener(self, pedido_id: int):
        return _dict(self.conn.execute("SELECT * FROM pedidos WHERE id = ?", (pedido_id,)).fetchone())

    def por_canal(self, channel_id: int):
        """Pedido abierto cuyo canal ACTUAL es este (la orden si está en negociación, o el pedido si se aceptó)."""
        return _dict(self.conn.execute(
            """
            SELECT * FROM pedidos WHERE cerrado IS NULL AND (
                (fase = 'solicitud' AND solicitud_channel_id = ?) OR
                (fase = 'aceptado'  AND pedido_channel_id = ?)
            )
            """,
            (channel_id, channel_id),
        ).fetchone())

    def actualizar(self, pedido_id: int, **campos):
        desconocidos = set(campos) - _EDITABLES_PEDIDO
        if desconocidos:
            raise ValueError(f"Campos no editables: {desconocidos}")
        sets = ", ".join(f"{k} = ?" for k in campos)
        self.conn.execute(f"UPDATE pedidos SET {sets} WHERE id = ?", (*campos.values(), pedido_id))
        self.conn.commit()

    def abiertos_de_usuario(self, user_id: int):
        return [_dict(r) for r in self.conn.execute(
            "SELECT * FROM pedidos WHERE user_id = ? AND cerrado IS NULL ORDER BY id", (user_id,)
        ).fetchall()]

    def de_usuario(self, user_id: int, limite: int = 10):
        return [_dict(r) for r in self.conn.execute(
            "SELECT * FROM pedidos WHERE user_id = ? ORDER BY id DESC LIMIT ?", (user_id, limite)
        ).fetchall()]

    def listar(self, fase: str | None = None, incluir_cerrados: bool = False, limite: int = 25):
        sql = "SELECT * FROM pedidos WHERE 1 = 1"
        args: list = []
        if not incluir_cerrados:
            sql += " AND cerrado IS NULL"
        if fase:
            sql += " AND fase = ?"
            args.append(fase)
        sql += " ORDER BY id DESC LIMIT ?"
        args.append(limite)
        return [_dict(r) for r in self.conn.execute(sql, args).fetchall()]
