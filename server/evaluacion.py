"""Evaluación Inteligente de la Pronunciación: lógica del módulo (sin modelos pesados).

Flujo de una producción:
  audio -> control de calidad -> (el motor de voz da fonemas esperados, puntaje GOP por fonema y reconocimiento libre de fonemas)
        -> alineación esperado/producido -> clasificación de errores con evidencia -> estado de la producción.

Lo que SÍ mide: calidad de la grabación; puntaje de pronunciación por fonema (alineación forzada con wav2vec2); qué fonemas oyó
el modelo en reconocimiento libre; si un fonema falta, sobra o fue cambiado por otro.
Lo que NO mide (y por eso se marca «requiere revisión profesional»): distorsiones finas (escape lateral de aire, formantes),
la diferencia exacta entre la vibrante simple /ɾ/ y la múltiple /r/, y la validez clínica de cualquier resultado.
La «confianza» es el NIVEL DE EVIDENCIA acústica de esta herramienta, no una probabilidad clínica de trastorno.
"""
import json
import math
import os
import threading
import time
import unicodedata

import numpy as np

# ------------------------------------------------------------------ fonemas
VOCALES = set("aeiouɑɛɪɔʊəɨ")
# Alófonos: variantes de un mismo fonema que no son error (se reducen a un representante antes de alinear).
_CLASES = [("b", "β", "v"), ("d", "ð"), ("ɡ", "g", "ɣ"), ("ʝ", "j", "ɟ", "ʎ", "dʒ"), ("x", "h"), ("tʃ", "ʧ")]
_REPRESENTANTE = {m: c[0] for c in _CLASES for m in c}
_ROTICOS = {"ɾ", "r"}

ESTADOS = ("correcta", "posible_sustitucion", "posible_omision", "posible_distorsion", "posible_adicion", "posible_inversion", "no_concluyente", "requiere_revision")
ETIQUETA_ESTADO = {
    "correcta": "Correcta según los criterios disponibles", "posible_sustitucion": "Posible sustitución", "posible_omision": "Posible omisión",
    "posible_distorsion": "Posible distorsión", "posible_adicion": "Posible adición", "posible_inversion": "Posible inversión", "no_concluyente": "No concluyente",
    "requiere_revision": "Requiere revisión profesional",
}

# Umbrales de puntaje GOP (log-probabilidad media por fonema; 0 es perfecto, más negativo es peor).
GOP_SUSTITUCION = -3.0     # para hablar de sustitución/omisión el puntaje tiene que ser claramente malo
GOP_DISTORSION = -5.0      # por debajo, el fonema salió «raro» aunque el reconocimiento oiga el esperado
GOP_DISTORSION_VOCAL = -8.0


def norm(f):
    f = (f or "").replace("ː", "").replace("ˈ", "").replace("ˌ", "").strip()
    return _REPRESENTANTE.get(f, f)


def es_vocal(f):
    return bool(f) and f[0] in VOCALES


def posicion_en_palabra(indice, n):
    if n <= 1:
        return "unica"
    if indice == 0:
        return "inicial"
    if indice == n - 1:
        return "final"
    return "medial"


# ------------------------------------------------------------------ control de calidad
MENSAJE_CALIDAD = {
    "muy_bajo": "Se oyó muy bajito: hay que repetir más cerca del micrófono.",
    "saturado": "El sonido salió muy fuerte y se distorsionó: hay que repetir un poco más lejos.",
    "ruido": "Hay mucho ruido de fondo: hay que repetir en un lugar más tranquilo.",
    "muy_corto": "La grabación fue demasiado corta.",
    "muy_largo": "La grabación fue demasiado larga.",
    "sin_voz": "No se detectó voz en la grabación.",
}


def control_calidad(onda, sr=16000, voz_s=None, snr_min=10.0):
    """`onda`: señal mono float [-1, 1]. Devuelve {ok, motivo, duracion_s, pico, snr_db, recorte, voz_s}."""
    x = np.asarray(onda, dtype=np.float32).reshape(-1)
    dur = len(x) / float(sr) if sr else 0.0
    pico = float(np.max(np.abs(x))) if x.size else 0.0
    recorte = float(np.mean(np.abs(x) >= 0.99)) if x.size else 0.0
    paso = int(0.025 * sr)
    snr = None
    p90 = 0.0
    if paso > 0 and len(x) >= paso * 8:
        n = len(x) // paso
        niveles = np.sqrt(np.mean(x[: n * paso].reshape(n, paso) ** 2, axis=1))
        # El nivel de la VOZ se mide con el percentil 98 (no el 90): una palabra corta en una grabación larga ocupa pocos cuadros y el percentil 90 caía en el silencio,
        # así que una respuesta clara de un niño se descartaba como «volumen muy bajo» o «ruido».
        p90, p10 = float(np.percentile(niveles, 98)), float(np.percentile(niveles, 10))
        snr = 20.0 * math.log10(max(p90, 1e-6) / max(p10, 1e-5))
    motivo = None
    if dur < 0.3:
        motivo = "muy_corto"
    elif dur > 15:
        motivo = "muy_largo"
    elif pico < 0.02 or p90 < 0.012:
        motivo = "muy_bajo"
    elif recorte > 0.02:
        motivo = "saturado"
    elif voz_s is not None and voz_s < 0.15:
        motivo = "sin_voz"
    elif snr is not None and snr < snr_min:
        motivo = "ruido"
    return {"ok": motivo is None, "motivo": motivo, "duracion_s": round(dur, 2), "pico": round(pico, 3), "nivel": round(p90, 4),
            "snr_db": None if snr is None else round(snr, 1), "recorte": round(recorte, 4), "voz_s": None if voz_s is None else round(voz_s, 2)}


# ------------------------------------------------------------------ alineación y clasificación
def alinear(esperados, producidos):
    """Alineación mínima (Levenshtein) entre fonemas esperados y producidos.
    Devuelve [(tipo, esperado, producido)] con tipo en match/sub/del/ins."""
    a, b = list(esperados), list(producidos)
    n, m = len(a), len(b)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        dp[i][0] = i
    for j in range(m + 1):
        dp[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            costo = 0 if a[i - 1] == b[j - 1] else 1
            dp[i][j] = min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + costo)
    ops, i, j = [], n, m
    while i > 0 or j > 0:
        if i > 0 and j > 0 and dp[i][j] == dp[i - 1][j - 1] + (0 if a[i - 1] == b[j - 1] else 1):
            ops.append(("match" if a[i - 1] == b[j - 1] else "sub", a[i - 1], b[j - 1]))
            i, j = i - 1, j - 1
        elif i > 0 and dp[i][j] == dp[i - 1][j] + 1:
            ops.append(("del", a[i - 1], None))
            i -= 1
        else:
            ops.append(("ins", None, b[j - 1]))
            j -= 1
    ops.reverse()
    return ops


def _nivel_malo(score, vocal):
    """0..1: qué tan claramente malo es un puntaje GOP (0 = bueno, 1 = muy malo)."""
    if score is None:
        return 0.5
    tope = 12.0
    return max(0.0, min(1.0, (-score) / tope))


_SINFONES = {"pl", "bl", "fl", "kl", "gl", "pr", "br", "fr", "kr", "gr", "tr", "dr"}


def objetivos_de(fonema_objetivo):
    """Fonemas que se están evaluando: uno solo, o los dos de un grupo consonántico («br» = b + r)."""
    if not fonema_objetivo:
        return set()
    if fonema_objetivo in _SINFONES:
        return {norm(fonema_objetivo[0]), norm("ɾ" if fonema_objetivo[1] == "r" else fonema_objetivo[1])}
    return {norm(fonema_objetivo)}


FIABILIDAD_MINIMA = 0.6    # fracción de fonemas esperados que el reconocimiento libre tiene que haber oído bien para fiarse de él


def clasificar(esperados, scores, libre, fonema_objetivo=None):
    """Clasifica los posibles errores de una producción.

    `esperados`: fonemas esperados; `scores`: puntaje GOP por fonema esperado (o None); `libre`: fonemas que el modelo oyó en
    reconocimiento libre. Devuelve (errores, avisos): cada error trae tipo, esperado, producido, índice, posición, evidencia y
    confianza (nivel de evidencia 0..1).

    Reglas de prudencia (el reconocimiento libre de fonemas se equivoca, sobre todo con voces infantiles):
    - un desacuerdo entre el reconocimiento libre y el puntaje NO se declara error: queda como aviso;
    - si el reconocimiento libre acertó menos del 60 % de lo esperado, no es fiable: sus diferencias quedan como aviso
      «reconocimiento_poco_fiable» y solo cuentan las distorsiones medidas por el puntaje;
    - una adición solo se declara si es UNA vocal entre dos consonantes en un reconocimiento por lo demás fiable;
      las consonantes sueltas que aparecen son casi siempre ruido del reconocimiento y se ignoran;
    - /ɾ/ y /r/ se alinean como equivalentes y se avisa que la diferencia debe confirmarla un profesional.
    """
    ESP = [norm(f) for f in esperados]
    PRO = [norm(f) for f in libre]
    # para ALINEAR, las dos vibrantes cuentan como el mismo sonido (el modelo no las distingue); los originales se conservan
    ali_esp = ["R" if f in _ROTICOS else f for f in ESP]
    ali_pro = ["R" if f in _ROTICOS else f for f in PRO]
    ops = alinear(ali_esp, ali_pro)
    objetivos = objetivos_de(fonema_objetivo)
    n = len(ESP)
    aciertos = sum(1 for t, _, _ in ops if t == "match")
    fiable = (aciertos / max(n, 1)) >= FIABILIDAD_MINIMA
    n_ins = sum(1 for t, _, _ in ops if t == "ins")
    # Si la ÚNICA diferencia con la palabra esperada es un sonido que FALTA y todo lo demás coincide, es evidencia clara de omisión aunque el puntaje no sea muy
    # bajo (por ejemplo «opa» por «sopa»: se oyó exactamente la palabra sin la S). Para las sustituciones se sigue exigiendo un puntaje malo.
    solo_una = sum(1 for t, _, _ in ops if t in ("del", "sub")) == 1 and sum(1 for t, _, _ in ops if t == "ins") == 0 and n >= 4
    errores, avisos = [], []
    ie = ip = 0
    for k, (tipo, _, _) in enumerate(ops):
        e = ESP[ie] if tipo != "ins" else None
        p = PRO[ip] if tipo != "del" else None
        idx = ie if tipo != "ins" else None
        sc = scores[idx] if (idx is not None and idx < len(scores)) else None
        vocal = es_vocal(e or p or "")
        base = {"indice": idx, "posicion": posicion_en_palabra(idx, n) if idx is not None else None, "esperado": e, "producido": p,
                "objetivo": bool(e and e in objetivos), "score_gop": None if sc is None else round(float(sc), 2)}
        if tipo == "match":
            if e in _ROTICOS and p != e:
                avisos.append({**base, "aviso": "vibrante_simple_multiple", "objetivo": base["objetivo"] or e in _ROTICOS and bool(objetivos & _ROTICOS),
                               "evidencia": "El modelo no distingue de forma fiable la vibrante simple /ɾ/ de la múltiple /r/; confirmar con la escucha"})
            umbral = GOP_DISTORSION_VOCAL if vocal else GOP_DISTORSION
            if sc is not None and sc < umbral:
                errores.append({**base, "tipo": "distorsion", "producido": None,
                                "evidencia": f"El modelo oyó el fonema esperado pero su puntaje fue bajo ({sc:.1f}); posible producción alterada",
                                "confianza": round(0.25 + 0.25 * _nivel_malo(sc, vocal), 2), "revisar": True})
            ie += 1
            ip += 1
        elif tipo == "sub":
            if not fiable:
                avisos.append({**base, "aviso": "reconocimiento_poco_fiable", "evidencia": f"El reconocimiento oyó /{p}/ en lugar de /{e}/, pero acertó muy poco de la palabra: no se fía de esta diferencia"})
            elif sc is not None and sc < GOP_SUSTITUCION:
                errores.append({**base, "tipo": "sustitucion",
                                "evidencia": f"Se esperaba /{e}/ y el reconocimiento oyó /{p}/; puntaje del fonema esperado {sc:.1f}",
                                "confianza": round(0.45 + 0.5 * _nivel_malo(sc, vocal), 2), "revisar": False})
            else:
                avisos.append({**base, "aviso": "desacuerdo",
                               "evidencia": f"El reconocimiento oyó /{p}/ en lugar de /{e}/ pero el puntaje del fonema esperado no es malo; no se declara error"})
            ie += 1
            ip += 1
        elif tipo == "del":
            if not fiable:
                avisos.append({**base, "aviso": "reconocimiento_poco_fiable", "evidencia": f"El reconocimiento no oyó /{e}/, pero acertó muy poco de la palabra: no se fía de esto"})
            elif (sc is not None and sc < GOP_SUSTITUCION - 1.0) or (solo_una and fiable and (base["objetivo"] or not objetivos)):    # (solo si falta el sonido que se evalúa)
                ev_txt = f"No se oyó /{e}/ en el reconocimiento y su puntaje fue bajo ({sc:.1f})" if (sc is not None and sc < GOP_SUSTITUCION - 1.0) else f"Se oyó la palabra completa sin /{e}/ (es la única diferencia)"
                conf = round(0.4 + 0.5 * _nivel_malo(sc, vocal), 2) if sc is not None else 0.55
                errores.append({**base, "tipo": "omision", "evidencia": ev_txt, "confianza": max(conf, 0.55) if solo_una else conf, "revisar": False})
            else:
                avisos.append({**base, "aviso": "desacuerdo", "evidencia": f"El reconocimiento no oyó /{e}/ pero su puntaje no es claramente malo; no se declara omisión"})
            ie += 1
        else:  # ins
            anterior = ESP[ie - 1] if ie > 0 else None
            siguiente = ESP[ie] if ie < n else None
            entre_consonantes = es_vocal(p) and bool(anterior) and bool(siguiente) and not es_vocal(anterior) and not es_vocal(siguiente)
            if entre_consonantes and fiable and n_ins == 1:
                errores.append({**base, "tipo": "adicion", "posicion": "medial",
                                "evidencia": f"El reconocimiento oyó una vocal /{p}/ entre /{anterior}/ y /{siguiente}/ que no está en la palabra",
                                "confianza": 0.5, "revisar": True})
            # cualquier otra inserción (consonantes sueltas, vocales al final) es casi siempre ruido del reconocimiento: se ignora
            ip += 1
    if not fiable and not any(a["aviso"] == "reconocimiento_poco_fiable" for a in avisos):
        avisos.append({"aviso": "reconocimiento_poco_fiable", "objetivo": True, "esperado": None, "producido": None, "indice": None, "posicion": None, "score_gop": None,
                       "evidencia": "El reconocimiento libre acertó menos del 60 % de los fonemas esperados; el resultado necesita la escucha de un profesional"})
    return errores, avisos


def estado_de(errores, avisos, calidad, objetivo=None):
    """Estado final de la producción. Nunca marca error si la calidad del audio no alcanza."""
    if calidad is not None and not calidad.get("ok", True):
        return "no_concluyente"
    sin_objetivo = not objetivo
    avisos_relevantes = [a for a in avisos if a.get("objetivo") or sin_objetivo or a.get("aviso") == "reconocimiento_poco_fiable"]
    if not errores:
        return "requiere_revision" if avisos_relevantes else "correcta"
    relevantes = [e for e in errores if e.get("objetivo")] or errores
    principal = max(relevantes, key=lambda e: e.get("confianza", 0))
    if principal.get("revisar") or principal.get("confianza", 0) < 0.5:
        return "requiere_revision"
    return {"sustitucion": "posible_sustitucion", "omision": "posible_omision", "distorsion": "posible_distorsion", "adicion": "posible_adicion"}[principal["tipo"]]


def _ediciones(esperados, producidos):
    """Diferencias entre fonemas esperados y producidos: [{tipo, esperado, producido, indice, tras}].
    Para ALINEAR las dos vibrantes cuentan como iguales, pero en el resultado se conservan los fonemas originales."""
    esp_o = [norm(f) for f in esperados]
    pro_o = [norm(f) for f in producidos]
    esp = ["R" if f in _ROTICOS else f for f in esp_o]
    pro = ["R" if f in _ROTICOS else f for f in pro_o]
    salida, ie, ip = [], 0, 0
    for tipo, _, _ in alinear(esp, pro):
        if tipo == "match":
            ie += 1
            ip += 1
        elif tipo == "sub":
            salida.append({"tipo": "sustitucion", "esperado": esp_o[ie], "producido": pro_o[ip], "indice": ie, "tras": ie - 1})
            ie += 1
            ip += 1
        elif tipo == "del":
            salida.append({"tipo": "omision", "esperado": esp_o[ie], "producido": None, "indice": ie, "tras": ie - 1})
            ie += 1
        else:
            salida.append({"tipo": "adicion", "esperado": None, "producido": pro_o[ip], "indice": None, "tras": ie - 1})
            ip += 1
    return salida


def integrar_transcripcion(esperados, errores, avisos, libre, asr_fonemas, asr_texto, fonema_objetivo=None):
    """Combina el modelo de fonemas con la transcripción en español (segunda opinión independiente).

    - Si la transcripción coincide con la palabra: lo que el modelo de fonemas acusó (sustitución, omisión, adición) pasa a ser un AVISO
      de desacuerdo, porque la otra opinión oyó la palabra bien.
    - Si difiere en UNA sola edición (una letra de más, de menos o cambiada): si el modelo de fonemas ve lo mismo, el error se confirma
      con más evidencia; si no, queda como error de baja evidencia que pide revisión profesional.
    - Si difiere en dos o más ediciones, la transcripción no es informativa (se confundió) y no se usa.
    """
    if not asr_fonemas:
        return errores, avisos, None
    esp = [norm(f) for f in esperados]
    objetivos = objetivos_de(fonema_objetivo)
    ed = _ediciones(esperados, asr_fonemas)
    info = {"texto": asr_texto}
    if not ed:
        info["resultado"] = "coincide"
        quedan = []
        for e in errores:
            if e["tipo"] in ("sustitucion", "omision", "adicion"):
                avisos.append({**e, "aviso": "desacuerdo_transcripcion", "evidencia": e["evidencia"] + f"; pero el transcriptor de español escribió «{asr_texto}», que coincide con la palabra"})
            else:
                quedan.append(e)
        return quedan, avisos, info
    if len(ed) > 1:
        info["resultado"] = "no_informativa"
        return errores, avisos, info

    d = ed[0]
    info["resultado"] = "una_diferencia"
    ed_libre = _ediciones(esperados, libre)
    coincide_libre = any(x["tipo"] == d["tipo"] and (
        (d["tipo"] == "omision" and x["esperado"] == d["esperado"]) or
        (d["tipo"] == "sustitucion" and x["esperado"] == d["esperado"] and (x["producido"] == d["producido"] or es_vocal(x["producido"]) == es_vocal(d["producido"]))) or
        (d["tipo"] == "adicion" and x["tras"] == d["tras"] and (x["producido"] == d["producido"] or es_vocal(x["producido"]) == es_vocal(d["producido"])))
    ) for x in ed_libre)
    vecino = [esp[i] for i in (d["tras"], d["tras"] + 1) if 0 <= i < len(esp)] if d["tipo"] == "adicion" else [d["esperado"]]
    es_objetivo = (not objetivos) or any(v in objetivos for v in vecino)
    entre_cons = d["tipo"] == "adicion" and es_vocal(d["producido"]) and 0 <= d["tras"] and d["tras"] + 1 < len(esp) \
        and not es_vocal(esp[d["tras"]]) and not es_vocal(esp[d["tras"] + 1])
    frase = {"sustitucion": f"escribió «{asr_texto}»: se esperaba /{d['esperado']}/ y oyó /{d['producido']}/",
             "omision": f"escribió «{asr_texto}»: falta /{d['esperado']}/",
             "adicion": f"escribió «{asr_texto}»: sobra /{d['producido']}/"}[d["tipo"]]
    # Los dos notan un problema en el MISMO sonido pero lo llaman distinto (p. ej. el de fonemas dice «sustitución» y el transcriptor escribe
    # «libo» por «libro»: omisión). Para omisiones y adiciones el transcriptor es mejor testigo: se toma su tipo.
    if d["tipo"] in ("omision", "adicion") or d["tipo"] == "sustitucion":
        for e in errores:
            if d["indice"] is not None and e.get("esperado") == d["esperado"] and e["tipo"] in ("sustitucion", "omision") and e["tipo"] != d["tipo"] and d["tipo"] != "adicion":
                e["evidencia"] += f"; el transcriptor de español lo lee como {d['tipo']} ({frase})"
                e["tipo"] = d["tipo"]
                e["producido"] = d["producido"]
                e["confianza"] = round(min(0.85, e.get("confianza", 0.4) + 0.2), 2)
                e["revisar"] = False
                return errores, avisos, info
    # ¿ya había un error del mismo tipo en el mismo sitio? se refuerza
    for e in errores:
        if e["tipo"] == d["tipo"] and (d["tipo"] == "adicion" or e["esperado"] == d["esperado"]):
            e["confianza"] = round(min(0.9, e.get("confianza", 0.4) + 0.25), 2)
            e["evidencia"] += f"; el transcriptor de español coincide ({frase})"
            e["revisar"] = False
            return errores, avisos, info
    pos = posicion_en_palabra(d["indice"], len(esp)) if d["indice"] is not None else ("medial" if entre_cons else None)
    base = {"indice": d["indice"], "posicion": pos, "esperado": d["esperado"], "producido": d["producido"], "objetivo": es_objetivo, "score_gop": None}
    if coincide_libre:
        errores.append({**base, "tipo": d["tipo"], "evidencia": f"Dos modelos independientes coinciden: el transcriptor de español {frase}, y el de fonemas oyó lo mismo",
                        "confianza": 0.7 if (d["tipo"] != "adicion" or entre_cons) else 0.55, "revisar": d["tipo"] == "adicion" and not entre_cons})
    else:
        errores.append({**base, "tipo": d["tipo"], "evidencia": f"Solo el transcriptor de español lo notó ({frase}); el modelo de fonemas no lo confirma",
                        "confianza": 0.45, "revisar": True})
    return errores, avisos, info


def analizar(esperados, scores, libre, calidad=None, fonema_objetivo=None, asr_fonemas=None, asr_texto=None):
    """Resumen completo de una producción (lo que se guarda y se muestra al profesional)."""
    errores, avisos = clasificar(esperados, scores, libre, fonema_objetivo)
    errores, avisos, transcripcion = integrar_transcripcion(esperados, errores, avisos, libre, asr_fonemas, asr_texto, fonema_objetivo)
    estado = estado_de(errores, avisos, calidad, fonema_objetivo)
    if estado == "no_concluyente":      # audio inservible: no hay nada que acusar ni avisar sobre los sonidos
        errores, avisos = [], []
    conf_validos = [e["confianza"] for e in errores]
    return {
        "estado": estado, "etiqueta": ETIQUETA_ESTADO[estado], "errores": errores, "avisos": avisos,
        "esperado_ipa": " ".join(esperados), "producido_ipa": " ".join(libre), "transcripcion": transcripcion,
        "confianza": round(max(conf_validos), 2) if conf_validos else None,
        "nota_confianza": "Nivel de evidencia acústica de la herramienta; no es una probabilidad clínica de trastorno.",
    }


# ------------------------------------------------------------------ almacenamiento (MySQL, la misma base del proyecto)
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CARPETA_AUDIO = os.environ.get("FONOKIDS_EVAL_AUDIO", os.path.join(RAIZ, "data", "evaluacion_audio"))
# Las tablas del módulo llevan este prefijo (eval_ninos, eval_sesiones, eval_producciones); las pruebas usan otro para no tocar los datos reales.
PREFIJO = os.environ.get("FONOKIDS_EVAL_PREFIJO", "eval_")
_listo = set()
_candado = threading.Lock()


class SinBaseDeDatos(RuntimeError):
    """MySQL no está disponible (XAMPP apagado o mal configurado)."""


def clave_nombre(nombre):
    t = unicodedata.normalize("NFD", (nombre or "").strip().lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")[:60]


def _t(nombre):
    return f"{PREFIJO}{nombre}"


def _esquema():
    return [
        f"CREATE TABLE IF NOT EXISTS {_t('ninos')} (clave VARCHAR(60) PRIMARY KEY, nombre VARCHAR(60), edad INT NULL, tutor VARCHAR(80), "
        "consentimiento TINYINT DEFAULT 0, consentimiento_ts DOUBLE NULL, creado DOUBLE) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4",
        f"CREATE TABLE IF NOT EXISTS {_t('sesiones')} (id INT AUTO_INCREMENT PRIMARY KEY, clave VARCHAR(60), edad INT NULL, ts DOUBLE, INDEX(clave)) "
        "ENGINE=InnoDB DEFAULT CHARSET=utf8mb4",
        f"CREATE TABLE IF NOT EXISTS {_t('producciones')} (id INT AUTO_INCREMENT PRIMARY KEY, sesion_id INT, clave VARCHAR(60), actividad VARCHAR(20), "
        "palabra VARCHAR(160), fonema_objetivo VARCHAR(8) NULL, posicion VARCHAR(10) NULL, estado VARCHAR(24), errores LONGTEXT, avisos LONGTEXT, "
        "ipa_esperado TEXT, ipa_producido TEXT, confianza DOUBLE NULL, calidad TEXT, audio_path VARCHAR(400) NULL, estado_profesional VARCHAR(24) NULL, "
        "observacion TEXT NULL, revisado_ts DOUBLE NULL, ts DOUBLE, INDEX(clave)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4",
    ]


def _sql(sql, params=(), modo=None):
    """Ejecuta una consulta en MySQL. modo: 'uno' (una fila), 'todos' (lista), 'id' (id insertado) o None."""
    import db as _db
    pool = _db._get_pool()
    if pool is None:
        raise SinBaseDeDatos("MySQL no está disponible: enciende MySQL en XAMPP y reinicia el servidor.")
    conn = pool.get_connection()
    try:
        cur = conn.cursor(dictionary=True)
        if PREFIJO not in _listo:
            with _candado:
                for q in _esquema():
                    cur.execute(q)
                try:   # tablas creadas antes de que existiera la transcripción en español
                    cur.execute(f"ALTER TABLE {_t('producciones')} ADD COLUMN IF NOT EXISTS transcripcion_es VARCHAR(200) NULL")
                except Exception:
                    pass
                conn.commit()
                _listo.add(PREFIJO)
        cur.execute(sql, params)
        res = None
        if modo == "uno":
            res = cur.fetchone()
        elif modo == "todos":
            res = cur.fetchall()
        elif modo == "id":
            res = cur.lastrowid
        else:
            if cur.with_rows:
                cur.fetchall()
        conn.commit()
        cur.close()
        return res
    finally:
        conn.close()


def borrar_tablas():
    """Solo para las pruebas: elimina las tablas del prefijo actual."""
    for n in ("producciones", "sesiones", "ninos"):
        _sql(f"DROP TABLE IF EXISTS {_t(n)}")
    _listo.discard(PREFIJO)


def registrar_consentimiento(nombre, tutor, acepta, edad=None):
    clave = clave_nombre(nombre)
    if not clave:
        raise ValueError("Falta el nombre del niño.")
    _sql(f"INSERT INTO {_t('ninos')} (clave, nombre, edad, tutor, consentimiento, consentimiento_ts, creado) VALUES (%s,%s,%s,%s,%s,%s,%s) "
         "ON DUPLICATE KEY UPDATE nombre=VALUES(nombre), edad=COALESCE(VALUES(edad), edad), tutor=VALUES(tutor), "
         "consentimiento=VALUES(consentimiento), consentimiento_ts=VALUES(consentimiento_ts)",
         (clave, (nombre or "").strip()[:60], edad, (tutor or "").strip()[:80], 1 if acepta else 0, time.time(), time.time()))
    return obtener_nino(clave)


def obtener_nino(clave):
    return _sql(f"SELECT * FROM {_t('ninos')} WHERE clave=%s", (clave,), "uno")


def tiene_consentimiento(clave):
    n = obtener_nino(clave)
    return bool(n and n["consentimiento"])


def crear_sesion(clave, edad=None):
    return _sql(f"INSERT INTO {_t('sesiones')} (clave, edad, ts) VALUES (%s,%s,%s)", (clave, edad, time.time()), "id")


def guardar_produccion(clave, sesion_id, actividad, palabra, fonema_objetivo, posicion, analisis, calidad, audio_path=None):
    return _sql(
        f"INSERT INTO {_t('producciones')} (sesion_id, clave, actividad, palabra, fonema_objetivo, posicion, estado, errores, avisos, ipa_esperado, "
        "ipa_producido, confianza, calidad, audio_path, ts, transcripcion_es) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (sesion_id, clave, actividad, palabra, fonema_objetivo, posicion, analisis["estado"], json.dumps(analisis["errores"], ensure_ascii=False),
         json.dumps(analisis["avisos"], ensure_ascii=False), analisis["esperado_ipa"], analisis["producido_ipa"], analisis["confianza"],
         json.dumps(calidad, ensure_ascii=False), audio_path, time.time(), ((analisis.get("transcripcion") or {}).get("texto"))), "id")


def _fila(f):
    d = dict(f)
    for k in ("errores", "avisos", "calidad"):
        try:
            d[k] = json.loads(d[k]) if d.get(k) else ([] if k != "calidad" else {})
        except Exception:
            d[k] = [] if k != "calidad" else {}
    d["estado_final"] = d.get("estado_profesional") or d["estado"]
    return d


def producciones(clave):
    return [_fila(f) for f in _sql(f"SELECT * FROM {_t('producciones')} WHERE clave=%s ORDER BY id", (clave,), "todos")]


def una_produccion(pid):
    f = _sql(f"SELECT * FROM {_t('producciones')} WHERE id=%s", (pid,), "uno")
    return _fila(f) if f else None


def revisar(pid, estado, observacion=""):
    if estado not in ESTADOS:
        raise ValueError("Estado no válido.")
    _sql(f"UPDATE {_t('producciones')} SET estado_profesional=%s, observacion=%s, revisado_ts=%s WHERE id=%s",
         (estado, (observacion or "")[:1000], time.time(), pid))
    return una_produccion(pid)


def listar_ninos():
    return _sql(f"SELECT n.*, (SELECT COUNT(*) FROM {_t('producciones')} p WHERE p.clave=n.clave) AS n_prod, "
                f"(SELECT COUNT(*) FROM {_t('sesiones')} s WHERE s.clave=n.clave) AS n_ses FROM {_t('ninos')} n ORDER BY n.nombre", (), "todos")


def eliminar_audios(clave):
    n = 0
    for f in _sql(f"SELECT id, audio_path FROM {_t('producciones')} WHERE clave=%s AND audio_path IS NOT NULL", (clave,), "todos"):
        try:
            if f["audio_path"] and os.path.exists(f["audio_path"]):
                os.remove(f["audio_path"])
                n += 1
        except OSError:
            pass
        _sql(f"UPDATE {_t('producciones')} SET audio_path=NULL WHERE id=%s", (f["id"],))
    return n


def eliminar_nino(clave):
    eliminar_audios(clave)
    for n in ("producciones", "sesiones", "ninos"):
        _sql(f"DELETE FROM {_t(n)} WHERE clave=%s", (clave,))


# ------------------------------------------------------------------ audio guardado (restringido y, si hay clave, cifrado)
def _fernet():
    clave = os.environ.get("FONOKIDS_CLAVE_AUDIO")
    if not clave:
        return None
    try:
        from cryptography.fernet import Fernet
        return Fernet(clave.encode())
    except Exception:
        return None


def guardar_audio(clave, datos, carpeta=None):
    carpeta = os.path.join(carpeta or CARPETA_AUDIO, clave or "sin_nombre")
    os.makedirs(carpeta, exist_ok=True)
    f = _fernet()
    nombre = f"{int(time.time() * 1000)}.wav" + (".enc" if f else "")
    ruta = os.path.join(carpeta, nombre)
    with open(ruta, "wb") as h:
        h.write(f.encrypt(datos) if f else datos)
    return ruta


def leer_audio(ruta):
    with open(ruta, "rb") as h:
        datos = h.read()
    if ruta.endswith(".enc"):
        f = _fernet()
        if f is None:
            raise RuntimeError("El audio está cifrado y falta FONOKIDS_CLAVE_AUDIO.")
        datos = f.decrypt(datos)
    return datos


# ------------------------------------------------------------------ perfil, evolución y recomendaciones
EJERCICIOS_POR_FONEMA = {
    "p": ["Mejillas infladas", "Pa-ta-ka rápido", "Soplar la vela"], "b": ["Mejillas infladas", "Soplar la vela"], "m": ["Mi mamá me mima", "Beso"],
    "f": ["Soplar la vela"], "t": ["Pa-ta-ka rápido", "Los tres tigres"], "d": ["Los tres tigres"], "s": ["Sonrisa grande", "Soplar la vela"],
    "n": ["Pa-ta-ña (mañana)"], "l": ["Pablito y el clavito"], "ɾ": ["Los tres tigres", "Los carros del ferrocarril"], "r": ["Los carros del ferrocarril"],
    "ɲ": ["Pa-ta-ña (mañana)"], "tʃ": ["Soplar la vela"], "ʝ": ["Sonrisa grande"], "k": ["Pa-ta-ka rápido", "Pablito y el clavito"],
    "g": ["Los tres tigres"], "x": ["Boca abierta"], "pl": ["Pablito y el clavito"], "bl": ["Pablito y el clavito"], "kl": ["Pablito y el clavito"],
    "pr": ["Los carros del ferrocarril"], "br": ["Los carros del ferrocarril"], "tr": ["Los tres tigres"], "gr": ["Los tres tigres"],
}


def _es_correcta(p):
    return p["estado_final"] == "correcta"


def _es_valida(p):
    return p["estado_final"] != "no_concluyente"


def perfil(clave):
    nino = obtener_nino(clave)
    prods = producciones(clave)
    validas = [p for p in prods if _es_valida(p)]
    correctas = [p for p in validas if _es_correcta(p)]
    por_fonema = {}
    for p in prods:
        f = p["fonema_objetivo"] or "(habla libre)"
        d = por_fonema.setdefault(f, {"fonema": f, "intentos": 0, "validos": 0, "correctas": 0, "con_errores": 0, "posiciones": set(), "tipos": {}, "palabras": set()})
        d["intentos"] += 1
        d["palabras"].add(p["palabra"])
        if _es_valida(p):
            d["validos"] += 1
            if _es_correcta(p):
                d["correctas"] += 1
            else:
                d["con_errores"] += 1
                for e in p["errores"]:
                    if e.get("posicion"):
                        d["posiciones"].add(e["posicion"])
                    d["tipos"][e["tipo"]] = d["tipos"].get(e["tipo"], 0) + 1
    tablas = []
    for d in por_fonema.values():
        d["posiciones"] = sorted(d["posiciones"])
        d["palabras"] = sorted(d["palabras"])
        tablas.append(d)
    tablas.sort(key=lambda d: (-d["con_errores"], d["fonema"]))
    tipos = {"sustitucion": 0, "omision": 0, "distorsion": 0, "adicion": 0, "inversion": 0}
    for p in validas:
        if not _es_correcta(p):
            for e in p["errores"]:
                tipos[e["tipo"]] = tipos.get(e["tipo"], 0) + 1
    # evolución: % de correctas por sesión
    evol = {}
    for p in validas:
        s = evol.setdefault(p["sesion_id"], {"sesion_id": p["sesion_id"], "ts": p["ts"], "validas": 0, "correctas": 0})
        s["validas"] += 1
        s["correctas"] += 1 if _es_correcta(p) else 0
    evolucion = sorted(evol.values(), key=lambda s: s["ts"])
    recomendaciones = []
    for d in tablas:
        if d["con_errores"] > 0 and d["fonema"] in EJERCICIOS_POR_FONEMA:
            recomendaciones.append({"fonema": d["fonema"], "ejercicios": EJERCICIOS_POR_FONEMA[d["fonema"]],
                                    "motivo": f"{d['con_errores']} de {d['validos']} producciones con posibles dificultades"})
    return {
        "nino": nino,
        "resumen": {"palabras_evaluadas": len({p["palabra"] for p in prods}), "producciones": len(prods), "validas": len(validas),
                    "correctas": len(correctas), "con_dificultades": len(validas) - len(correctas),
                    "no_concluyentes": len(prods) - len(validas), "pendientes_de_revision": sum(1 for p in prods if not p["estado_profesional"])},
        "por_fonema": tablas, "tipos_de_error": tipos, "evolucion": evolucion, "recomendaciones": recomendaciones, "producciones": prods,
        "aviso": "Resultados automáticos de apoyo: no son un diagnóstico clínico. Deben ser revisados y validados por un profesional.",
    }
