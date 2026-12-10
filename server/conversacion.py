"""Conversación guiada: el niño CONVERSA, no juega.

Un planificador elige la siguiente pregunta según los sonidos que aún faltan por observar. Las preguntas son habladas y abiertas
(«¿Qué te gusta comer?», «¿Qué animales de Bolivia conoces?») y están pensadas para que, al contestar con naturalidad, el niño diga palabras
con un sonido concreto (R, RR, S, L, P, ...). Si no dice ninguna de esas palabras, contesta «no» o no sabe, se prueba otra pregunta del mismo
sonido y después se sigue con el siguiente sonido. No se le dice si "está bien o mal".

Las preguntas salen de un banco escrito a mano: el planificador es determinista y se puede revisar. Lo que sí usa modelos de IA es el análisis:
reconocimiento de voz en español, alineación de fonemas (wav2vec2) y la cámara (puntos de la cara, TCN + Conformer).
"""
import re
import unicodedata

# (id, fonema, pregunta, [palabras que probablemente diga])
_BANCO = [
    # --- R fuerte (rr)
    ("r1", "r", "¿Cuál es tu animal favorito? ¡Cuéntame cuáles te gustan!", ["perro", "ratón", "rana", "burro", "zorro"]),
    ("r2", "r", "¿En qué viajas cuando sales de paseo con tu familia?", ["carro", "auto", "ferrocarril", "burro"]),
    ("r3", "r", "¿Con qué juguetes te gusta jugar? ¡Dime los que más quieres!", ["robot", "carro", "ruleta", "ratón", "rompecabezas"]),
    # --- R suave
    ("e1", "ɾ", "¿Qué frutas te gustan? ¡Dime tus favoritas!", ["pera", "naranja", "mora", "fresa", "frutilla", "cereza"]),
    ("e2", "ɾ", "¿Cuáles son tus colores favoritos?", ["verde", "morado", "color", "naranja"]),
    ("e3", "ɾ", "¡Imagina que estamos en la selva! ¿Qué animales ves?", ["loro", "tigre", "araña", "tortuga", "culebra"]),
    # --- S
    ("s2", "s", "¿Qué cosas hay en tu cuarto? ¡Dime las que veas!", ["silla", "mesa", "sillón", "estante", "escritorio", "casa", "sábana"]),
    ("s1", "s", "¿Qué cosas ricas te gusta comer?", ["sopa", "sandía", "queso", "pescado", "ensalada", "salchicha", "pasta", "arroz"]),
    ("s3", "s", "¡Mira al cielo! ¿Qué cosas ves allá arriba?", ["sol", "nubes", "estrellas", "pájaros"]),
    # --- L
    ("l2", "l", "¿A qué juegas en el recreo con tus amigos?", ["pelota", "globo", "columpio", "balón", "pelotas", "bolitas"]),
    ("l1", "l", "¿Qué animales de Bolivia conoces?", ["león", "lobo", "alpaca", "loro", "lagarto", "caracol"]),
    ("l3", "l", "¿Qué cuentos o libros te gustan?", ["libro", "lobo", "luna", "león", "lápiz"]),
    # --- P
    ("p1", "p", "¿Qué comes con tu familia? ¡Cuéntame!", ["pan", "papa", "pollo", "pescado", "pasta", "pastel", "pizza"]),
    ("p2", "p", "¡Imagina el mar! ¿Qué animalitos viven en el agua?", ["pato", "pez", "peces", "pulpo", "pingüino"]),
    ("p3", "p", "¿Qué te gusta hacer en el parque?", ["pelota", "pasear", "patinar", "columpio", "perro"]),
    # --- otros sonidos
    ("k1", "k", "¿Cómo es tu casa? ¡Cuéntame!", ["casa", "cocina", "cuarto", "cama", "comedor", "cuadro"]),
    ("g1", "g", "¿Tienes mascotas? ¿Qué animalitos hay cerca de tu casa?", ["gato", "gallina", "gallo", "hormiga", "tortuga"]),
    ("x1", "x", "¡Uy, qué sed! ¿Qué te gusta tomar?", ["jugo", "naranja", "jengibre"]),
    ("b1", "b", "¿En qué te gusta salir de paseo?", ["bus", "barco", "bicicleta", "bote"]),
    ("d1", "d", "¡Hablemos de cosas dulces! ¿Cuáles te gustan?", ["dulce", "helado", "pudín", "dona"]),
    ("f1", "f", "¿Qué animales grandes conoces?", ["elefante", "foca", "flamenco", "jirafa"]),
    ("ch1", "tʃ", "¿Qué otros dulces te gustan?", ["chocolate", "chicle", "churros", "chupetín", "chancho"]),
    ("y1", "ʝ", "¿Qué haces cuando llueve y no puedes salir a jugar?", ["lluvia", "llueve", "calle", "playa", "llave"]),
]

# Calentamiento: solo el saludo (el nombre). Después van 5 preguntas, cada una pide VARIAS palabras para tener más muestras de cada sonido.
CALENTAMIENTO = [
    ("c0", None, "¡Hola! Yo soy Foni, tu amigo. ¿Y tú cómo te llamas?", [], "👋"),
    ("c1", None, "¡Qué bonito nombre! ¿Cuántos años tienes? ¿En qué curso estás?", [], "🎂"),
    ("c2", None, "¿Con quién vives? ¿Tienes hermanitos o alguna mascota?", [], "👨‍👩‍👧"),
]

# FASE 2 de la charla: palabras con mucha carga fonética, en forma de adivinanza («completa la frase»). Cada una se pide una sola vez y en este orden; con ellas se ven
# sustituciones, omisiones, adiciones e inversiones (perro, cuchara, sol, tren, plato, rana, globo, mariposa, plátano, chocolate, ladrillos, profesora).
# (id, sonido principal, lo que dice Foni, palabras que se esperan)
FASE2 = [
    ("q4", "r", "¡Vamos a jugar a las adivinanzas! Yo te digo una pista y tú adivinas. El animal que ladra y mueve la cola es el...", ["perro"], "🐶"),
    ("q5", "ɾ", "¡Otra adivinanza! Para comer la sopa usamos una...", ["cuchara"], "🥄"),
    ("q6", "s", "¡Mira hacia arriba! Lo que brilla en el cielo de día es el...", ["sol"], "☀️"),
    ("q7", "ɾ", "El vehículo largo que anda sobre rieles es el...", ["tren"], "🚆"),
    ("q8", "p", "Vamos a la cocina. Para servir la comida usamos un...", ["plato"], "🍽️"),
    ("q9", "r", "¡Croac, croac! El animal verde que salta y croa es la...", ["rana"], "🐸"),
    ("q10", "l", "¡Qué fiesta! Lo que usamos para inflar en los cumpleaños es un...", ["globo"], "🎈"),
    ("q11", "p", "Esta es muy linda. El insecto de alas de colores que antes fue gusano es la...", ["mariposa"], "🦋"),
    ("q12", "p", "Esta es para los que tienen hambre. La fruta amarilla y dulce que comen los monos es el...", ["plátano", "platano"], "🍌"),
    ("q13", "l", "¡Qué delicia! El dulce marrón hecho de cacao es el...", ["chocolate"], "🍫"),
    ("q14", "l", "¡Vamos a construir una casa! Para construir paredes se usan los...", ["ladrillos", "ladrillo"], "🧱"),
    ("q15", "ɾ", "¡Última adivinanza! La persona que enseña en el salón de clases es la...", ["profesora", "maestra"], "👩‍🏫"),
]

# Orden de observación: primero los sonidos clave del proyecto.
ORDEN = ["r", "ɾ", "s", "l", "p"]            # la prueba rápida mide los 5 sonidos clave (el resto se mide con una grabación)
CLAVE = {"r", "ɾ", "s", "l", "p"}               # estos se intentan hasta 2 veces; los demás una sola vez (conversación más corta)
MAX_PREGUNTAS = 6      # 5 preguntas (una por sonido clave); la sexta solo se usa si una no se contesta. Más el saludo (el nombre)

# Qué letras escriben cada sonido (para saber si cae al principio, en medio o al final de la palabra).
_LETRAS = {"r": ["rr", "r"], "ɾ": ["r"], "s": ["s", "c", "z"], "l": ["l"], "p": ["p"], "k": ["c", "qu", "k"], "g": ["g"], "x": ["j", "g"],
           "b": ["b", "v"], "d": ["d"], "f": ["f"], "tʃ": ["ch"], "ɲ": ["ñ"], "ʝ": ["ll", "y"]}


def _sin_tildes(t):
    """Minúsculas y sin tildes, pero CONSERVA la ñ (si no, «años» pasaría a «anos» y se analizaría otro sonido)."""
    t = str(t).lower().replace("ñ", "")
    t = "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")
    return t.replace("", "ñ")


def _posicion(palabra, fonema):
    p = str(palabra).lower()
    letras = _LETRAS.get(fonema, [])
    if any(p.startswith(x) for x in letras):
        return "inicial"
    if any(p.endswith(x) for x in letras):
        return "final"
    return "medial"


def _como_dict(p):
    d = {"id": p[0], "fonema": p[1], "pregunta": p[2],
         "objetivos": [{"palabra": w, "fonema": p[1], "posicion": _posicion(w, p[1])} for w in p[3]]}
    if len(p) > 4:
        d["imagen"] = p[4]          # emoji de la palabra que se muestra al niño
    return d


# Comentarios cortos entre pregunta y pregunta, para que se sienta como charla y no como examen. No dicen si lo que dijo está bien o mal.
_REACCIONES = ["¡Qué divertido!", "¡Me encanta jugar contigo!", "¡Wow, qué chévere!", "¡Ja, ja, qué bien lo pasamos!", "¡Genial!", "¡Esto está muy divertido!", "¡Seguimos jugando!"]


def _con_reaccion(p, historial, nombre=None):
    ult = historial[-1] if historial else None
    if not ult or ult.get("id") in ("c0", "c1") and len(historial) < 2:
        return p
    if ult.get("dijo_no"):
        r = "No te preocupes, sigamos charlando."
    elif ult.get("otra_cosa"):
        return p                                       # el reintento de la adivinanza ya empieza con su propio «¡Qué interesante!»
    elif ult.get("voz_baja"):
        r = "¡Te escuché bajito! Dímelo un poquito más fuerte, ¿sí?"
    elif ult.get("comentario"):
        r = str(ult["comentario"]).strip()           # lo escribió el modelo de lenguaje a partir de lo que el niño contó
    elif ult.get("menciono"):
        m = [str(x) for x in ult["menciono"][:3]]
        r = f"¡Ah, {m[0] if len(m) == 1 else ', '.join(m[:-1]) + ' y ' + m[-1]}!"
    else:
        r = _REACCIONES[len(historial) % len(_REACCIONES)]
        if nombre and len(historial) % 2 == 0:
            r = f"{r[:-1]}, {nombre}{r[-1]}" if r[-1] in "!?" else f"{r}, {nombre}"
    return {**p, "pregunta": f"{r} {p['pregunta']}"}


def _aventura(escenario, fonema, intento, primera):
    from aventuras import pregunta_de_aventura
    r = pregunta_de_aventura(escenario, fonema, intento, primera)
    return (r[0], fonema, r[1], r[2], r[3]) if r else None


def siguiente_pregunta(historial, escenario=None, nombre=None, palabras=None):
    """`escenario`: aventura elegida (selva, oceano, espacio, granja) o None para las preguntas generales. `nombre`: cómo se llama el niño (para saludarlo)."""
    p = _practica(historial, palabras) if palabras else _siguiente(historial, escenario)
    return p if p.get("fin") else _con_reaccion(p, historial, nombre)


# Dibujo para practicar palabras que los modelos entrenados no tienen (las de los audios de niños de Mendeley, entre otras): sin dibujo se muestra la palabra escrita.
_DIBUJO_EXTRA = {"perro": "🐶", "luna": "🌙", "torta": "🍰", "vaso": "🥛", "zapato": "👟", "collar": "📿", "lapiz": "✏️", "raton": "🐭", "cama": "🛏️", "sol": "☀️",
                 "gato": "🐱", "boca": "👄", "casa": "🏠", "mano": "✋", "nariz": "👃", "pina": "🍍", "pelota": "⚽", "foco": "💡", "foca": "🦭", "cafe": "☕",
                 "vela": "🕯️", "bebe": "👶", "chancho": "🐷", "llave": "🔑", "payaso": "🤡", "dedo": "☝️", "boton": "🔘", "falda": "👗", "soga": "🪢", "polo": "👕",
                 "mesa": "🍽️", "rana": "🐸", "rosa": "🌹", "reloj": "⏰", "robot": "🤖", "rey": "🤴", "pera": "🍐", "loro": "🦜", "mariposa": "🦋", "toro": "🐂", "tortuga": "🐢", "arana": "🕷️", "oro": "🥇", "cara": "🙂", "sapo": "🐸", "oso": "🐻", "silla": "🪑", "sopa": "🍲", "sandia": "🍉", "leche": "🥛", "leon": "🦁", "lobo": "🐺", "libro": "📖", "limon": "🍋", "pato": "🦆", "papa": "🥔", "pan": "🍞", "pollo": "🍗", "pez": "🐟", "pizza": "🍕", "pie": "🦶", "pelo": "💇", "jaula": "🐦", "codo": "💪", "flauta": "🎶", "bote": "⛵", "bebé": "👶", "café": "☕", "piña": "🍍", "lápiz": "✏️", "ratón": "🐭", "botón": "🔘"}


def _dibujo_de(w):
    """Emoji de la palabra o, si no tiene, la palabra en mayúsculas."""
    return _DIBUJO_EXTRA.get(w) or _DIBUJO_EXTRA.get(_sin_tildes(w)) or w.upper()


def _practica(historial, palabras):
    """Práctica de las palabras que salieron mal en el informe: sin saludo, una vez cada palabra (máximo 6), con el estilo de juego sorteado al empezar.
    `palabras`: [{palabra, fonema}]."""
    from aventuras import EMOJI, PISTAS, consigna
    hechos = {t.get("id") for t in historial}
    tema = (historial[0] or {}).get("tema") if historial else None
    for k, x in enumerate(list(palabras)[:12]):
        w = str((x or {}).get("palabra") or "").strip().lower()
        if not w or f"img_{w}" in hechos:
            continue
        titulo, texto = consigna(tema, w, k)
        d = _como_dict((f"img_{w}", x.get("fonema") or None, texto, [w], EMOJI.get(w) or _dibujo_de(w)))
        return {**d, "pista": PISTAS.get(w, ""), "tema_titulo": titulo, "practica": True}
    return {"fin": True}


# ---------------------------------------------------------------- charla abierta (el test principal)
# De qué habla cada pregunta: palabras que el niño podría decir al contestarla. Sirven para entender el CONTEXTO: si a «¿qué te gusta comer?» responde «me gusta la tota»,
# «tota» no es un nombre sino «torta» dicha mal; en cambio «mi tía Tota» habla de una persona y no se marca.
_TEMAS = {
    "animales": ["perro", "gato", "rana", "ratón", "burro", "zorro", "loro", "tigre", "araña", "tortuga", "culebra", "león", "lobo", "alpaca", "lagarto", "caracol", "pato", "pez", "pulpo",
                 "pingüino", "gallina", "gallo", "hormiga", "elefante", "foca", "flamenco", "jirafa", "caballo", "vaca", "oveja", "chancho", "conejo", "mono", "oso", "serpiente", "pájaro",
                 "mariposa", "cocodrilo", "delfín", "ballena", "tiburón", "llama", "cóndor", "jaguar", "capibara"],
    "comida": ["torta", "pastel", "pan", "papa", "pollo", "pescado", "pasta", "pizza", "sopa", "sandía", "queso", "ensalada", "salchicha", "arroz", "carne", "fideos", "huevo", "leche",
               "galleta", "helado", "plátano", "manzana", "naranja", "pera", "fresa", "empanada", "hamburguesa", "milanesa", "tallarín", "puré", "chocolate"],
    "frutas": ["pera", "naranja", "mora", "fresa", "frutilla", "cereza", "manzana", "plátano", "sandía", "uva", "piña", "durazno", "limón", "mango", "papaya", "melón"],
    "juguetes": ["robot", "carro", "ruleta", "ratón", "rompecabezas", "pelota", "muñeca", "bicicleta", "trompo", "cometa", "globo", "peluche", "pistola", "patineta", "legos", "tren"],
    "transporte": ["carro", "auto", "ferrocarril", "burro", "bus", "barco", "bicicleta", "bote", "moto", "avión", "tren", "camión", "taxi", "micro", "trufi"],
    "colores": ["verde", "morado", "color", "naranja", "rojo", "azul", "amarillo", "rosado", "celeste", "negro", "blanco", "marrón", "plomo"],
    "cuarto": ["silla", "mesa", "sillón", "estante", "escritorio", "casa", "sábana", "cama", "ropero", "lámpara", "espejo", "alfombra", "almohada", "puerta", "ventana", "peluche"],
    "cielo": ["sol", "nubes", "estrellas", "pájaros", "luna", "avión", "arcoíris", "globo", "cometa", "mariposa"],
    "recreo": ["pelota", "globo", "columpio", "balón", "pelotas", "bolitas", "soga", "resbalín", "trompo", "fútbol", "escondidas", "payaso"],
    "cuentos": ["libro", "lobo", "luna", "león", "lápiz", "príncipe", "princesa", "dragón", "hada", "pirata", "cenicienta", "pinocho", "caperucita", "tortuga"],
    "mar": ["pato", "pez", "peces", "pulpo", "pingüino", "ballena", "delfín", "tiburón", "tortuga", "cangrejo", "pulpo", "foca", "medusa"],
    "parque": ["pelota", "pasear", "patinar", "columpio", "perro", "resbalín", "bicicleta", "pasto", "árbol", "correr", "jugar", "balanza"],
    "casa": ["casa", "cocina", "cuarto", "cama", "comedor", "cuadro", "baño", "sala", "patio", "jardín", "puerta", "ventana", "techo", "escalera"],
    "bebidas": ["jugo", "naranja", "jengibre", "agua", "leche", "refresco", "limonada", "gaseosa", "chocolate", "té", "café", "mate", "api"],
    "dulces": ["dulce", "helado", "pudín", "dona", "chocolate", "chicle", "churros", "chupetín", "caramelo", "torta", "galleta", "pastel", "gelatina", "caramelos"],
    "lluvia": ["lluvia", "llueve", "calle", "playa", "llave", "paraguas", "charco", "película", "dibujar", "televisión", "juego", "cuento", "pintar"],
}
_TEMA_DE = {"q4": "animales", "q5": "comida", "q6": "cielo", "q7": "transporte", "q8": "comida", "q9": "animales", "q10": "juguetes", "q11": "animales", "q12": "frutas", "q13": "dulces", "q14": "casa", "q15": "recreo", "r1": "animales", "r2": "transporte", "r3": "juguetes", "e1": "frutas", "e2": "colores", "e3": "animales", "s2": "cuarto", "s1": "comida", "s3": "cielo", "l2": "recreo",
            "l1": "animales", "l3": "cuentos", "p1": "comida", "p2": "mar", "p3": "parque", "k1": "casa", "g1": "animales", "x1": "bebidas", "b1": "transporte", "d1": "dulces",
            "ch1": "dulces", "f1": "animales", "y1": "lluvia"}


def palabras_del_tema(pregunta_id, objetivos=()):
    """Palabras que se esperan como respuesta a esa pregunta (las del tema más las objetivo)."""
    pid = pregunta_id if pregunta_id in _TEMA_DE else (pregunta_id[:-1] if str(pregunta_id).endswith("b") else pregunta_id)       # «q4b» es el reintento de «q4»
    out = list(_TEMAS.get(_TEMA_DE.get(pid, ""), []))
    for o in objetivos or []:
        w = o.get("palabra") if isinstance(o, dict) else o
        if w and w not in out:
            out.append(w)
    return out


# Palabras que, escritas antes de otra, indican que esa otra es un NOMBRE («mi tía Tota», «mi amigo Beto», «me llamo Ana»): no se marca como mal dicha.
_ANTES_DE_NOMBRE = {"tia", "tio", "abuela", "abuelo", "abuelita", "abuelito", "primo", "prima", "amigo", "amiga", "llamo", "llama", "soy", "profe", "profesor", "profesora",
                    "senor", "senora", "dona", "don", "hermano", "hermana", "vecino", "vecina", "maestra", "maestro", "padrino", "madrina", "llamado", "llamada", "con"}
_COMUNES = set("me gusta gustan la el los las un una unos unas mi mis tu tus su sus y e o u con de del en que es son soy tengo tiene tienen hay muy mucho mucha mas pero porque para por si no "
               "yo se lo al le les te nos a ya como cuando donde esta este estos estas eso esa ese aqui alli mama papa hola gracias bien mal tambien tres dos uno cuatro cinco".split())


# Palabras que delatan de qué se habla en una grabación libre (sin pregunta): «de postre» -> dulces y comida.
_CLAVES_TEMA = {
    "dulces": ["postre", "dulce", "dulces", "helado", "golosina", "caramelo"], "comida": ["comer", "comida", "comemos", "almuerzo", "cena", "desayuno", "cocina", "postre", "hambre", "rico", "rica", "plato"],
    "animales": ["animal", "animales", "mascota", "mascotas", "granja", "selva", "zoológico", "zoologico"], "juguetes": ["juguete", "juguetes", "jugar", "juego", "juegos"],
    "frutas": ["fruta", "frutas"], "colores": ["color", "colores"], "transporte": ["viajar", "viaje", "paseo", "pasear", "transporte"], "cuarto": ["cuarto", "dormitorio"],
    "cielo": ["cielo"], "mar": ["mar", "playa", "agua"], "parque": ["parque"], "casa": ["casa", "hogar"], "bebidas": ["tomar", "beber", "bebida", "sed"], "cuentos": ["cuento", "cuentos", "libro", "libros"],
    "recreo": ["recreo", "colegio", "escuela"], "lluvia": ["lluvia", "llover", "llueve"]}


def tema_de_texto(texto):
    """Palabras del tema del que habla una grabación libre: se deduce de las palabras clave que dice («de postre») y de las palabras de los temas que nombra. [] si no se sabe."""
    pals = [_sin_tildes(t) for t in re.findall(r"[a-záéíóúüñ]+", str(texto or "").lower())]
    conj = set(pals)
    temas = {t for t, claves in _CLAVES_TEMA.items() if any(_sin_tildes(c) in conj for c in claves)}
    for t, lex in _TEMAS.items():
        if sum(1 for w in lex if _sin_tildes(w) in conj) >= 2:
            temas.add(t)
    out = []
    for t in sorted(temas):
        for w in _TEMAS[t]:
            if w not in out:
                out.append(w)
    return out


def nombres_propios(texto):
    """Palabras que son nombres de persona: con mayúscula en medio de la frase o tras «tía», «amigo», «me llamo»..."""
    toks = re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+", str(texto or ""))
    out, prev = set(), ""
    for k, t in enumerate(toks):
        s = _sin_tildes(t)
        if (t[:1].isupper() and k > 0) or (prev in _ANTES_DE_NOMBRE and prev != "con" and s not in _COMUNES and len(s) >= 3):
            out.add(s)
        prev = s
    return out


def palabras_mencionadas(texto, contexto, maximo=3):
    """Las palabras del tema que el niño dijo (tal como las dijo), para que Foni las nombre al comentar: «¡Ah, perro y gato!»."""
    tema = {_sin_tildes(w) for w in contexto}
    out = []
    for t in re.findall(r"[a-záéíóúüñ]+", str(texto or "").lower()):
        if _sin_tildes(t) in tema and t not in out:
            out.append(t)
    return out[:maximo]


def clasificar_frase(texto, hallazgos, contexto=()):
    """Cada palabra de lo que dijo el niño con su resultado: bien, mal (dicha distinto), revisar, nombre (persona, no se evalúa) o sin_medir.
    Un nombre se reconoce por la mayúscula en medio de la frase o por ir después de «tía», «amigo», «me llamo»... Si la palabra es del tema de la pregunta, se evalúa."""
    toks = re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+", str(texto or ""))
    orden = {"mal": 3, "revisar": 2, "bien": 1}
    por_palabra = {}
    for h in hallazgos:
        est = str(h.get("estado", ""))
        e = "mal" if est.startswith("posible_") else "revisar" if est == "requiere_revision" else "bien" if est == "correcta" else None
        if not e:
            continue
        for clave in {_sin_tildes(h.get("palabra") or ""), _sin_tildes(h.get("objetivo") or ""), _sin_tildes(h.get("dicha") or "")}:
            if clave and orden[e] > orden.get(por_palabra.get(clave, {}).get("estado"), 0):
                por_palabra[clave] = {"estado": e, "dicha": h.get("dicha") if h.get("dicha") and _sin_tildes(h["dicha"]) != _sin_tildes(h.get("objetivo") or "") else None,
                                      "quiso": h.get("objetivo") if h.get("dicha") else None}
    tema = {_sin_tildes(w) for w in contexto}
    out, prev = [], ""
    for k, t in enumerate(toks):
        s = _sin_tildes(t)
        if s in por_palabra and not (t[:1].isupper() and k > 0 and s not in tema and prev in _ANTES_DE_NOMBRE):
            out.append({"w": t, **por_palabra[s]})
        elif (t[:1].isupper() and k > 0 and s not in tema) or (prev in _ANTES_DE_NOMBRE and s not in tema and s not in _COMUNES and len(s) >= 3 and prev != "con"):
            out.append({"w": t, "estado": "nombre"})
        else:
            out.append({"w": t, "estado": "sin_medir"})
        prev = s
    return out


def _sonidos_con_error(historial):
    """Sonidos en los que el niño ya mostró un error (sustitución, omisión, distorsión...). Cada turno puede traer `con_error` (se detectó un error en la palabra pedida)
    y `error_en` (los sonidos que fallaron). Con eso el test deja de insistir en ese sonido y pasa a otros, para encontrar otros problemas."""
    flag = set()
    pregunta_de = {q[0]: q[1] for q in FASE2}
    for t in historial:
        base = str(t.get("id") or "").rstrip("b")
        if t.get("con_error") and pregunta_de.get(base):
            flag.add(pregunta_de[base])
        flag.update(x for x in (t.get("error_en") or []) if x in CLAVE)
    return flag


def _total_previsto(historial, hechos, flag):
    """Cuántas preguntas tendrá la charla contando las ya hechas y las que faltan (las de un sonido con error se saltan)."""
    n = len(CALENTAMIENTO)
    for q in FASE2:
        if q[0] in hechos or q[1] not in flag:
            n += 1
    return n


def _charla(historial):
    """Charla abierta. Primero el saludo y conocer al niño (nombre, edad y curso, familia y mascota). Después la FASE 2: las 12 adivinanzas de FASE2, una vez cada una y en orden.
    Es ADAPTATIVA: cuando el niño ya mostró un error en un sonido (por ejemplo, dice «pedo» por «perro»), se saltan las demás palabras de ese mismo sonido y se sigue con
    las de otros sonidos, para ver si tiene otros problemas. Sin imágenes: todo hablado."""
    hechos = {t.get("id") for t in historial}
    flag = _sonidos_con_error(historial)
    total = _total_previsto(historial, hechos, flag)
    for c in CALENTAMIENTO:
        if c[0] not in hechos:
            return {**_como_dict(c), "charla": True, "total": total}
    for q in FASE2:
        if q[0] not in hechos:
            if q[1] in flag:
                continue                      # ese sonido ya mostró un error: se pasa a otro
            return {**_como_dict(q), "charla": True, "tema": _TEMA_DE.get(q[0]), "total": total, "sonidos_con_error": sorted(flag)}
        # Si hablaba de otra cosa, Foni la repite UNA vez, con cariño y una pista (sin decir que se equivocó).
        t = next((x for x in historial if x.get("id") == q[0]), None)
        if t and t.get("otra_cosa") and f"{q[0]}b" not in hechos:
            base = re.sub(r"^(¡[^!]*!\s*)+", "", q[2])
            pista = f"Te doy una pista: empieza con «{q[3][0][:2]}»."
            return {**_como_dict((f"{q[0]}b", q[1], f"¡Qué interesante! Ahora intentemos otra vez. {base} {pista}", q[3], q[4])), "charla": True, "tema": _TEMA_DE.get(q[0]), "reintento": True, "total": total}
    return {"fin": True}


def _siguiente(historial, escenario=None):
    if escenario != "imagenes":
        return _charla(historial)
    return _siguiente_imagenes(historial, escenario)


def _siguiente_imagenes(historial, escenario=None):
    """`historial`: lista de turnos ya hechos [{id, fonema, hallo_palabra: bool, dijo_no: bool}]. Devuelve la siguiente pregunta o {"fin": True}.
    Después del saludo se muestran, una por una, las imágenes de las palabras entrenadas (hasta 5 por categoría de sonido, sin repetir). Si el niño no dice
    nada, se pasa a la siguiente."""
    from aventuras import EMOJI, PISTAS, consigna, lista_de_imagenes
    hechos = {t.get("id") for t in historial}
    for c in CALENTAMIENTO[:1]:
        if c[0] not in hechos:
            return _como_dict(c)
    for k, (fon, w) in enumerate(lista_de_imagenes()):
        if f"img_{w}" not in hechos:
            tema = (historial[0] or {}).get("tema") if historial else None
            titulo, texto = consigna(tema, w, k)
            return {**_como_dict((f"img_{w}", fon, texto, [w], EMOJI[w])), "pista": PISTAS.get(w, ""), "tema_titulo": titulo}
    return {"fin": True}


_REPETIBLES = {"muy", "no", "si", "ja", "jaja", "ya", "mmm", "ah", "oh", "uy", "ay", "eh"}


def detectar_repeticiones(texto):
    """Repeticiones en lo que se escribió: la misma palabra seguida («perro perro»), o un pedacito que se repite antes de la palabra («pe pe perro», «p-p-perro»).
    Devuelve [{palabra, veces, tipo}] con tipo «repite» o «tartamudea». Una frase normal («el elefante», «la lavadora») no cuenta: el pedacito tiene que repetirse."""
    bajo = (texto or "").lower()
    toks = re.findall(r"[a-záéíóúüñ]+", bajo)
    out, i = [], 0
    # «c-u-c-u cuchara», «m-m-mamá»: pedacitos con guion; el reconocedor suele escribirlo así
    for m in re.finditer(r"\b((?:[a-záéíóúüñ]{1,3}-)+)([a-záéíóúüñ]+)(?:\s+([a-záéíóúüñ]{3,}))?", bajo):
        partes = m.group(1).rstrip("-").split("-")
        ultima = m.group(2)
        if len(ultima) <= 3:
            partes.append(ultima)
            palabra = m.group(3) or "".join(partes)
        else:
            palabra = ultima
        if len(partes) >= 3 or partes[0] == partes[1 % len(partes)] and len(partes) >= 2:
            out.append({"palabra": palabra, "veces": len(partes), "tipo": "tartamudea"})
    if out:
        return out
    while i < len(toks):
        j = i
        while j + 1 < len(toks) and toks[j + 1] == toks[i]:
            j += 1
        veces = j - i + 1
        if veces >= 2 and toks[i] not in _REPETIBLES:
            sigue = toks[j + 1] if j + 1 < len(toks) else ""
            if len(toks[i]) <= 3 and len(sigue) > len(toks[i]) and sigue.startswith(toks[i]):
                out.append({"palabra": sigue, "veces": veces, "tipo": "tartamudea"})
                j += 1
            else:
                out.append({"palabra": toks[i], "veces": veces, "tipo": "repite"})
        i = j + 1
    return out


def repeticion_en_sonidos(oidos, esperados):
    """Mira los SONIDOS que oyó wav2vec2 en la palabra: si empiezan con un bloque repetido («p e p e r o») y la palabra no lo tiene («perro»), repitió un pedazo."""
    o = [str(x) for x in (oidos or [])]
    e = [str(x) for x in (esperados or [])]
    for k in (2, 3):
        if len(o) >= 2 * k + 1 and o[:k] == o[k:2 * k] and e[:k] != e[k:2 * k] and len(o) > len(e):
            return True
    return False


def respondio_la_pregunta(objetivos, hallazgos, texto):
    """¿Contestó la adivinanza? Sí, si dijo la palabra pedida o algo muy parecido («pedo» por «perro», «ten» por «tren»), o si dijo solo una o dos palabras (lo más probable es que
    sea un intento). No, si habló de otra cosa con una frase. Sin objetivos (preguntas abiertas) siempre sí."""
    objs = [o for o in (objetivos or []) if (o.get("palabra") if isinstance(o, dict) else o)]
    if not objs or not (texto or "").strip():
        return True
    if buscar_objetivos(texto, [o if isinstance(o, dict) else {"palabra": o} for o in objs]):
        return True
    obj = {_sin_tildes(o.get("palabra") if isinstance(o, dict) else o) for o in objs}
    if any(_sin_tildes(h.get("palabra") or h.get("objetivo") or "") in obj and (h.get("dicha") or h.get("via") in ("palabra_parecida", "sonidos", "contexto")) for h in (hallazgos or [])):
        return True
    return len(re.findall(r"[a-záéíóúüñ]+", texto.lower())) <= 2


def buscar_objetivos(transcripcion, objetivos):
    """Qué palabras objetivo aparecen en lo que dijo el niño (sin tildes; acepta plurales y diminutivos simples)."""
    originales = re.findall(r"[a-záéíóúüñ]+", str(transcripcion).lower())     # tal como las dijo (con tildes y ñ)
    palabras = [_sin_tildes(w) for w in originales]
    halladas = []
    for o in objetivos:
        base = _sin_tildes(o["palabra"])
        raiz = base[:-1] if len(base) > 3 and base[-1] in "aos" else base
        k = next((i for i, p in enumerate(palabras) if p == base or (len(raiz) >= 4 and p.startswith(raiz))), None)
        dicha = originales[k] if k is not None else None
        if dicha:
            # Plural o diminutivo («perros», «perrito») se analiza tal cual lo dijo. Si es solo un error de escritura del reconocedor («sandila» por
            # «sandía»), se analiza la palabra que el niño quería decir, no la mal escrita.
            resto = _sin_tildes(dicha)[len(raiz):] if _sin_tildes(dicha).startswith(raiz) else None
            if _sin_tildes(dicha) != base and resto not in ("o", "a", "os", "as", "s", "es", "ito", "ita", "itos", "itas", "illo", "illa", "cito", "cita"):
                dicha = o["palabra"]
            halladas.append({**o, "dicha": dicha})      # `dicha` es la palabra tal como la dijo el niño (perrito, perros...)
    return halladas


def dijo_no(transcripcion):
    t = _sin_tildes(transcripcion).strip()
    return bool(re.match(r"^(no|no se|no lo se|no conozco|no se cual|ni idea)\b", t)) or t in ("", "no")


# ---------------------------------------------------------------- palabras dichas MAL (el reconocedor de texto no las entiende)
def _coste(a, b):
    """Costo de confundir dos sonidos al buscar la palabra: 0 si son iguales, 0.5 entre vocales, 0.5 entre las dos erres, 1 en el resto."""
    if a == b:
        return 0.0
    vocales = set("aeiouɑɛɪɔʊəɨ")
    if a[:1] in vocales and b[:1] in vocales:
        return 0.5
    if {a, b} <= {"r", "ɾ"}:
        return 0.5
    return 1.0


def mejor_ventana(esperados, oidos):
    """Busca en lo que se OYÓ (fonemas de toda la respuesta) el tramo que más se parece a los fonemas `esperados` de una palabra.
    Devuelve (distancia_normalizada, ventana, inicio, fin): la ventana son los fonemas oídos en ese tramo y inicio/fin sus posiciones. Inicio y fin libres."""
    m, n = len(esperados), len(oidos)
    if not m or not n:
        return 1.0, [], 0, 0
    INF = 1e9
    D = [[0.0] * (n + 1) for _ in range(m + 1)]        # D[i][j]: costo de alinear esperados[:i] terminando en oidos[:j]
    ini = [[0] * (n + 1) for _ in range(m + 1)]
    for i in range(1, m + 1):
        D[i][0] = float(i)
    for j in range(n + 1):
        ini[0][j] = j
    for i in range(1, m + 1):
        for j in range(1, n + 1):
            sust = D[i - 1][j - 1] + _coste(esperados[i - 1], oidos[j - 1])
            borrar = D[i - 1][j] + 1.0         # un sonido esperado que no se oyó
            insertar = D[i][j - 1] + 1.0       # un sonido oído de más
            mejor = min(sust, borrar, insertar)
            D[i][j] = mejor
            ini[i][j] = ini[i - 1][j - 1] if mejor == sust else (ini[i - 1][j] if mejor == borrar else ini[i][j - 1])
    j_fin = min(range(n + 1), key=lambda j: D[m][j])
    return D[m][j_fin] / m, list(oidos[ini[m][j_fin]:j_fin]), ini[m][j_fin], j_fin


def buscar_intentos(oidos, objetivos, fonemas_de, normalizar, ya_halladas=(), minimo=3):
    """Intenta reconocer, por SONIDOS, cuál de las palabras objetivo quiso decir el niño aunque la dijo mal («poa» por «pato» o «pera»).
    Devuelve la mejor candidata con sus alternativas parecidas, o None. Para no inventar, exige un parecido alto: hasta 40 % de diferencia en palabras
    de 4 o más sonidos y hasta 34 % en las de 3."""
    def limpiar(fs):
        sal = []
        for f in fs:
            f = normalizar(f)
            if not f:
                continue
            sal += [f[0], f[1]] if re.fullmatch(r"[aeo][ʊɪ]", f) else [f]      # un diptongo escrito en un símbolo (aɪ, aʊ...) son dos sonidos
        return sal
    oidos = limpiar(oidos)
    ya = {_sin_tildes(h["palabra"]) for h in ya_halladas}
    # Los sonidos que ya explica una palabra que SÍ se entendió (el niño dijo «león») se tapan: no pueden ser otra palabra («lobo»).
    for h in ya_halladas:
        e = limpiar(fonemas_de(h["palabra"]))
        if not e:
            continue
        d, _, i0, i1 = mejor_ventana(e, oidos)
        if d <= 0.4:
            for k in range(i0, i1):
                oidos[k] = "#"
    cands = []
    for o in objetivos:
        if _sin_tildes(o["palabra"]) in ya:
            continue
        esp = limpiar(fonemas_de(o["palabra"]))
        if len(esp) < minimo:
            continue
        dist, ventana, i0, i1 = mejor_ventana(esp, oidos)
        limite = 0.4 if len(esp) >= 4 else 0.34
        if "#" in ventana:
            continue
        if dist <= limite and ventana and abs(len(ventana) - len(esp)) <= 2:
            cands.append({**o, "dicha": None, "distancia": round(dist, 2), "ventana": ventana, "esperados": esp, "tramo": (i0, i1)})
    if not cands:
        return None
    cands.sort(key=lambda c: c["distancia"])
    mejor = cands[0]
    mejor["alternativas"] = [c["palabra"] for c in cands[1:] if c["distancia"] <= mejor["distancia"] + 0.15]
    return mejor
