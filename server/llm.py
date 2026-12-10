"""Modelo de lenguaje LOCAL (Qwen2.5-1.5B-Instruct) para entender el CONTEXTO de lo que dijo el niño.

Para qué sirve (y para qué no):
  · Propone qué palabra quiso decir el niño cuando el reconocedor escribió otra («el pedo corre por el parque» -> «pedo» quería ser «perro»).
  · Redacta un comentario corto y amable de Foni sobre lo que el niño contó.
Lo que NO hace: decidir si hubo un error. Eso lo decide wav2vec2 (los sonidos oídos): una palabra solo se marca mal dicha si el LLM la propone Y los sonidos
lo confirman (ver archivo.rescatar_en_contexto y archivo._corrobora). Todo corre en este equipo: nada del niño sale a internet.
"""
import os
import re
import threading
import time

RUTA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models", "llm", "Qwen2.5-1.5B-Instruct")
_E = {"modelo": None, "tok": None, "fallo": None, "dispositivo": None}
_CANDADO = threading.Lock()
_CACHE = {}


def disponible():
    if os.environ.get("FONOKIDS_SIN_LLM") == "1":          # para comparar o si la tarjeta gráfica no alcanza
        return False
    return os.path.isdir(RUTA) and any(f.endswith(".safetensors") for f in os.listdir(RUTA)) and _E["fallo"] is None


def listo():
    return _E["modelo"] is not None


def _cargar():
    if _E["modelo"] is not None or _E["fallo"] is not None:
        return _E["modelo"] is not None
    with _CANDADO:
        if _E["modelo"] is not None:
            return True
        try:
            import torch
            from transformers import AutoModelForCausalLM, AutoTokenizer
            t0 = time.time()
            tok = AutoTokenizer.from_pretrained(RUTA)
            usa_gpu = False
            if torch.cuda.is_available():
                libre, _ = torch.cuda.mem_get_info()
                # En media precisión pesa ~3 GB. Con menos de 6,5 GB libres, los modelos de audio se quedan sin margen y TODO el análisis se vuelve 7 veces más lento
                # (medido en una GTX 1660 Ti de 6 GB): en ese caso corre en el procesador.
                usa_gpu = libre > 6.5 * 2 ** 30 and os.environ.get("FONOKIDS_LLM_CPU") != "1"
            if usa_gpu:
                modelo = AutoModelForCausalLM.from_pretrained(RUTA, dtype=torch.float16).to("cuda")
            else:
                modelo = AutoModelForCausalLM.from_pretrained(RUTA, dtype=torch.float32)
            modelo.eval()
            _E.update(modelo=modelo, tok=tok, dispositivo="cuda" if usa_gpu else "cpu")
            print(f"[llm] Qwen2.5-1.5B listo en {_E['dispositivo']} ({time.time() - t0:.0f} s)", flush=True)
            return True
        except Exception as e:
            _E["fallo"] = str(e)
            print(f"[llm] No se pudo cargar el modelo de lenguaje ({e}). Se sigue con las listas de palabras.", flush=True)
            return False


_PREFIJO = {}


def _generar(mensajes, max_tokens=90, prefijo=None):
    """Respuesta del modelo (voraz). Si el comienzo del mensaje es siempre el mismo (instrucciones y ejemplos), se calcula UNA vez y se guarda: así cada frase nueva
    solo cuesta sus pocas palabras y no todo el texto de nuevo (en el procesador pasa de ~8 s a ~3 s)."""
    import copy
    import torch
    tok, modelo = _E["tok"], _E["modelo"]
    texto = tok.apply_chat_template(mensajes, tokenize=False, add_generation_prompt=True)
    entrada = tok(texto, return_tensors="pt").to(modelo.device)
    ids = entrada["input_ids"]
    kw = {}
    if prefijo is not None:
        if prefijo not in _PREFIJO:
            t_pre = tok.apply_chat_template(mensajes[:-1], tokenize=False, add_generation_prompt=False)
            ids_pre = tok(t_pre, return_tensors="pt").to(modelo.device)["input_ids"]
            if ids.shape[1] > ids_pre.shape[1] and bool((ids[0, :ids_pre.shape[1]] == ids_pre[0]).all()):
                with torch.inference_mode():
                    _PREFIJO[prefijo] = (ids_pre, modelo(ids_pre, use_cache=True).past_key_values)
            else:
                _PREFIJO[prefijo] = None
        c = _PREFIJO[prefijo]
        if c is not None and ids.shape[1] > c[0].shape[1] and bool((ids[0, :c[0].shape[1]] == c[0][0]).all()):
            kw["past_key_values"] = copy.deepcopy(c[1])
    with torch.inference_mode():
        salida = modelo.generate(input_ids=ids, attention_mask=entrada["attention_mask"], max_new_tokens=max_tokens, do_sample=False, pad_token_id=tok.eos_token_id, **kw)
    return tok.decode(salida[0][ids.shape[1]:], skip_special_tokens=True).strip()


_SISTEMA_PALABRAS = (
    "Eres un fonoaudiólogo que revisa frases dichas por niños de 6 a 9 años que hablan español. Un reconocedor de voz escribió la frase tal como SONÓ. "
    "Cuando el niño cambia, omite o agrega un sonido, la palabra sale escrita como OTRA palabra (a veces real, a veces inventada) y la frase pierde sentido. "
    "Busca SOLO las palabras que no tienen sentido en esa frase y que se parecen, con un sonido distinto, a otra palabra del español que sí lo tendría. "
    "No corrijas gramática ni cambies palabras correctas. Un nombre propio (Tota, Pedro) no es un error. "
    "Responde en una línea: dicha=quiso (separadas por coma si son varias), o NADA si todas las palabras tienen sentido."
)
_EJEMPLOS = [
    ("el pedo corre por el parque", "pedo=perro"),
    ("me gusta la tota de chocolate", "tota=torta"),
    ("mi tía Tota es muy buena", "NADA"),
    ("yo quiero una fesa con crema", "fesa=fresa"),
    ("mi gato come pescado en la casa", "NADA"),
    ("el cato duerme en mi cama", "cato=gato"),
    ("el pato nada en el lago", "NADA"),
    ("de postre quiero un elado y una tota", "elado=helado, tota=torta"),
    ("mi mamá cocina una sopa rica", "NADA"),
    ("en el parque juego con mi pelota y mi amigo Pedro", "NADA"),
    ("mi hermano tiene un lobo de juguete y un sapato", "sapato=zapato"),
    ("voy a la escuela en bus", "NADA"),
    ("el bebé toma leche y duerme en la cuna", "NADA"),
    ("me gusta el pollo con aroz", "aroz=arroz"),
]


def palabras_mal_dichas(frase):
    """Pares [{dicha, quiso}] que el modelo de lenguaje propone para una frase. NO son errores confirmados: hay que verificarlos con los sonidos. [] si no hay modelo."""
    frase = re.sub(r"\s+", " ", re.sub(r"[.,;:¡!¿?«»\"…]", " ", (frase or ""))).strip()          # los ejemplos van sin signos: con un punto final el modelo se distrae
    if len(frase) < 6 or not disponible() or not _cargar():
        return []
    if frase in _CACHE:
        return _CACHE[frase]
    mensajes = [{"role": "system", "content": _SISTEMA_PALABRAS}]
    for f, r in _EJEMPLOS:
        mensajes += [{"role": "user", "content": f}, {"role": "assistant", "content": r}]
    mensajes.append({"role": "user", "content": frase})
    pares = []
    try:
        with _CANDADO:
            crudo = _generar(mensajes, max_tokens=24, prefijo="palabras")
        linea = crudo.strip().split("\n")[0]
        for trozo in linea.split(","):
            if "=" not in trozo:
                continue
            d, q = (x.strip().lower().strip("«»\"'. ") for x in trozo.split("=", 1))
            if d and q and d != q and re.fullmatch(r"[a-záéíóúüñ]+", d) and re.fullmatch(r"[a-záéíóúüñ]+", q):
                pares.append({"dicha": d, "quiso": q})
    except Exception as e:
        print(f"[llm] No se pudo leer la respuesta ({e}).", flush=True)
    _CACHE[frase] = pares
    return pares


_SISTEMA_FONI = (
    "Eres Foni, un amigo simpático de niños de 6 a 9 años. Respondes SIEMPRE en español, con UNA frase corta (máximo 12 palabras), amable y alegre, "
    "que muestre que escuchaste lo que el niño contó. Sin preguntas, sin consejos, sin corregirlo, sin criticar cómo habla y sin inventar datos que él no dijo."
)


def comentario_de_foni(respuesta, nombre=None):
    """Una frase corta de Foni que reacciona a lo que el niño contó. None si no hay modelo o la frase generada no sirve (el llamador usa su plantilla)."""
    respuesta = (respuesta or "").strip()
    # Apagado por defecto: con un modelo de 1,5 mil millones de parámetros el español de la frase a veces sale mal («¡Sopa delicioso!»), y a un niño se le habla bien.
    if os.environ.get("FONOKIDS_LLM_COMENTARIOS") != "1" or len(respuesta) < 4 or not disponible() or not _cargar():
        return None
    mensajes = [{"role": "system", "content": _SISTEMA_FONI},
                {"role": "user", "content": "El niño dijo: «me gusta el chocolate y los helados»"}, {"role": "assistant", "content": "¡Mmm, qué ricos son el chocolate y los helados!"},
                {"role": "user", "content": "El niño dijo: «tengo un perro que se llama Max»"}, {"role": "assistant", "content": "¡Qué lindo, Max suena muy divertido!"},
                {"role": "user", "content": f"El niño dijo: «{respuesta}»"}]
    try:
        with _CANDADO:
            t = _generar(mensajes, max_tokens=30)
    except Exception as e:
        print(f"[llm] No se pudo generar el comentario ({e}).", flush=True)
        return None
    t = t.strip().split("\n")[0].strip()
    # La frase tiene que ser corta, en español, sin preguntas ni caracteres raros; si no, se usa la plantilla.
    if not (6 <= len(t) <= 90) or "?" in t or "¿" in t or len(t.split()) < 2 or re.search(r"[\u4e00-\u9fff\d]", t):
        return None
    if re.search(r"\b(the|you|is|and)\b", t, re.I):
        return None
    return t
