"""Análisis de una GRABACIÓN (video o audio) de un niño hablando libremente.

Pasos: sacar el audio del archivo -> partirlo en frases en las pausas -> por cada frase, control de calidad, transcripción en español y, por cada
palabra, el mismo análisis que en la conversación (puntaje por sonido con wav2vec2 y sonidos que se oyeron). El resultado son «hallazgos»: una
fila por palabra y por sonido de interés (R, S, L, P...), listos para armar el análisis final.
"""
import os
import re
import unicodedata
import tempfile
import wave

import numpy as np

SR = 16000
MAX_SEGUNDOS_ARCHIVO = 300           # se analizan como máximo 5 minutos
MAX_PALABRAS = 160                   # tope de palabras analizadas por archivo (para no tardar de más)
CLAVE = {"r", "ɾ", "s", "l", "p", "k", "g", "x", "b", "d", "f", "tʃ", "ɲ", "ʝ"}


def a_clave(f):
    return "g" if f in ("ɡ", "g") else f


class SinAudio(Exception):
    pass


def extraer_audio_16k(ruta):
    """Audio mono de 16 kHz (float32 en [-1, 1]) de un video o audio cualquiera (mp4, webm, mov, mp3, wav...)."""
    import av
    try:
        c = av.open(ruta)
    except Exception as e:
        raise SinAudio(f"No pude abrir el archivo: {e}")
    try:
        flujos = [s for s in c.streams if s.type == "audio"]
        if not flujos:
            raise SinAudio("El archivo no tiene audio (solo imagen).")
        res = av.AudioResampler(format="s16", layout="mono", rate=SR)
        partes = []

        def guardar(frames):
            if frames is None:
                return
            if not isinstance(frames, (list, tuple)):
                frames = [frames]
            for f in frames:
                a = f.to_ndarray().reshape(-1)
                partes.append(a)

        for frame in c.decode(flujos[0]):
            guardar(res.resample(frame))
        guardar(res.resample(None))
    finally:
        c.close()
    if not partes:
        raise SinAudio("No se pudo leer el audio del archivo.")
    return np.concatenate(partes).astype(np.float32) / 32768.0


def partir(x, sr=SR, max_s=12.0, min_pausa=0.3):
    """Parte el audio en frases cortando en las pausas (silencios de al menos `min_pausa` s); ninguna pasa de `max_s` segundos.
    Devuelve [(inicio, fin)] en muestras, sin los tramos sin voz."""
    hop = int(0.02 * sr)
    n = len(x) // hop
    if n < 10:
        return []
    rms = np.sqrt((x[: n * hop].reshape(n, hop) ** 2).mean(1))
    umbral = max(0.008, 0.12 * float(np.percentile(rms, 90)))
    sil = rms < umbral
    cortes, i = [], 0
    while i < n:
        if sil[i]:
            j = i
            while j < n and sil[j]:
                j += 1
            if (j - i) * 0.02 >= min_pausa:
                cortes.append((i + j) // 2)
            i = j
        else:
            i += 1
    segs, ini, maxf = [], 0, int(max_s / 0.02)
    while ini < n:
        limite = ini + maxf
        ok = [c for c in cortes if ini + 75 <= c <= limite]
        fin = n if n <= limite else (ok[-1] if ok else limite)
        segs.append((ini, fin))
        ini = fin
    salida = []
    for a, b in segs:
        habla =float((rms[a:b] >= umbral).mean()) if b > a else 0.0
        if (b - a) * 0.02 >= 0.6 and habla > 0.15:
            salida.append((a * hop, min(b * hop, len(x))))
    return salida


def _escribir_wav(ruta, x):
    with wave.open(ruta, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


_LEXICO = {}


def _lexico(deps, ev):
    """Palabras que un niño suele decir (las de las aventuras, el banco de preguntas y las de práctica) con sus sonidos: sirven para reconocer que una palabra
    escrita por el reconocedor («estellas») es una palabra real dicha mal («estrellas»)."""
    if _LEXICO:
        return _LEXICO
    pals = set()
    try:
        import aventuras
        import conversacion as cv
        for e in aventuras.ESCENARIOS.values():
            for q in e["preguntas"].values():
                pals.update(q[2])
        for q in cv._BANCO:
            pals.update(q[3])
    except Exception:
        pass
    pals.update(["capibara", "perro", "carro", "rana", "ratón", "ropa", "pera", "loro", "sapo", "casa", "luna", "lápiz", "pelota", "pato", "papa", "estrella", "estrellas",
                 "cucaracha", "mariposa", "naranja", "tortuga", "gato", "caballo", "elefante", "jirafa", "dinosaurio", "pájaro", "tigre", "plátano", "pizza", "ensalada"])
    for w in pals:
        if len(w) < 4 or " " in w:
            continue
        try:
            _LEXICO[w.lower()] = [ev.norm(f) for f in deps["texto_a_fonemas"](w)]
        except Exception:
            pass
    return _LEXICO


def _alinear(esp, pro):
    """Diferencias entre los sonidos esperados `esp` y los producidos `pro` (distancia de edición con sus operaciones)."""
    n, m = len(esp), len(pro)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        d[i][0] = i
    for j in range(m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (esp[i - 1] != pro[j - 1]))
    ops, i, j = [], n, m
    while i > 0 or j > 0:
        if i > 0 and j > 0 and d[i][j] == d[i - 1][j - 1] + (esp[i - 1] != pro[j - 1]):
            if esp[i - 1] != pro[j - 1]:
                ops.append(("sustitucion", i - 1, esp[i - 1], pro[j - 1]))
            i, j = i - 1, j - 1
        elif i > 0 and d[i][j] == d[i - 1][j] + 1:
            ops.append(("omision", i - 1, esp[i - 1], None))
            i -= 1
        else:
            ops.append(("adicion", i, None, pro[j - 1]))
            j -= 1
    return d[n][m], list(reversed(ops))


def rescatar_palabra(w, deps, ev):
    """Si el reconocedor escribió una palabra que NO existe («estellas») pero a un solo sonido de distancia hay una palabra real conocida («estrellas»), lo más
    probable es que el niño dijo mal esa palabra real. Devuelve {palabra, esperados, producidos, errores} o None. Solo con un candidato claro."""
    lex = _lexico(deps, ev)
    if not lex or w in lex:
        return None
    try:
        pro = [ev.norm(f) for f in deps["texto_a_fonemas"](w)]
    except Exception:
        return None
    cands = []
    for lw, lp in lex.items():
        if len(lp) < 5 or abs(len(lp) - len(pro)) > 1:
            continue
        dist, ops = _alinear(lp, pro)
        if dist == 1:
            cands.append((lw, lp, ops))
    if len(cands) != 1:
        return None
    lw, lp, ops = cands[0]
    pos = lambda i: "inicial" if i == 0 else "final" if i >= len(lp) - 1 else "medial"
    errores = [{"indice": i, "posicion": pos(i), "esperado": e, "producido": pr, "objetivo": a_clave(e or pr or "") in CLAVE, "score_gop": None, "tipo": t,
                "evidencia": f"El reconocedor escribió «{w}», que no es una palabra; se parece a «{lw}» con un sonido distinto.", "confianza": 0.5, "revisar": True}
               for t, i, e, pr in ops]
    return {"palabra": lw, "esperados": lp, "producidos": pro, "errores": errores}


_sin_t = lambda t: "".join(c for c in unicodedata.normalize("NFD", str(t).lower().replace("ñ", "#")) if unicodedata.category(c) != "Mn").replace("#", "ñ")


def _inversion(esp, pro):
    """«cocholate» por «chocolate», «mapirosa» por «mariposa»: los mismos sonidos con dos de ellos cambiados de lugar. Devuelve las dos operaciones o None."""
    if len(esp) != len(pro):
        return None
    dif = [i for i in range(len(esp)) if esp[i] != pro[i]]
    if len(dif) == 2 and esp[dif[0]] == pro[dif[1]] and esp[dif[1]] == pro[dif[0]]:
        return [("inversion", i, esp[i], pro[i]) for i in dif]
    return None


def rescatar_en_contexto(w, palabras_contexto, deps, ev):
    """Respuesta a una pregunta abierta («¿qué te gusta comer?»): si el reconocedor escribió una palabra que no está entre las esperadas («tota») pero a UN solo sonido de
    distancia hay una palabra del tema («torta»), el niño dijo mal esa palabra. Solo con un candidato claro. Devuelve {palabra, esperados, producidos, errores} o None."""
    try:
        pro = [ev.norm(f) for f in deps["texto_a_fonemas"](w)]
    except Exception:
        return None
    cands = []
    for cw in dict.fromkeys(palabras_contexto):
        if " " in cw or cw == w:
            continue
        # «corre» / «correr», «pasea» / «pasear», «perros» / «perro»: es otra forma de la misma palabra, no una palabra mal dicha.
        wn, cn = _sin_t(w), _sin_t(cw)
        if cn.startswith(wn) or wn.startswith(cn):
            continue
        try:
            lp = [ev.norm(f) for f in deps["texto_a_fonemas"](cw)]
        except Exception:
            continue
        if len(lp) < 4 or abs(len(lp) - len(pro)) > 1:
            continue
        dist, ops = _alinear(lp, pro)
        inv = _inversion(lp, pro)
        if inv:
            dist, ops = 1, inv
        if dist == 1:
            cands.append((cw, lp, ops))
    if len(cands) != 1:
        return None
    lw, lp, ops = cands[0]
    pos = lambda i: "inicial" if i == 0 else "final" if i >= len(lp) - 1 else "medial"
    errores = [{"indice": i, "posicion": pos(i), "esperado": e, "producido": pr, "objetivo": a_clave(e or pr or "") in CLAVE, "score_gop": None, "tipo": t,
                "evidencia": f"Se oyó «{w}», que no es una palabra de este tema; se parece a «{lw}» con un sonido distinto.", "confianza": 0.55, "revisar": True}
               for t, i, e, pr in ops]
    return {"palabra": lw, "esperados": lp, "producidos": pro, "errores": errores, "dicha": w}


def rescate_por_texto(texto, objetivo, deps, ev):
    """El niño responde a UNA imagen y se sabe qué palabra debía decir (`objetivo`). Si el reconocedor escribió OTRA palabra que está a UN solo sonido de distancia
    («opa» por «sopa», «gobo» por «globo», «pelo» por «perro»), lo más probable es que sea la palabra pedida dicha con un sonido de menos o cambiado: se
    compara sonido por sonido. Devuelve {palabra, esperados, producidos, errores, dicha} o None."""
    try:
        esp = [ev.norm(f) for f in deps["texto_a_fonemas"](objetivo)]
    except Exception:
        return None
    if len(esp) < 4:
        return None
    base = "".join(c for c in unicodedata.normalize("NFD", objetivo.lower().replace("ñ", "\0")) if unicodedata.category(c) != "Mn").replace("\0", "ñ")
    mejor = None
    for w2 in re.findall(r"[a-záéíóúüñ]+", (texto or "").lower()):
        w2s = "".join(c for c in unicodedata.normalize("NFD", w2.replace("ñ", "\0")) if unicodedata.category(c) != "Mn").replace("\0", "ñ")
        if len(w2s) < 3 or w2s == base:
            continue
        try:
            pro = [ev.norm(f) for f in deps["texto_a_fonemas"](w2)]
        except Exception:
            continue
        if abs(len(pro) - len(esp)) > 1:
            continue
        dist, ops = _alinear(esp, pro)
        inv = _inversion(esp, pro)
        if inv:
            dist, ops = 1, inv
        if dist == 1 and (mejor is None):
            mejor = (w2, pro, ops)
    if not mejor:
        return None
    w2, pro, ops = mejor
    pos = lambda i: "inicial" if i == 0 else "final" if i >= len(esp) - 1 else "medial"
    errores = [{"indice": i, "posicion": pos(i), "esperado": e, "producido": pr, "objetivo": a_clave(e or pr or "") in CLAVE, "score_gop": None, "tipo": t,
                "evidencia": f"Debía decir «{objetivo}» y se oyó «{w2}», que se diferencia en un solo sonido.", "confianza": 0.6, "revisar": False}
               for t, i, e, pr in ops]
    return {"palabra": objetivo, "esperados": esp, "producidos": pro, "errores": errores, "dicha": w2}


_VOCALES = set("aeiouɑɐɒɔɛɜɪʊəɨɯøœyæ")
# Sonidos que salen en lugar de la S cuando se distorsiona: «sh» (vasho), «ch» y la S con la lengua entre los dientes («th»).
_SH = {"ʃ": "sh", "ɕ": "sh", "ʂ": "sh", "ʒ": "sh", "ʑ": "sh", "tɕ": "ch", "tʃ": "ch", "tʂ": "ch", "dʒ": "ch"}
_TH = {"θ": "th", "ð": "th"}


def _limpio(f):
    f = "".join(c for c in (f or "") if not c.isdigit()).replace("ː", "").replace("ˈ", "").replace("ˌ", "").replace("ʰ", "").strip()
    return "V" if f and f[0] in _VOCALES else f


def distorsion_de_s(esperados, producidos):
    """Si en el lugar de una S esperada el reconocedor oyó una «sh»/«ch» (vasho) o una «th» (lengua entre los dientes), devuelve ese error como DISTORSIÓN
    (la S sigue siendo una S, pero sonó distinta). Las vocales se comparan sin detalle (el reconocedor las marca con tonos y variantes)."""
    esp = [_limpio(f) for f in esperados]
    pro = [_limpio(f) for f in producidos if _limpio(f)]
    if "s" not in esp or not pro:
        return []
    errores, i = [], 0
    for tipo, e, p in ev_alinear(esp, pro):
        if tipo == "match" or tipo == "sub" or tipo == "del":
            if e == "s" and tipo == "sub" and (p in _SH or p in _TH):
                nom = _SH.get(p) or _TH.get(p)
                pos = "inicial" if i == 0 else "final" if i >= len(esp) - 1 else "medial"
                errores.append({"indice": i, "posicion": pos, "esperado": "s", "producido": p, "objetivo": True, "score_gop": None, "tipo": "distorsion",
                                "evidencia": f"En lugar de /s/ se oyó una «{nom}» (/{p}/): la S salió distorsionada.", "confianza": 0.6, "revisar": False})
            i += 1
    return errores


def _corrobora(resc, libre):
    """¿El reconocedor de sonidos (`libre`) también falla en el MISMO sonido que marcó la palabra parecida? Compara con las vocales sin detalle.
    Si no hay sonidos reconocidos no se puede comprobar y no se acepta."""
    pro = [_limpio(f) for f in libre if _limpio(f)]
    if not pro:
        return False
    esp = [_limpio(f) for f in resc["esperados"]]
    fallo, i = set(), 0
    for tipo, e, p in ev_alinear(esp, pro):
        if tipo != "ins":
            if tipo != "match":
                fallo.add(i)
            i += 1
    return any(e.get("objetivo") and e.get("indice") in fallo for e in resc["errores"])


def ev_alinear(a, b):
    import evaluacion
    return evaluacion.alinear(a, b)


_JUEZ = {}


def juez_combinado(diag, modelo_ent):
    """Juez final de la palabra (models/combinado.joblib): une los puntajes por fonema de wav2vec2 (GOP), la distancia del reconocimiento libre y la
    probabilidad de error de los embeddings de wav2vec2. Devuelve {prob_error, hay_error} o None si falta algún dato o el modelo no existe."""
    if "m" not in _JUEZ:
        ruta = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models", "combinado.joblib")
        try:
            import joblib
            _JUEZ["m"] = joblib.load(ruta)["modelo"] if os.path.exists(ruta) else None
        except Exception:
            _JUEZ["m"] = None
    m = _JUEZ["m"]
    sc = [s for s in ((diag or {}).get("scores") or []) if s is not None]
    if m is None or not sc or not modelo_ent:
        return None
    pe = modelo_ent["prob"] if not modelo_ent["es_correcto"] else 1 - modelo_ent["prob"]
    d = diag.get("distancia")
    x = [[min(sc), float(np.mean(sc)), sum(s < -4 for s in sc) / len(sc), 1.0 if d is None else d, pe]]
    p = float(m.predict_proba(x)[0, 1])
    return {"prob_error": round(p, 2), "hay_error": p >= 0.5}


def clasificar_palabra(onda, t0, t1, palabra, deps, sr=SR):
    """Segunda opinión del clasificador de audio ENTRENADO con los datos del proyecto (23 palabras, correcta / incorrecta).
    `onda`: señal 16 kHz del tramo; `t0`-`t1`: dónde está la palabra (segundos). Devuelve {clase, prob, es_correcto} o None si la palabra no está entre las que conoce."""
    f = deps.get("clasificar_audio")
    if not f or t1 <= t0:
        return None
    base = "".join(c for c in unicodedata.normalize("NFD", str(palabra).lower().replace("ñ", "\0")) if unicodedata.category(c) != "Mn").replace("\0", "ñ")
    x = onda.numpy() if hasattr(onda, "numpy") else np.asarray(onda)
    clip = x[max(0, int((t0 - 0.12) * sr)):int((t1 + 0.12) * sr)]
    if len(clip) < sr * 0.15:
        return None
    fd, ruta = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    try:
        _escribir_wav(ruta, clip)
        r = f(ruta, base)
        if r:
            return {"clase": r["clase_predicha"], "prob": round(r["prob"], 2), "es_correcto": bool(r["es_correcto"])}
        g = deps.get("clasificar_generico")         # la palabra no está entre las entrenadas: opinión genérica de un modelo entrenado con niños (Mendeley)
        r = g(ruta) if g else None
        return {"clase": r["clase_predicha"], "prob": round(r["prob"], 2), "es_correcto": bool(r["es_correcto"]), "generico": True} if r else None
    except Exception:
        return None
    finally:
        try:
            os.remove(ruta)
        except OSError:
            pass


def analizar_voz(x, deps, ev, guardar=None, esperado="", ruta_video=None):
    """Analiza el audio `x` (float32 16 kHz). `deps`: funciones del servidor; `ev`: módulo de evaluación.
    `guardar(palabra, fonema, analisis, calidad, wav_bytes)` (opcional) guarda cada hallazgo para el panel del profesional.
    `esperado`: lo que el niño debía decir (opcional; una frase por tramo, separadas con | o salto de línea). Si se da, se compara contra ESA frase en vez de
    contra lo que escribió el reconocedor: así una palabra mal dicha («capibaia») se mide contra la palabra correcta («capibara») y se marca el error.
    Devuelve {transcripcion, duracion_s, segmentos, no_concluyentes, palabras, hallazgos}."""
    hallazgos, textos = [], []
    no_concl, palabras = 0, 0
    segs = partir(x)
    frases_esperadas = [f.strip() for f in re.split(r"[|\n;]", esperado or "") if f.strip()]
    for k_seg, (a, b) in enumerate(segs):
        seg = x[a:b]
        fd, ruta = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        try:
            _escribir_wav(ruta, seg)
            onda = deps["cargar_audio"](ruta)
            voz_s = deps["segundos_de_voz"](onda)
            cal = ev.control_calidad(onda.numpy() if hasattr(onda, "numpy") else onda, SR, voz_s)
            if not cal["ok"]:
                no_concl += 1
                continue
            conf = {}
            if deps.get("transcribir_conf"):
                texto, conf = deps["transcribir_conf"](onda)
                texto = (texto or "").strip()
            else:
                texto = ""
            if not texto:
                transcribir = deps.get("transcribir_conv") or deps.get("transcribir_es")
                texto = (transcribir(onda) or "").strip() if transcribir else ""
                conf = {}
            dado = frases_esperadas[k_seg] if k_seg < len(frases_esperadas) else (frases_esperadas[0] if len(frases_esperadas) == 1 and len(segs) == 1 else "")
            texto_libre = texto                # lo que escribió el reconocedor: si es una palabra a un sonido de la pedida («tota» por «torta»), dice cuál fue el error
            if dado:                       # se mide contra lo que debía decir; no se duda de las palabras (las puso el profesional)
                texto, conf = dado.lower(), {}
            if not texto:
                continue
            textos.append(texto)
            with open(ruta, "rb") as fh:
                wav_bytes = fh.read()
            # CONTEXTO de la grabación (sin pregunta): se deduce del tema del que habla («de postre» -> dulces). Una palabra a un sonido de otra de ese tema («tota» por «torta»)
            # es esa palabra mal dicha, salvo que sea un nombre («mi tía Tota»).
            import conversacion as _cvc
            tema_c = [] if dado else _cvc.tema_de_texto(texto)
            tema_cn = {_cvc._sin_tildes(x) for x in tema_c}
            nombres_c = _cvc.nombres_propios(texto_libre if not dado else texto)
            # El modelo de lenguaje local lee la FRASE entera y propone qué palabra quiso decir el niño en lugar de una que no tiene sentido; solo es una propuesta:
            # se acepta si los sonidos lo confirman (rescatar_en_contexto + _corrobora). Sin modelo se usan solo las listas de palabras del tema.
            quiso_llm = {}
            if not dado:
                try:
                    import llm as _llm
                    quiso_llm = {_cvc._sin_tildes(x["dicha"]): x["quiso"] for x in _llm.palabras_mal_dichas(texto_libre)}
                except Exception:
                    quiso_llm = {}
            vistas = {}
            for w in re.findall(r"[a-záéíóúüñ]+", texto.lower()):
                if len(w) < 3 or vistas.get(w, 0) >= 2 or palabras >= MAX_PALABRAS:
                    continue
                vistas[w] = vistas.get(w, 0) + 1
                pf = deps["puntuar_en_frase"](ruta, texto, w) if deps.get("puntuar_en_frase") else None
                if not pf or not pf.get("scores"):
                    continue
                palabras += 1
                # Lo que ve wav2vec 2.0 en esa palabra (sonidos reconocidos y puntaje de cada sonido): sirve para revisar y ajustar la decisión.
                diag = {"fonemas": list(pf.get("fonemas") or []), "scores": [None if s is None else round(float(s), 2) for s in (pf.get("scores") or [])],
                        "libre": list(pf.get("ventana_reconocida") or []), "texto_libre": texto_libre, "distancia": pf.get("distancia_normalizada"),
                        "tiempos": [None if t is None else [round(a / SR + t[0], 3), round(a / SR + t[1], 3)] for t in (pf.get("tramos_s") or [])]}
                # Confiable = lo que oyó el modelo en esa palabra se parece bastante a la palabra. Si no se parece nada, lo más probable es que el
                # RECONOCEDOR DE TEXTO se haya equivocado («aboapultaeuorea»), no el niño: esa palabra no cuenta como error.
                # En habla libre una palabra mal escrita por el reconocedor («uca» por «una») parece un error del niño. Por eso: (1) si Whisper dudó de la
                # palabra, no cuenta; (2) en palabras cortas, un solo sonido distinto es mucho de la palabra: se exige más parecido (≤3 sonidos: casi igual).
                n_son = len(pf.get("fonemas") or [])
                umbral = 0.34 if n_son >= 6 else 0.3 if n_son >= 4 else 0.2
                seguro = conf.get(w, 1.0) >= 0.3 if conf else True
                confiable = pf.get("distancia_normalizada", 1.0) <= umbral and seguro
                if dado:
                    confiable = True
                resc = None
                if not confiable and not dado:
                    resc = rescatar_palabra(w, deps, ev)
                if resc is None and (tema_c or quiso_llm) and len(w) >= 4 and _cvc._sin_tildes(w) not in tema_cn and _cvc._sin_tildes(w) not in nombres_c and _cvc._sin_tildes(w) not in _cvc._COMUNES:
                    q_llm = quiso_llm.get(_cvc._sin_tildes(w))
                    for lista, origen in (([([q_llm], "llm")] if q_llm else []) + [(tema_c, "tema")]):
                        if not lista:
                            continue
                        rc = rescatar_en_contexto(w, lista, deps, ev)
                        if rc and any(e["objetivo"] for e in rc["errores"]) and _corrobora(rc, list(pf.get("ventana_reconocida") or [])):
                            rc["origen"] = origen
                            resc = rc
                            break
                elif dado and texto_libre and len(frases_esperadas) <= 1:
                    resc = rescate_por_texto(texto_libre, w, deps, ev)
                    if resc and not any(e["objetivo"] for e in resc["errores"]):
                        resc = None
                    # Whisper a veces oye mal una palabra BIEN dicha («vera» por «vela»): solo cuenta si el reconocedor de sonidos también ve esa diferencia.
                    if resc and not _corrobora(resc, list(pf.get("ventana_reconocida") or [])):
                        resc = None
                if resc is not None or (not confiable and not dado):
                    if resc:
                        t0r = (a / SR) + (pf.get("t_inicio") or 0.0)
                        t1r = (a / SR) + (pf.get("t_fin") or (pf.get("t_inicio") or 0.0))
                        err = [e for e in resc["errores"] if e["objetivo"]]
                        modelo_r = clasificar_palabra(seg, pf.get("t_inicio") or 0.0, pf.get("t_fin") or 0.0, resc["palabra"], deps)
                        camara_r = None
                        if ruta_video and deps.get("opinion_visual") and (t1r - t0r) > 0.1:
                            try:
                                camara_r = deps["opinion_visual"](ruta_video, t0r, t1r, resc["palabra"])
                            except Exception:
                                camara_r = None
                        for f in sorted({e for e in resc["esperados"] if a_clave(e) in CLAVE}):
                            mios = [e for e in err if a_clave(e["esperado"] or e["producido"] or "") == a_clave(f)]
                            est = f"posible_{mios[0]['tipo']}" if mios else "correcta"
                            hallazgos.append({"objetivo": resc["palabra"], "palabra": resc["palabra"], "fonema": a_clave(f), "estado": est, "etiqueta": ev.ETIQUETA_ESTADO.get(est, est),
                                              "errores": mios, "esperado_ipa": " ".join(resc["esperados"]), "producido_ipa": " ".join(resc["producidos"]), "via": "palabra_parecida", "dicha": resc.get("dicha"),
                                              "frase": texto, "t_inicio": round(t0r, 2), "t_fin": round(t1r, 2), "confiable": True, "modelo_entrenado": modelo_r, "camara": camara_r, "diag": diag})
                        continue
                t0 = (a / SR) + (pf.get("t_inicio") or 0.0)
                t1 = (a / SR) + (pf.get("t_fin") or (pf.get("t_inicio") or 0.0))
                esperados = [ev.norm(f) for f in pf["fonemas"]]
                libre = list(pf.get("ventana_reconocida") or [])
                # Con la palabra correcta dada por el profesional, si alinear la frase entera no concluye (audio con ruido), se mide la palabra sola
                # contra el audio del tramo, igual que en la medición de una palabra suelta.
                alt = None
                if dado and deps.get("puntuar"):
                    p2 = deps["puntuar"](ruta, w)
                    if p2 and p2.get("scores"):
                        alt = ([ev.norm(f) for f in p2["fonemas"]], p2["scores"], (p2.get("reconocido_libre") or "").split())
                modelo_ent = clasificar_palabra(seg, pf.get("t_inicio") or 0.0, pf.get("t_fin") or 0.0, w, deps)
                camara = None
                if ruta_video and deps.get("opinion_visual") and (t1 - t0) > 0.1:
                    try:
                        camara = deps["opinion_visual"](ruta_video, t0, t1, w)       # TCN + Conformer sobre el tramo de video de la palabra
                    except Exception:
                        camara = None
                for f in sorted({e for e in esperados if a_clave(e) in CLAVE}):
                    an = ev.analizar(esperados, pf["scores"], libre, cal, f)
                    if alt and an["estado"] == "requiere_revision" and not an["errores"]:
                        an = ev.analizar(alt[0], alt[1], alt[2], cal, f)
                        libre_alt = alt[2]
                    else:
                        libre_alt = libre
                    # La S dicha como «sh», «ch» o «th»: el análisis por puntajes la deja «a revisar»; aquí se dice qué se oyó (distorsión).
                    if a_clave(f) == "s" and not an["errores"] and an["estado"] in ("requiere_revision", "correcta"):
                        dis = distorsion_de_s(esperados, libre_alt)
                        if dis:
                            an = {**an, "estado": "posible_distorsion", "etiqueta": ev.ETIQUETA_ESTADO["posible_distorsion"], "errores": dis}
                    # En habla corriente la g, la b y la d entre vocales se relajan («mi gato», «la dama») y el alineador las da por omitidas: sin la palabra dada por el
                    # profesional eso no es un error seguro, queda «a revisar».
                    if not dado and a_clave(f) in ("g", "b", "d") and an["estado"] == "posible_omision":
                        an = {**an, "estado": "requiere_revision", "etiqueta": ev.ETIQUETA_ESTADO["requiere_revision"], "errores": []}
                    # Si lo que falló es OTRO sonido de la palabra (la «i» de «siete»), para este sonido (la S) la palabra está bien.
                    if an["estado"].startswith("posible") and not any(e.get("objetivo") for e in an["errores"]):
                        an = {**an, "estado": "correcta", "etiqueta": ev.ETIQUETA_ESTADO["correcta"], "errores": []}
                    # Juez final: si el análisis por reglas no pudo decidir («a revisar»), se decide con la suma de señales de wav2vec2.
                    juez = juez_combinado(diag, modelo_ent) if (dado and not an["errores"]) else None
                    if juez and an["estado"] == "requiere_revision" and not juez["hay_error"]:
                        an = {**an, "estado": "correcta", "etiqueta": ev.ETIQUETA_ESTADO["correcta"]}
                    hallazgos.append({"objetivo": w, "palabra": w, "fonema": a_clave(f), "estado": an["estado"], "etiqueta": an["etiqueta"],
                                      "errores": an["errores"], "esperado_ipa": an["esperado_ipa"], "producido_ipa": " ".join(libre_alt), "via": "archivo", "frase": texto,
                                      "t_inicio": round(t0, 2), "t_fin": round(t1, 2), "confiable": confiable,
                                      "modelo_entrenado": modelo_ent, "camara": camara, "diag": diag, "juez": juez})
                    if guardar:
                        guardar(w, a_clave(f), an, cal, wav_bytes)
        finally:
            try:
                os.remove(ruta)
            except OSError:
                pass
    hallazgos = quitar_duplicados(hallazgos)
    return {"transcripcion": " ".join(textos), "duracion_s": round(len(x) / SR, 1), "segmentos": len(segs), "no_concluyentes": no_concl,
            "palabras": palabras, "hallazgos": hallazgos}


def quitar_duplicados(hallazgos):
    """El mismo error, en el mismo instante, no debe salir dos veces en el informe.
    Pasa cuando un trozo de audio se solapa con el siguiente («cucaracha» dos veces) o cuando una palabra sale como «botar» y «botarla»
    en el mismo segundo: se deja una sola, la más larga."""
    def firma(h):
        return (round(h.get("t_inicio") or 0.0, 1), h.get("estado"), tuple((e.get("tipo"), e.get("esperado"), e.get("producido")) for e in h.get("errores") or []))
    vistos, salida = {}, []
    for h in hallazgos:
        if not str(h.get("estado", "")).startswith("posible") or not h.get("errores"):
            salida.append(h); continue
        k = firma(h)
        if k not in vistos:
            vistos[k] = len(salida); salida.append(h)
        else:
            i = vistos[k]
            if len(h.get("palabra") or "") > len(salida[i].get("palabra") or ""):
                salida[i] = h
    return salida
