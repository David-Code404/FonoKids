"""Banco de palabras para la Evaluación Inteligente de la Pronunciación.

Cada entrada: (palabra, emoji, fonema, posición). La posición es dónde cae ESE fonema dentro de la palabra
("inicial", "medial", "final"); no se fuerzan palabras que no lo tengan de forma natural (por eso /p/ y /m/ no
tienen posición final, ni /r/ múltiple ni /ɲ/, /tʃ/ o /ʝ/). Otros datos (sílabas, longitud, transcripción
fonética de referencia, dificultad, edad) se calculan a partir de la palabra para que nunca se contradigan.

OJO con la letra y el sonido: la C de «casa» es /k/ y la de «cebra» es /s/; la G de «gato» es /g/ y la de «gelatina»
es /x/; la V suena /b/; la LL y la Y suenan /ʝ/ (yeísmo, lo normal en Bolivia); la Z de «lápiz» suena /s/.
La transcripción de referencia sale de las MISMAS reglas que usa el motor de análisis (audio_pronunciation.texto_a_fonemas),
así lo esperado y lo evaluado coinciden.
"""
import re

# (palabra, emoji, fonema, posición)
_PALABRAS = [
    # --- bilabiales
    ("pato", "🦆", "p", "inicial"), ("pelota", "⚽", "p", "inicial"), ("papa", "🥔", "p", "inicial"),
    ("sopa", "🍲", "p", "medial"), ("mapa", "🗺️", "p", "medial"),
    ("boca", "👄", "b", "inicial"), ("bota", "🥾", "b", "inicial"), ("barco", "🚢", "b", "inicial"), ("vaca", "🐄", "b", "inicial"),
    ("lobo", "🐺", "b", "medial"), ("nube", "☁️", "b", "medial"),
    ("mano", "✋", "m", "inicial"), ("mono", "🐒", "m", "inicial"), ("mariposa", "🦋", "m", "inicial"),
    ("cama", "🛏️", "m", "medial"), ("camisa", "👕", "m", "medial"), ("humo", "💨", "m", "medial"),
    # --- labiodental
    ("foca", "🦭", "f", "inicial"), ("fuego", "🔥", "f", "inicial"), ("fantasma", "👻", "f", "inicial"),
    ("sofá", "🛋️", "f", "medial"), ("jirafa", "🦒", "f", "medial"), ("elefante", "🐘", "f", "medial"),
    # --- dentales y alveolares
    ("taza", "☕", "t", "inicial"), ("tomate", "🍅", "t", "inicial"), ("teléfono", "☎️", "t", "inicial"),
    ("pato", "🦆", "t", "medial"), ("gato", "🐱", "t", "medial"), ("bota", "🥾", "t", "medial"),
    ("dado", "🎲", "d", "inicial"), ("dulce", "🍬", "d", "inicial"), ("delfín", "🐬", "d", "inicial"),
    ("nido", "🪺", "d", "medial"), ("helado", "🍦", "d", "medial"),
    ("pared", "🧱", "d", "final"), ("ciudad", "🏙️", "d", "final"),
    ("silla", "🪑", "s", "inicial"), ("sol", "☀️", "s", "inicial"), ("sandía", "🍉", "s", "inicial"),
    ("casa", "🏠", "s", "medial"), ("oso", "🐻", "s", "medial"), ("rosa", "🌹", "s", "medial"),
    ("gafas", "👓", "s", "final"), ("lápiz", "✏️", "s", "final"), ("dos", "2️⃣", "s", "final"), ("tres", "3️⃣", "s", "final"),
    ("nube", "☁️", "n", "inicial"), ("naranja", "🍊", "n", "inicial"), ("nido", "🪺", "n", "inicial"),
    ("luna", "🌙", "n", "medial"), ("mano", "✋", "n", "medial"), ("banana", "🍌", "n", "medial"),
    ("pan", "🍞", "n", "final"), ("tren", "🚂", "n", "final"), ("avión", "✈️", "n", "final"),
    ("luna", "🌙", "l", "inicial"), ("lápiz", "✏️", "l", "inicial"), ("leche", "🥛", "l", "inicial"),
    ("pelota", "⚽", "l", "medial"), ("paloma", "🕊️", "l", "medial"), ("vela", "🕯️", "l", "medial"),
    ("sol", "☀️", "l", "final"), ("papel", "📄", "l", "final"), ("caracol", "🐌", "l", "final"),
    # --- vibrantes
    ("pera", "🍐", "ɾ", "medial"), ("loro", "🦜", "ɾ", "medial"), ("mariposa", "🦋", "ɾ", "medial"),
    ("mar", "🌊", "ɾ", "final"), ("flor", "🌸", "ɾ", "final"), ("color", "🎨", "ɾ", "final"),
    ("rana", "🐸", "r", "inicial"), ("rosa", "🌹", "r", "inicial"), ("ratón", "🐭", "r", "inicial"),
    ("perro", "🐕", "r", "medial"), ("carro", "🚗", "r", "medial"), ("guitarra", "🎸", "r", "medial"),
    # --- palatales
    ("niño", "👦", "ɲ", "medial"), ("uña", "💅", "ɲ", "medial"), ("piña", "🍍", "ɲ", "medial"), ("araña", "🕷️", "ɲ", "medial"),
    ("chocolate", "🍫", "tʃ", "inicial"), ("chaleco", "🦺", "tʃ", "inicial"), ("chancho", "🐷", "tʃ", "inicial"),
    ("mochila", "🎒", "tʃ", "medial"), ("cuchara", "🥄", "tʃ", "medial"), ("leche", "🥛", "tʃ", "medial"),
    ("yoyó", "🪀", "ʝ", "inicial"), ("llave", "🔑", "ʝ", "inicial"), ("lluvia", "🌧️", "ʝ", "inicial"),
    ("payaso", "🤡", "ʝ", "medial"), ("pollo", "🍗", "ʝ", "medial"), ("gallina", "🐔", "ʝ", "medial"), ("caballo", "🐴", "ʝ", "medial"),
    # --- velares
    ("casa", "🏠", "k", "inicial"), ("queso", "🧀", "k", "inicial"), ("cohete", "🚀", "k", "inicial"), ("camión", "🚚", "k", "inicial"),
    ("boca", "👄", "k", "medial"), ("vaca", "🐄", "k", "medial"), ("foca", "🦭", "k", "medial"), ("taco", "🌮", "k", "medial"),
    ("gato", "🐱", "g", "inicial"), ("gorro", "🧢", "g", "inicial"), ("guante", "🧤", "g", "inicial"),
    ("lago", "🏞️", "g", "medial"), ("tortuga", "🐢", "g", "medial"), ("hormiga", "🐜", "g", "medial"),
    ("jugo", "🧃", "x", "inicial"), ("jirafa", "🦒", "x", "inicial"), ("jabón", "🧼", "x", "inicial"),
    ("ojo", "👁️", "x", "medial"), ("caja", "📦", "x", "medial"), ("naranja", "🍊", "x", "medial"), ("tijera", "✂️", "x", "medial"),
    ("reloj", "⌚", "x", "final"),
    # --- grupos consonánticos (sinfones)
    ("plato", "🍽️", "pl", "inicial"), ("pluma", "🪶", "pl", "inicial"),
    ("blusa", "👚", "bl", "inicial"), ("blanco", "⚪", "bl", "inicial"),
    ("flor", "🌸", "fl", "inicial"), ("flecha", "🏹", "fl", "inicial"),
    ("clavo", "🔩", "kl", "inicial"), ("globo", "🎈", "gl", "inicial"), ("iglesia", "⛪", "gl", "medial"),
    ("princesa", "👸", "pr", "inicial"), ("premio", "🏆", "pr", "inicial"),
    ("brazo", "💪", "br", "inicial"), ("libro", "📚", "br", "medial"), ("cebra", "🦓", "br", "medial"),
    ("fruta", "🍇", "fr", "inicial"), ("fresa", "🍓", "fr", "inicial"),
    ("cruz", "✝️", "kr", "inicial"), ("crema", "🧴", "kr", "inicial"),
    ("grillo", "🦗", "gr", "inicial"), ("tigre", "🐯", "gr", "medial"),
    ("tres", "3️⃣", "tr", "inicial"), ("tren", "🚂", "tr", "inicial"), ("trigo", "🌾", "tr", "inicial"),
    ("cuadro", "🖼️", "dr", "medial"), ("ladrón", "🦹", "dr", "medial"),
]

GRUPOS_DE_FONEMA = {
    "p": "Bilabiales", "b": "Bilabiales", "m": "Bilabiales", "f": "Labiodentales",
    "t": "Dentales y alveolares", "d": "Dentales y alveolares", "s": "Dentales y alveolares", "n": "Dentales y alveolares", "l": "Dentales y alveolares",
    "ɾ": "Vibrantes", "r": "Vibrantes", "ɲ": "Palatales", "tʃ": "Palatales", "ʝ": "Palatales",
    "k": "Velares", "g": "Velares", "x": "Velares",
}
# Dificultad por fonema a los 6-9 años (1 = temprano, 2 = intermedio, 3 = tardío). Es una guía de orden, no una norma: la valida el profesional.
DIFICULTAD = {"p": 1, "b": 1, "m": 1, "f": 1, "t": 1, "n": 1, "k": 1, "d": 2, "s": 2, "l": 2, "g": 2, "x": 2, "ɲ": 2, "tʃ": 2, "ʝ": 2, "ɾ": 3, "r": 3}

FRASES = [
    {"frase": "Rosa tiene una rana roja", "fonemas": ["r", "s"]},
    {"frase": "El perro corre por el parque", "fonemas": ["r", "ɾ", "p"]},
    {"frase": "Susana usa zapatos azules", "fonemas": ["s"]},
    {"frase": "Carlos come chocolate", "fonemas": ["k", "tʃ", "l", "s"]},
    {"frase": "La luna brilla en el cielo", "fonemas": ["l", "br"]},
    {"frase": "Mi gato juega con la pelota", "fonemas": ["g", "x", "l"]},
]

PREGUNTAS = [
    {"pregunta": "¿Qué hiciste ayer?", "emoji": "🌞"},
    {"pregunta": "¿Cuál es tu animal favorito?", "emoji": "🐾"},
    {"pregunta": "¿Qué juegos te gustan?", "emoji": "🎮"},
    {"pregunta": "¿Qué ves en este dibujo?", "emoji": "🖼️"},
]


def _silabas(palabra):
    """Cuenta de sílabas aproximada (grupos de vocales); suficiente para ordenar por complejidad."""
    t = palabra.lower()
    for a, b in (("á", "a"), ("é", "e"), ("í", "i"), ("ó", "o"), ("ú", "u"), ("ü", "u")):
        t = t.replace(a, b)
    # diptongos: dos vocales débiles o débil+fuerte sin tilde cuentan una sola vez
    return max(1, len(re.findall(r"[aeiou]+", t)))


def banco(texto_a_fonemas=None):
    """Lista de palabras del banco, sin repetir (palabra, fonema, posición) y con todos sus datos."""
    vistos = set()
    salida = []
    for palabra, emoji, fonema, posicion in _PALABRAS:
        clave = (palabra, fonema, posicion)
        if clave in vistos:
            continue
        vistos.add(clave)
        ipa = None
        if texto_a_fonemas is not None:
            try:
                ipa = "".join(texto_a_fonemas(palabra))
            except Exception:
                ipa = None
        n_sil = _silabas(palabra)
        grupo = GRUPOS_DE_FONEMA.get(fonema, "Grupos consonánticos")
        dificultad = DIFICULTAD.get(fonema, 3)
        salida.append({
            "palabra": palabra, "emoji": emoji, "fonema": fonema, "posicion": posicion, "grupo": grupo,
            "silabas": n_sil, "longitud": len(palabra), "dificultad": dificultad,
            "edad_min": 6 if dificultad < 3 and n_sil <= 3 else 7,
            "ipa": ipa,
        })
    return salida


def fonemas_del_banco():
    return sorted({p[2] for p in _PALABRAS})
