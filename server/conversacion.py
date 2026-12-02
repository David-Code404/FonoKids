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
    ("r1", "r", "Juguemos a los animales. Dime tres animales que te gusten.", ["perro", "ratón", "rana", "burro", "zorro"]),
    ("r2", "r", "Ahora, ¿en qué te vas cuando sales a pasear con tu familia?", ["carro", "auto", "ferrocarril", "burro"]),
    ("r3", "r", "Dime con qué juguetes te gusta jugar.", ["robot", "carro", "ruleta", "ratón", "rompecabezas"]),
    # --- R suave
    ("e1", "ɾ", "Ahora las frutas. Dime tres frutas que te gusten.", ["pera", "naranja", "mora", "fresa", "frutilla", "cereza"]),
    ("e2", "ɾ", "Dime tus colores favoritos.", ["verde", "morado", "color", "naranja"]),
    ("e3", "ɾ", "Imagina que vamos a la selva. ¿Qué animales ves?", ["loro", "tigre", "araña", "tortuga", "culebra"]),
    # --- S
    ("s2", "s", "Ahora tu cuarto. Dime tres cosas que hay en tu cuarto.", ["silla", "mesa", "sillón", "estante", "escritorio", "casa", "sábana"]),
    ("s1", "s", "Dime tres cosas ricas que te gusta comer.", ["sopa", "sandía", "queso", "pescado", "ensalada", "salchicha", "pasta", "arroz"]),
    ("s3", "s", "Mira hacia arriba. ¿Qué cosas ves en el cielo?", ["sol", "nubes", "estrellas", "pájaros"]),
    # --- L
    ("l2", "l", "Dime tres cosas con las que juegas en el recreo.", ["pelota", "globo", "columpio", "balón", "pelotas", "bolitas"]),
    ("l1", "l", "Dime tres animales de Bolivia que conozcas.", ["león", "lobo", "alpaca", "loro", "lagarto", "caracol"]),
    ("l3", "l", "Dime qué cuentos o libros te gustan.", ["libro", "lobo", "luna", "león", "lápiz"]),
    # --- P
    ("p1", "p", "Ahora la comida. Dime tres cosas que comes con tu familia.", ["pan", "papa", "pollo", "pescado", "pasta", "pastel", "pizza"]),
    ("p2", "p", "Imagina el mar. ¿Qué animales viven en el agua?", ["pato", "pez", "peces", "pulpo", "pingüino"]),
    ("p3", "p", "Dime qué te gusta hacer en el parque.", ["pelota", "pasear", "patinar", "columpio", "perro"]),
    # --- otros sonidos
    ("k1", "k", "Quiero conocer tu casa. ¿Cómo es? Cuéntame.", ["casa", "cocina", "cuarto", "cama", "comedor", "cuadro"]),
    ("g1", "g", "¿Tienes mascotas, o qué animales ves cerca de tu casa?", ["gato", "gallina", "gallo", "hormiga", "tortuga"]),
    ("x1", "x", "Uy, qué sed. ¿Qué te gusta tomar a ti?", ["jugo", "naranja", "jengibre"]),
    ("b1", "b", "¿Y cómo te gusta salir de paseo? ¿En qué te subes?", ["bus", "barco", "bicicleta", "bote"]),
    ("d1", "d", "¡Ahora hablemos de cosas dulces! ¿Cuáles te gustan?", ["dulce", "helado", "pudín", "dona"]),
    ("f1", "f", "¿Y qué animales grandes conoces? Cuéntame.", ["elefante", "foca", "flamenco", "jirafa"]),
    ("ch1", "tʃ", "¿Y qué otros dulces te gustan?", ["chocolate", "chicle", "churros", "chupetín", "chancho"]),
    ("y1", "ʝ", "¿Y qué haces cuando llueve y no puedes salir a jugar?", ["lluvia", "llueve", "calle", "playa", "llave"]),
]

# Calentamiento: solo el saludo (el nombre). Después van 5 preguntas, cada una pide VARIAS palabras para tener más muestras de cada sonido.
CALENTAMIENTO = [
    ("c0", None, "¡Hola! Yo soy Foni, tu amigo. ¿Y tú cómo te llamas?", []),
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
_REACCIONES = ["¡Qué bien!", "¡Qué divertido!", "¡Me encanta!", "¡Ajá, qué interesante!", "¡Qué chévere!", "¡Muy bien, sigamos charlando!"]


def _con_reaccion(p, historial, nombre=None):
    ult = historial[-1] if historial else None
    if not ult or ult.get("id") in ("c0", "c1") and len(historial) < 2:
        return p
    if ult.get("dijo_no"):
        r = "No te preocupes, sigamos charlando."
    else:
        r = _REACCIONES[len(historial) % len(_REACCIONES)]
        if nombre and len(historial) % 2 == 0:
            r = f"{r[:-1]}, {nombre}{r[-1]}" if r[-1] in "!?" else f"{r}, {nombre}"
    return {**p, "pregunta": f"{r} {p['pregunta']}"}


def _aventura(escenario, fonema, intento, primera):
    from aventuras import pregunta_de_aventura
    r = pregunta_de_aventura(escenario, fonema, intento, primera)
    return (r[0], fonema, r[1], r[2], r[3]) if r else None


def siguiente_pregunta(historial, escenario=None, nombre=None):
    """`escenario`: aventura elegida (selva, oceano, espacio, granja) o None para las preguntas generales. `nombre`: cómo se llama el niño (para saludarlo)."""
    p = _siguiente(historial, escenario)
    return p if p.get("fin") else _con_reaccion(p, historial, nombre)


def _siguiente(historial, escenario=None):
    """`historial`: lista de turnos ya hechos [{id, fonema, hallo_palabra: bool, dijo_no: bool}]. Devuelve la siguiente pregunta o {"fin": True}.
    Después del saludo se muestran, una por una, las imágenes de las palabras entrenadas (hasta 5 por categoría de sonido, sin repetir). Si el niño no dice
    nada, se pasa a la siguiente."""
    from aventuras import EMOJI, PISTAS, PREGUNTAS_IMAGEN, lista_de_imagenes
    hechos = {t.get("id") for t in historial}
    for c in CALENTAMIENTO:
        if c[0] not in hechos:
            return _como_dict(c)
    for k, (fon, w) in enumerate(lista_de_imagenes()):
        if f"img_{w}" not in hechos:
            return {**_como_dict((f"img_{w}", fon, PREGUNTAS_IMAGEN[k % len(PREGUNTAS_IMAGEN)], [w], EMOJI[w])), "pista": PISTAS.get(w, "")}
    return {"fin": True}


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
