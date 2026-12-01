"""
Formulario de pedidos: servicios, preguntas y precios.

👉 Este es el archivo que irás modificando poco a poco.

Cada servicio tiene:
  - nombre, emoji, descripcion (se ven en el menú «¿Qué servicio deseas contratar?»)
  - precio_base: lo que cuesta como mínimo ese servicio
  - preguntas: lista de preguntas que se hacen si el cliente elige ese servicio

Cada pregunta tiene:
  - id:        identificador corto y único dentro del servicio (sin espacios)
  - pregunta:  el texto que ve el cliente
  - etiqueta:  (opcional) versión corta para el resumen
  - tipo:      "opcion"   -> elige UNA opción de un menú
               "multiple" -> elige UNA O VARIAS opciones
               "texto"    -> escribe una respuesta
  - opciones:  (solo opcion/multiple) lista de {"texto": ..., "precio": ...}  (máx. 25)
               El precio se SUMA al coste aproximado. Pon 0 si no cambia el precio.
  - opcional:  (solo texto) True si se puede saltar
  - largo:     (solo texto) True para una caja de texto grande
  - placeholder: (solo texto) texto de ejemplo dentro de la caja
"""

MONEDA = "€"

SERVICIOS = {
    "mapas": {
        "nombre": "Mapas",
        "emoji": "🗺️",
        "descripcion": "Spawns, lobbies, mundos, arenas…",
        "precio_base": 20,
        "preguntas": [
            {
                "id": "tipo",
                "pregunta": "¿Qué tipo de mapa necesitas?",
                "etiqueta": "Tipo de mapa",
                "tipo": "opcion",
                "opciones": [
                    {"texto": "Spawn / Lobby", "precio": 30},
                    {"texto": "Mundo survival", "precio": 50},
                    {"texto": "Minijuego / Arena", "precio": 40},
                    {"texto": "Otro", "precio": 0},
                ],
            },
            {
                "id": "tamano",
                "pregunta": "¿De qué tamaño lo quieres?",
                "etiqueta": "Tamaño",
                "tipo": "opcion",
                "opciones": [
                    {"texto": "Pequeño (hasta 150x150)", "precio": 0},
                    {"texto": "Mediano (hasta 500x500)", "precio": 25},
                    {"texto": "Grande (más de 500x500)", "precio": 60},
                ],
            },
            {
                "id": "estilo",
                "pregunta": "Describe el estilo o la temática del mapa",
                "etiqueta": "Estilo",
                "tipo": "texto",
                "largo": True,
                "placeholder": "Medieval, futurista, japonés, referencias…",
            },
        ],
    },
    "plugins": {
        "nombre": "Plugins",
        "emoji": "🧩",
        "descripcion": "Plugins a medida o modificaciones",
        "precio_base": 15,
        "preguntas": [
            {
                "id": "tipo",
                "pregunta": "¿Qué necesitas?",
                "etiqueta": "Tipo de trabajo",
                "tipo": "opcion",
                "opciones": [
                    {"texto": "Plugin nuevo desde cero", "precio": 40},
                    {"texto": "Modificar un plugin existente", "precio": 20},
                    {"texto": "Configurar plugins", "precio": 10},
                ],
            },
            {
                "id": "version",
                "pregunta": "¿Para qué versión de Minecraft?",
                "etiqueta": "Versión",
                "tipo": "opcion",
                "opciones": [
                    {"texto": "1.8", "precio": 0},
                    {"texto": "1.12", "precio": 0},
                    {"texto": "1.16", "precio": 0},
                    {"texto": "1.20", "precio": 0},
                    {"texto": "1.21 o superior", "precio": 0},
                ],
            },
            {
                "id": "funciones",
                "pregunta": "Explica qué debe hacer el plugin",
                "etiqueta": "Funciones",
                "tipo": "texto",
                "largo": True,
                "placeholder": "Comandos, permisos, menús, integraciones…",
            },
        ],
    },
    "texturepacks": {
        "nombre": "TexturePacks",
        "emoji": "🎨",
        "descripcion": "Packs de texturas, items, UI…",
        "precio_base": 15,
        "preguntas": [
            {
                "id": "contenido",
                "pregunta": "¿Qué quieres que incluya el pack?",
                "etiqueta": "Contenido",
                "tipo": "multiple",
                "opciones": [
                    {"texto": "Bloques", "precio": 30},
                    {"texto": "Items y armas", "precio": 25},
                    {"texto": "Interfaz / menús", "precio": 20},
                    {"texto": "Modelos 3D", "precio": 35},
                ],
            },
            {
                "id": "resolucion",
                "pregunta": "¿Qué resolución?",
                "etiqueta": "Resolución",
                "tipo": "opcion",
                "opciones": [
                    {"texto": "16x", "precio": 0},
                    {"texto": "32x", "precio": 10},
                    {"texto": "64x o más", "precio": 25},
                ],
            },
            {
                "id": "estilo",
                "pregunta": "Describe el estilo que buscas",
                "etiqueta": "Estilo",
                "tipo": "texto",
                "largo": True,
                "placeholder": "Realista, cartoon, pixel art, referencias…",
            },
        ],
    },
}

# Preguntas que se hacen siempre, al final, sea cual sea el servicio
GENERALES = [
    {
        "id": "fecha",
        "pregunta": "¿Para cuándo lo necesitas?",
        "etiqueta": "Para cuándo",
        "tipo": "texto",
        "opcional": True,
        "placeholder": "Ej: en 2 semanas, antes del 15 de enero…",
    },
    {
        "id": "extra",
        "pregunta": "¿Algo más que debamos saber?",
        "etiqueta": "Comentarios",
        "tipo": "texto",
        "opcional": True,
        "largo": True,
    },
]

GENERAL = "general"


# ===========================================================================
# Funciones de ayuda (no hace falta tocar nada de aquí hacia abajo)
# ===========================================================================

def _preguntas_seccion(seccion: str) -> list[dict]:
    if seccion == GENERAL:
        return GENERALES
    return SERVICIOS.get(seccion, {}).get("preguntas", [])


def seccion_de(clave: str) -> str:
    return clave.partition(".")[0]


def pregunta(clave: str) -> dict | None:
    seccion, _, qid = clave.partition(".")
    return next((q for q in _preguntas_seccion(seccion) if q["id"] == qid), None)


def nombre_seccion(seccion: str) -> tuple[str, str]:
    """(emoji, nombre) de un servicio o de la sección general."""
    if seccion == GENERAL:
        return "📝", "Últimos detalles"
    s = SERVICIOS[seccion]
    return s.get("emoji", "•"), s["nombre"]


def ordenar_servicios(claves) -> list[str]:
    return [k for k in SERVICIOS if k in claves]


def lista_preguntas(servicios: list[str]) -> list[str]:
    claves = [f"{s}.{q['id']}" for s in ordenar_servicios(servicios) for q in SERVICIOS[s]["preguntas"]]
    claves += [f"{GENERAL}.{q['id']}" for q in GENERALES]
    return claves


def primera_pendiente(servicios: list[str], respuestas: dict) -> str | None:
    return next((c for c in lista_preguntas(servicios) if c not in respuestas), None)


def etiqueta(q: dict) -> str:
    return q.get("etiqueta") or q["pregunta"]


def precio(q: dict, respuesta) -> float:
    if not respuesta or q["tipo"] == "texto":
        return 0
    elegidas = respuesta if isinstance(respuesta, list) else [respuesta]
    return sum(o.get("precio", 0) for o in q.get("opciones", []) if o["texto"] in elegidas)


def texto_respuesta(q: dict, respuesta) -> str:
    if respuesta is None:
        return "—"
    if respuesta == "" or respuesta == []:
        return "(sin respuesta)"
    if isinstance(respuesta, list):
        return ", ".join(respuesta)
    return str(respuesta)


def subtotal(servicio: str, respuestas: dict) -> float:
    s = SERVICIOS[servicio]
    total = s.get("precio_base", 0)
    for q in s["preguntas"]:
        total += precio(q, respuestas.get(f"{servicio}.{q['id']}"))
    return total


def total(servicios: list[str], respuestas: dict) -> float:
    return sum(subtotal(s, respuestas) for s in ordenar_servicios(servicios))


def fmt(n: float) -> str:
    return f"{int(n)} {MONEDA}" if float(n).is_integer() else f"{n:.2f} {MONEDA}"


def validar():
    """Comprueba que el formulario está bien escrito. Lanza ValueError con una explicación si no."""
    if not SERVICIOS:
        raise ValueError("formulario.py: tiene que haber al menos un servicio.")
    if len(SERVICIOS) > 25:
        raise ValueError("formulario.py: como máximo 25 servicios.")
    secciones = {k: v["preguntas"] for k, v in SERVICIOS.items()}
    secciones[GENERAL] = GENERALES
    if GENERAL in SERVICIOS:
        raise ValueError(f"formulario.py: «{GENERAL}» no se puede usar como clave de servicio.")
    for clave, s in SERVICIOS.items():
        if "." in clave or len(clave) > 30:
            raise ValueError(f"formulario.py: la clave de servicio «{clave}» no puede tener puntos ni ser tan larga.")
        if len(s["nombre"]) > 100 or len(s.get("descripcion", "")) > 100:
            raise ValueError(f"formulario.py: nombre o descripción de «{clave}» demasiado largos (máx. 100).")
    for seccion, preguntas in secciones.items():
        ids = set()
        for q in preguntas:
            donde = f"formulario.py → {seccion} → {q.get('id')}"
            if not q.get("id") or "." in q["id"] or ":" in q["id"] or len(q["id"]) > 30:
                raise ValueError(f"{donde}: «id» obligatorio, corto y sin puntos ni dos puntos.")
            if q["id"] in ids:
                raise ValueError(f"{donde}: «id» repetido.")
            ids.add(q["id"])
            if q.get("tipo") not in ("opcion", "multiple", "texto"):
                raise ValueError(f"{donde}: «tipo» debe ser opcion, multiple o texto.")
            if q["tipo"] != "texto":
                ops = q.get("opciones", [])
                if not 1 <= len(ops) <= 25:
                    raise ValueError(f"{donde}: debe tener entre 1 y 25 opciones.")
                textos = [o["texto"] for o in ops]
                if len(set(textos)) != len(textos) or any(len(t) > 100 for t in textos):
                    raise ValueError(f"{donde}: opciones repetidas o de más de 100 caracteres.")
