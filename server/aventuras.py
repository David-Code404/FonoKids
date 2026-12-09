"""Aventuras temáticas para la conversación con Foni (selva, océano, espacio, granja).

Cada aventura tiene, para cada sonido clave (R fuerte, R suave, S, L, P), una pregunta hablada del tema y una PISTA (se usa si el niño no sabe o no dice
ninguna palabra: se cambia la pregunta, no se le pide repetir lo mismo). Las preguntas son CORTAS Y SIMPLES (con palabras que un niño de 4 a 7 años conoce) y las cinco de una aventura son de tipos distintos
(qué ves, qué comes, qué haces...), para que no suene a que se pregunta siempre lo mismo. Cada pregunta trae las palabras que probablemente diga, que son las que se
miden. Las preguntas y palabras están escritas a mano (el planificador es de reglas); lo que usa modelos de IA es el análisis de la voz.
"""

ESCENARIOS = {
    "selva": {
        "nombre": "La selva", "emoji": "🌴", "intro": "¡Vamos a la selva!",
        "preguntas": {
            "r": ("¿Qué animales ves en la selva?", "Te ayudo: uno salta y dice croac. ¿Qué otros ves?",
                  ["rana", "ratón", "rata", "zorro", "burro", "rinoceronte"]),
            "ɾ": ("¿Qué cosas bonitas hay en la selva?", "Te ayudo: hay flores y árboles grandes. ¿Qué más hay?",
                  ["flor", "árbol", "tigre", "loro", "mariposa", "tortuga", "tesoro"]),
            "s": ("¿Qué animales hacen ruido en la selva?", "Te ayudo: la serpiente hace sss y el sapo hace croac. ¿Cuáles más?",
                  ["serpiente", "sapo", "mosquito", "salta", "silbido", "selva"]),
            "l": ("¿Qué ves en la selva cuando es de noche?", "Te ayudo: arriba está la luna. ¿Qué más ves?",
                  ["luna", "luz", "luciérnaga", "lobo", "luces", "lagartija"]),
            "p": ("¿Qué comen los monos?", "Te ayudo: les gusta el plátano. ¿Qué más comen?",
                  ["plátano", "piña", "papaya", "plantas", "pan", "pasto"]),
        },
    },
    "oceano": {
        "nombre": "El océano", "emoji": "🌊", "intro": "¡Vamos al mar!",
        "preguntas": {
            "r": ("¿Qué cosas hay en el mar?", "Te ayudo: hay una raya y hay rocas. ¿Qué más hay?",
                  ["raya", "roca", "red", "remo", "rey", "rana", "arrecife"]),
            "ɾ": ("¿Qué animales del mar te gustan?", "Te ayudo: hay una tortuga y un tiburón. ¿Cuáles más?",
                  ["tortuga", "tiburón", "cangrejo", "estrella", "coral", "pirata", "mar"]),
            "s": ("¿Qué lleva un pirata?", "Te ayudo: lleva un sombrero y una soga. ¿Qué más lleva?",
                  ["sombrero", "soga", "sable", "isla", "sal", "sol"]),
            "l": ("¿Qué haces en la playa?", "Te ayudo: juegas con una pelota y con las olas. ¿Qué más haces?",
                  ["pelota", "ola", "olas", "balde", "toalla", "helado", "lancha"]),
            "p": ("¿Qué comes en la playa?", "Te ayudo: puede ser pescado o papas. ¿Qué más?",
                  ["pescado", "pan", "papas", "pulpo", "pizza", "pastel", "piña"]),
        },
    },
    "espacio": {
        "nombre": "El espacio", "emoji": "🚀", "intro": "¡Tres, dos, uno… vamos al espacio!",
        "preguntas": {
            "r": ("¿Qué llevarías en tu cohete?", "Te ayudo: un robot y una radio. ¿Qué más llevarías?",
                  ["robot", "radio", "reloj", "regalo", "ropa", "rayo", "regla"]),
            "ɾ": ("¿Quién vive en el espacio?", "Te ayudo: un marciano verde. ¿Quién más?",
                  ["marciano", "astronauta", "extraterrestre", "estrella", "cráter", "órbita"]),
            "s": ("¿Qué ves en el cielo de noche?", "Te ayudo: las estrellas y el sol de día. ¿Qué más ves?",
                  ["estrellas", "satélite", "saturno", "sol", "luces", "cosmos"]),
            "l": ("¿Qué harías en la luna?", "Te ayudo: podrías saltar muy alto. ¿Qué más harías?",
                  ["luna", "saltar", "lanzar", "flotar", "luz", "lunar"]),
            "p": ("¿Qué cosas hay en el espacio?", "Te ayudo: hay planetas y platillos voladores. ¿Qué más hay?",
                  ["planeta", "platillo", "piloto", "pantalla", "polvo", "planetas"]),
        },
    },
    "granja": {
        "nombre": "La granja", "emoji": "🐮", "intro": "¡Vamos a la granja!",
        "preguntas": {
            "r": ("¿Qué animales hay en la granja?", "Te ayudo: hay un perro y un burro. ¿Cuáles más?",
                  ["perro", "burro", "carro", "ratón", "rana", "zorro", "rancho"]),
            "ɾ": ("¿Qué frutas te gustan?", "Te ayudo: puede ser pera o naranja. ¿Cuáles más?",
                  ["pera", "naranja", "fresa", "frutilla", "mora", "cereza", "zanahoria"]),
            "s": ("¿Qué cosas hay en la casa?", "Te ayudo: hay una silla y una mesa. ¿Qué más hay?",
                  ["silla", "mesa", "sillón", "sofá", "sábana", "sopa", "sol"]),
            "l": ("¿Qué comes en el desayuno?", "Te ayudo: tomas leche y comes pan. ¿Qué más comes?",
                  ["leche", "miel", "lechuga", "limón", "melón", "mermelada", "plátano"]),
            "p": ("¿Qué comes en el almuerzo?", "Te ayudo: puede ser pollo o papas. ¿Qué más?",
                  ["pollo", "papas", "papa", "pan", "pasta", "pescado", "pizza"]),
        },
    },
}


# IMÁGENES con las 23 palabras con las que se entrenaron el clasificador de audio y el TCN + Conformer (blanco, burro, cama, carro, casa, clavo, cohete, copa,
# cubo, flor, gato, globo, goma, gorra, gota, gusano, plátano, sandía, sapo, serpiente, silla, sopa, torre). Se muestra la imagen y se pregunta «¿Qué es esto?»:
# así cada respuesta se puede calificar también con esos modelos. Por cada sonido clave hay dos imágenes (si no sabe la primera, se muestra otra).
EMOJI = {
    "blanco": "⬜", "burro": "🫏", "cama": "🛏️", "carro": "🚗", "casa": "🏠", "clavo": "📌", "cohete": "🚀", "copa": "🍷", "cubo": "🧊", "flor": "🌸",
    "gato": "🐱", "globo": "🎈", "goma": "🧽", "gorra": "🧢", "gota": "💧", "gusano": "🪱", "plátano": "🍌", "sandía": "🍉", "sapo": "🐸",
    "serpiente": "🐍", "silla": "🪑", "sopa": "🍲", "torre": "🏰",
}
# Las 6 imágenes más importantes (de las 23 entrenadas): cubren los 5 sonidos clave y varias combinaciones difíciles.
#   carro (R fuerte) · flor (R suave, FL) · sopa (S, P) · globo (L, GL) · serpiente (S, R suave, P) · torre (R fuerte, TR)
IMPORTANTES = [("r", "carro"), ("ɾ", "flor"), ("s", "sopa"), ("l", "globo"), ("p", "serpiente"), ("r", "torre")]
# Un solo test de 6 preguntas. Cada vez que se inicia se sortea el estilo del juego (el tema cambia, las palabras y los sonidos medidos no).
# Cada tema tiene su título y una consigna CLARA: siempre empieza por «¿Qué ves en la imagen?» y el tema solo cambia el final.
TEMAS = [
    {"titulo": "¡Código de Acceso!", "frases": {}, "generales": ["¿Qué ves en la imagen? ¡Toca el micrófono y dímelo!"]},
    {"titulo": "¡Escáner de Misión!", "frases": {}, "generales": ["¿Qué ves en la imagen? ¡Toca el micrófono verde y cuéntame!"]},
    {"titulo": "¡Teletransportación!", "frases": {}, "generales": ["¿Qué ves en la imagen? ¡Toca el micrófono y dime qué es!"]},
]


def consigna(tema, palabra, k=0):
    """(título del tema, consigna) de la palabra en el tema indicado."""
    t = TEMAS[int(tema or 0) % len(TEMAS)]
    return t["titulo"], t["frases"].get(palabra) or t["generales"][k % len(t["generales"])]


# Pista que da Foni si el niño no sabe qué es (no dice la palabra completa).
PISTAS = {
    "carro": "Tiene cuatro ruedas y lo maneja papá. Empieza con «ca».",
    "flor": "Crece en el jardín y huele muy rico. Empieza con «fl».",
    "sopa": "Es caliente y se come con cuchara. Empieza con «so».",
    "globo": "Es de colores y vuela si lo sueltas. Empieza con «glo».",
    "serpiente": "Es un animal largo, sin patas, que hace sss. Empieza con «ser».",
    "torre": "Es muy alta, como en un castillo. Empieza con «to».",
}
PREGUNTAS_IMAGEN = ["Mira bien. ¿Qué es esto?", "¿Y esto, qué es?", "¿Qué ves aquí?", "¿Y esta, qué es?", "Dime, ¿qué es esto?"]


def lista_de_imagenes():
    """[(sonido, palabra)] en el orden en que se muestran."""
    return list(IMPORTANTES)
