import re
"""API de la Evaluación Inteligente de la Pronunciación (FastAPI). Se registra desde main.py con `registrar(app, deps)`.

Seguridad: sin consentimiento del tutor no se analiza ni se guarda nada; los audios solo se guardan con consentimiento y se
sirven únicamente al profesional (PIN); si existe FONOKIDS_CLAVE_AUDIO se guardan cifrados. El PIN sale de FONOKIDS_PIN_PROFESIONAL;
si no está definido se genera uno al azar al arrancar y se muestra en la consola del servidor.
"""
import os
import secrets
import wave
import shutil
import tempfile

from fastapi import APIRouter, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

import banco_fonemas
import evaluacion as ev

ACTIVIDADES = {"repeticion", "denominacion", "frases", "espontanea"}
PIN = os.environ.get("FONOKIDS_PIN_PROFESIONAL") or f"{secrets.randbelow(10 ** 6):06d}"
_PIN_GENERADO = not os.environ.get("FONOKIDS_PIN_PROFESIONAL")
_cache = {}


class Revision(BaseModel):
    estado: str
    observacion: str = ""


class PinEntrada(BaseModel):
    pin: str


# Parámetros de la fusión de opiniones (se calibran con tus audios y con los de Mendeley: ver scripts/_tmp/calib_fonema.py).
FUSION_CONF_TEXTO = 0.5
FUSION_PROB_CLASIF = 0.8
FUSION_GOP_OK = -2.5


ANALIZAR_TODO_EL_CONTEXTO = False      # True: califica también cada palabra suelta de la frase; False: solo las palabras pedidas


def _subir_volumen(onda, ruta, objetivo=0.7, max_ganancia=60.0):
    """Sube el volumen de una respuesta hablada (pico a `objetivo`) sin pasar de `max_ganancia` veces, y la guarda en `ruta` como wav de 16 kHz.
    Devuelve la onda ya amplificada. Si la señal es casi silencio no la toca."""
    import numpy as np
    import wave as _wave
    x = np.asarray(onda.numpy() if hasattr(onda, "numpy") else onda, dtype=np.float32).reshape(-1)
    pico = float(np.max(np.abs(x))) if x.size else 0.0
    if pico < 5e-4:
        return onda
    g = min(objetivo / pico, max_ganancia)
    if g <= 1.05:
        return onda
    y = np.clip(x * g, -1.0, 1.0)
    try:
        with _wave.open(ruta, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
            w.writeframes((y * 32767).astype("<i2").tobytes())
    except Exception:
        return onda
    try:
        import torch
        return torch.from_numpy(y) if hasattr(onda, "numpy") else y
    except Exception:
        return y


def _pin_ok(pin):
    return bool(pin) and secrets.compare_digest(str(pin), PIN)


def registrar(app, deps):
    """`deps`: cargar_audio(ruta)->tensor 16 kHz, puntuar(ruta, texto)->dict del motor, segundos_de_voz(tensor), modelo_listo()->bool, texto_a_fonemas(texto)."""
    r = APIRouter(prefix="/evaluacion")
    if _PIN_GENERADO:
        print(f"[evaluación] PIN del panel profesional (cambia en cada arranque; fíjalo con FONOKIDS_PIN_PROFESIONAL): {PIN}", flush=True)

    def exigir(x_pin_profesional, pin=None):
        if not _pin_ok(x_pin_profesional or pin):
            raise HTTPException(status_code=401, detail="PIN profesional incorrecto.")

    def con_base(f):
        try:
            return f()
        except ev.SinBaseDeDatos as e:
            raise HTTPException(status_code=503, detail=str(e))

    @r.get("/estado")
    def estado():
        try:
            ev.listar_ninos()
            mysql = True
        except ev.SinBaseDeDatos:
            mysql = False
        return {"mysql": mysql, "modelo_audio": bool(deps["modelo_listo"]()), "audio_cifrado": ev._fernet() is not None}

    @r.get("/banco")
    def banco():
        if "banco" not in _cache:
            _cache["banco"] = {"palabras": banco_fonemas.banco(deps["texto_a_fonemas"]), "frases": banco_fonemas.FRASES,
                               "preguntas": banco_fonemas.PREGUNTAS, "fonemas": banco_fonemas.fonemas_del_banco()}
        return _cache["banco"]

    # ---- consentimiento del tutor
    @r.post("/consentimiento")
    def consentimiento(nombre: str = Form(...), tutor: str = Form(""), acepta: bool = Form(...), edad: int = Form(None)):
        if acepta and not tutor.strip():
            raise HTTPException(status_code=400, detail="Escribe el nombre del padre, madre o tutor que autoriza.")
        return con_base(lambda: ev.registrar_consentimiento(nombre, tutor, acepta, edad))

    @r.get("/consentimiento")
    def ver_consentimiento(nombre: str):
        n = con_base(lambda: ev.obtener_nino(ev.clave_nombre(nombre)))
        return {"autorizado": bool(n and n["consentimiento"]), "nino": n}

    @r.post("/sesion")
    def nueva_sesion(nombre: str = Form(...), edad: int = Form(None)):
        clave = ev.clave_nombre(nombre)
        if not con_base(lambda: ev.tiene_consentimiento(clave)):
            raise HTTPException(status_code=403, detail="Falta la autorización del padre, madre o tutor.")
        return {"sesion_id": con_base(lambda: ev.crear_sesion(clave, edad))}

    # ---- análisis de una producción
    @r.post("/analizar")
    async def analizar(audio: UploadFile = File(...), nombre: str = Form(...), actividad: str = Form(...), palabra: str = Form(""),
                       fonema: str = Form(""), posicion: str = Form(""), sesion_id: int = Form(None)):
        if actividad not in ACTIVIDADES:
            raise HTTPException(status_code=400, detail="Actividad no válida.")
        if not deps["modelo_listo"]():
            raise HTTPException(status_code=503, detail="El servidor todavía está cargando el modelo de audio.")
        clave = ev.clave_nombre(nombre)
        if not con_base(lambda: ev.tiene_consentimiento(clave)):
            raise HTTPException(status_code=403, detail="Falta la autorización del padre, madre o tutor: no se analiza ni se guarda nada.")
        if actividad != "espontanea" and not palabra.strip():
            raise HTTPException(status_code=400, detail="Falta la palabra o frase objetivo.")

        datos = await audio.read()
        with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as t:
            t.write(datos)
            ruta_tmp = t.name
        try:
            onda = deps["cargar_audio"](ruta_tmp)
            voz_s = deps["segundos_de_voz"](onda)
            calidad = ev.control_calidad(onda.numpy() if hasattr(onda, "numpy") else onda, 16000, voz_s)
            if actividad == "espontanea":
                libre = []
                if calidad["ok"]:
                    puntaje = deps["puntuar"](ruta_tmp, "a")           # el reconocimiento libre no depende del texto pedido
                    libre = (puntaje or {}).get("reconocido_libre", "").split()
                analisis = {"estado": "no_concluyente" if not calidad["ok"] else "requiere_revision", "errores": [], "avisos": [],
                            "esperado_ipa": "", "producido_ipa": " ".join(libre), "confianza": None,
                            "etiqueta": ev.ETIQUETA_ESTADO["no_concluyente" if not calidad["ok"] else "requiere_revision"],
                            "nota_confianza": "Habla espontánea: se guarda como muestra para revisión; no hay palabra objetivo contra la cual comparar."}
            else:
                if not calidad["ok"]:
                    esperados = [ev.norm(f) for f in deps["texto_a_fonemas"](palabra)]
                    analisis = ev.analizar(esperados, [None] * len(esperados), [], calidad, fonema)
                else:
                    puntaje = deps["puntuar"](ruta_tmp, palabra)
                    if puntaje is None:
                        raise HTTPException(status_code=422, detail="No se pudo analizar el audio.")
                    # segunda opinión: transcripción en español (solo para palabras sueltas; en frases la comparación letra a letra no es fiable)
                    texto_es, fon_es = None, None
                    if actividad in ("repeticion", "denominacion") and deps.get("transcribir_es"):
                        texto_es = deps["transcribir_es"](onda)
                        if texto_es:
                            try:
                                fon_es = [ev.norm(f) for f in deps["texto_a_fonemas"](texto_es.replace(" ", ""))]
                            except Exception:
                                fon_es = None
                    analisis = ev.analizar(puntaje["fonemas"], puntaje["scores"], puntaje["reconocido_libre"].split(), calidad, fonema, fon_es, texto_es)
            ruta_audio = ev.guardar_audio(clave, datos) if calidad["ok"] else None
            pid = con_base(lambda: ev.guardar_produccion(clave, sesion_id, actividad, palabra.strip(), fonema or None, posicion or None,
                                                         analisis, calidad, ruta_audio))
            return {"id": pid, "estado": analisis["estado"], "etiqueta": analisis["etiqueta"], "calidad": calidad,
                    "mensaje_calidad": ev.MENSAJE_CALIDAD.get(calidad["motivo"]) if not calidad["ok"] else None,
                    "errores": analisis["errores"], "avisos": analisis["avisos"], "esperado_ipa": analisis["esperado_ipa"],
                    "producido_ipa": analisis["producido_ipa"], "transcripcion": analisis.get("transcripcion"), "confianza": analisis["confianza"], "nota_confianza": analisis["nota_confianza"]}
        finally:
            try:
                os.remove(ruta_tmp)
            except OSError:
                pass

    # ---- conversación guiada (en vez de un juego): el planificador pregunta, el niño conversa y se analizan las palabras objetivo
    @r.post("/conversacion/siguiente")
    def conv_siguiente(datos: dict):
        import conversacion as cv
        d = datos or {}
        return cv.siguiente_pregunta(d.get("historial") or [], d.get("escenario") or None, d.get("nombre") or None, d.get("palabras") or None)

    def _comentario_foni(texto):
        """Frase de Foni que reacciona a lo que contó el niño, escrita por el modelo de lenguaje local; None si no hay modelo (se usa la plantilla)."""
        try:
            import llm as _llm
            return _llm.comentario_de_foni(texto)
        except Exception:
            return None

    @r.post("/conversacion/turno")
    async def conv_turno(audio: UploadFile = File(...), nombre: str = Form(...), sesion_id: int = Form(None),
                         pregunta_id: str = Form(""), fonema: str = Form(""), objetivos: str = Form("[]"), video: UploadFile = File(None)):
        import json as _json
        import conversacion as cv
        if not deps["modelo_listo"]():
            raise HTTPException(status_code=503, detail="El servidor todavía está cargando el modelo de audio.")
        clave = ev.clave_nombre(nombre)
        if not con_base(lambda: ev.tiene_consentimiento(clave)):
            raise HTTPException(status_code=403, detail="Falta la autorización del padre, madre o tutor: no se analiza ni se guarda nada.")
        try:
            objs = _json.loads(objetivos) or []
        except Exception:
            objs = []
        datos = await audio.read()
        with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as t:
            t.write(datos)
            ruta_tmp = t.name
        ruta_video = None           # el video de la respuesta (opcional): con él se mide la boca en TODAS las palabras de la frase, no solo en la pedida
        if video is not None:
            try:
                dv = await video.read()
                if dv:
                    with tempfile.NamedTemporaryFile(delete=False, suffix=os.path.splitext(video.filename or "")[1] or ".webm") as tv:
                        tv.write(dv)
                        ruta_video = tv.name
            except Exception:
                ruta_video = None
        try:
            onda = deps["cargar_audio"](ruta_tmp)
            # El niño NO tiene que hablar fuerte: cada micrófono entrega un volumen distinto (el de una laptop llega muy bajito). Se sube el volumen de la respuesta antes de
            # medirla y de reconocerla, y el archivo que leen los demás modelos se reemplaza por esa versión.
            nivel_original = ev.control_calidad(onda.numpy() if hasattr(onda, "numpy") else onda, 16000, None)["nivel"]
            onda = _subir_volumen(onda, ruta_tmp)
            voz_s = deps["segundos_de_voz"](onda)
            calidad = ev.control_calidad(onda.numpy() if hasattr(onda, "numpy") else onda, 16000, voz_s, snr_min=4.0)
            calidad["nivel"] = nivel_original
            transcribir = deps.get("transcribir_conv") or deps.get("transcribir_es")
            conf_pal = {}
            if calidad["ok"] and deps.get("transcribir_conf"):
                texto, conf_pal = deps["transcribir_conf"](onda)
                texto = texto or ""
            else:
                texto = (transcribir(onda) or "") if (calidad["ok"] and transcribir) else ""
            halladas = cv.buscar_objetivos(texto, objs) if texto else []
            resc = None
            if not halladas and texto and len(objs) == 1:
                import archivo as _ar0
                resc = _ar0.rescate_por_texto(texto, objs[0]["palabra"], deps, ev)
            hallazgos = []
            for o in halladas:
                palabra_dicha = o.get("dicha") or o["palabra"]
                pf = deps["puntuar_en_frase"](ruta_tmp, texto, palabra_dicha) if deps.get("puntuar_en_frase") else None
                if not pf or not pf.get("scores"):
                    continue
                esperados = [ev.norm(f) for f in pf["fonemas"]]
                an = ev.analizar(esperados, pf["scores"], list(pf.get("ventana_reconocida") or []), calidad, o.get("fonema"))
                import archivo as _ar
                modelo_ent = _ar.clasificar_palabra(onda, pf.get("t_inicio") or 0.0, pf.get("t_fin") or 0.0, palabra_dicha, deps)
                ruta_audio = ev.guardar_audio(clave, datos) if calidad["ok"] else None
                con_base(lambda: ev.guardar_produccion(clave, sesion_id, "espontanea", palabra_dicha, o.get("fonema") or None,
                                                       o.get("posicion") or None, an, calidad, ruta_audio))
                hallazgos.append({"frase": texto, "objetivo": o["palabra"], "palabra": palabra_dicha, "fonema": o.get("fonema"), "estado": an["estado"], "etiqueta": an["etiqueta"],
                                  "errores": an["errores"], "esperado_ipa": an["esperado_ipa"], "producido_ipa": an.get("producido_ipa", ""),
                                  "modelo_entrenado": modelo_ent})
            if resc:
                err = [e for e in resc["errores"] if e["objetivo"]]
                est = f"posible_{err[0]['tipo']}" if err else "correcta"
                an = {"estado": est, "errores": resc["errores"], "avisos": [], "esperado_ipa": " ".join(resc["esperados"]), "producido_ipa": " ".join(resc["producidos"]),
                      "confianza": 0.6, "etiqueta": ev.ETIQUETA_ESTADO.get(est, est), "nota_confianza": f"Se oyó «{resc['dicha']}» en lugar de «{resc['palabra']}»."}
                ruta_audio = ev.guardar_audio(clave, datos)
                con_base(lambda: ev.guardar_produccion(clave, sesion_id, "espontanea", resc["palabra"], objs[0].get("fonema") or None, objs[0].get("posicion") or None, an, calidad, ruta_audio))
                import archivo as _ar1
                hallazgos.append({"frase": texto, "objetivo": resc["palabra"], "palabra": resc["palabra"], "fonema": objs[0].get("fonema"), "estado": est, "etiqueta": an["etiqueta"],
                                  "errores": resc["errores"], "esperado_ipa": an["esperado_ipa"], "producido_ipa": an["producido_ipa"], "via": "palabra_parecida", "confiable": True,
                                  "dicha": resc["dicha"], "modelo_entrenado": _ar1.clasificar_palabra(onda, 0.0, len(onda) / 16000.0, resc["palabra"], deps)})
            # Palabras dichas MAL: el reconocedor de texto no las entiende («poa»), pero por los SONIDOS que se oyeron se ve cuál quiso decir.
            # Se recorta ese tramo del audio y se mide contra la palabra esperada (puntaje por sonido), igual que una palabra dicha bien.
            if calidad["ok"] and objs and not resc:
                pt = deps["puntuar"](ruta_tmp, "a") or {}
                libre_toda = (pt.get("reconocido_libre") or "").split()
                c = cv.buscar_intentos(libre_toda, objs, deps["texto_a_fonemas"], ev.norm, ya_halladas=halladas)
                if c:
                    toks = pt.get("tokens_libres") or []
                    i0, i1 = c["tramo"]
                    an = None
                    if toks and 0 <= i0 < i1 <= len(toks):
                        seg0 = max(toks[i0][1] * 0.02 - 0.12, 0.0)
                        seg1 = (toks[i1 - 1][2] + 1) * 0.02 + 0.12
                        x = (onda.numpy() if hasattr(onda, "numpy") else onda)[int(seg0 * 16000):int(seg1 * 16000)]
                        ruta_clip = ruta_tmp + ".clip.wav"
                        try:
                            with wave.open(ruta_clip, "wb") as w:
                                w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
                                w.writeframes((x.clip(-1, 1) * 32767).astype("int16").tobytes())
                            pc = deps["puntuar"](ruta_clip, c["palabra"])
                            if pc:
                                an = ev.analizar(pc["fonemas"], pc["scores"], pc["reconocido_libre"].split(), calidad, c.get("fonema"))
                        finally:
                            try:
                                os.remove(ruta_clip)
                            except OSError:
                                pass
                    if an is None:
                        an = ev.analizar(c["esperados"], [None] * len(c["esperados"]), c["ventana"], calidad, c.get("fonema"))
                    an["nota_confianza"] = "Palabra dicha distinta a la esperada: se identificó por los sonidos oídos, sin texto. Confirmar con la escucha."
                    ruta_audio = ev.guardar_audio(clave, datos)
                    con_base(lambda: ev.guardar_produccion(clave, sesion_id, "espontanea", c["palabra"], c.get("fonema") or None,
                                                           c.get("posicion") or None, an, calidad, ruta_audio))
                    hallazgos.append({"frase": texto, "objetivo": c["palabra"], "palabra": c["palabra"], "fonema": c.get("fonema"), "estado": an["estado"], "etiqueta": an["etiqueta"],
                                      "errores": an["errores"], "esperado_ipa": an["esperado_ipa"], "producido_ipa": an.get("producido_ipa") or " ".join(c["ventana"]),
                                      "via": "sonidos", "alternativas": c.get("alternativas", [])})
            # El niño responde a UNA imagen: se sabe qué palabra debía decir. Si el reconocedor de texto no la entendió (la dijo muy distinta o con poca voz),
            # igual se mide la palabra esperada contra el audio, así no hace falta que el niño repita. Solo si dijo con claridad OTRA palabra se omite.
            if not hallazgos and calidad["ok"] and len(objs) == 1 and voz_s >= 0.4:
                o = objs[0]
                esp_w = cv._sin_tildes(o["palabra"])
                otra = False
                for w2 in re.findall(r"[a-záéíóúüñ]+", (texto or "").lower()):
                    if len(w2) >= 3 and cv._sin_tildes(w2)[:3] != esp_w[:3] and conf_pal.get(w2, 0.0) >= 0.6:
                        otra = True        # dijo con claridad otra palabra («auto» por «carro»)
                if not otra:
                    pt2 = deps["puntuar"](ruta_tmp, o["palabra"])
                    if pt2 and pt2.get("scores"):
                        libre2 = [ev.norm(x) for x in (pt2.get("reconocido_libre") or "").split()]
                        esp2 = [ev.norm(f) for f in pt2["fonemas"]]
                        dist2, _, _, _ = cv.mejor_ventana(esp2, libre2) if libre2 else (1.0, None, 0, 0)
                        if dist2 <= 0.6:        # se parece lo bastante a la palabra pedida: se mide
                            an = ev.analizar(esp2, pt2["scores"], libre2, calidad, o.get("fonema"))
                            an["nota_confianza"] = "Palabra de la imagen: el reconocedor de texto no la entendió; se midió contra la palabra esperada."
                            ruta_audio = ev.guardar_audio(clave, datos)
                            con_base(lambda: ev.guardar_produccion(clave, sesion_id, "espontanea", o["palabra"], o.get("fonema") or None,
                                                                   o.get("posicion") or None, an, calidad, ruta_audio))
                            import archivo as _ar
                            hallazgos.append({"frase": texto, "objetivo": o["palabra"], "palabra": o["palabra"], "fonema": o.get("fonema"), "estado": an["estado"],
                                              "etiqueta": an["etiqueta"], "errores": an["errores"], "esperado_ipa": an["esperado_ipa"],
                                              "producido_ipa": " ".join(libre2), "via": "esperada", "confiable": True,
                                              "modelo_entrenado": _ar.clasificar_palabra(onda, 0.0, len(onda) / 16000.0, o["palabra"], deps)})
            if not hallazgos:        # no apareció la palabra: se guarda igual la muestra para revisión
                libre = []
                if calidad["ok"]:
                    libre = ((deps["puntuar"](ruta_tmp, "a") or {}).get("reconocido_libre", "")).split()
                est = "no_concluyente" if not calidad["ok"] else "requiere_revision"
                an = {"estado": est, "errores": [], "avisos": [], "esperado_ipa": "", "producido_ipa": " ".join(libre), "confianza": None,
                      "etiqueta": ev.ETIQUETA_ESTADO[est], "transcripcion": ({"texto": texto} if texto else None),
                      "nota_confianza": "Conversación: no apareció la palabra objetivo; se guarda como muestra para revisión."}
                ruta_audio = ev.guardar_audio(clave, datos) if calidad["ok"] else None
                con_base(lambda: ev.guardar_produccion(clave, sesion_id, "espontanea", "", fonema or None, None, an, calidad, ruta_audio))
            # Si lo único que falló es OTRO sonido de la palabra (la vocal de «serpiente»), para el sonido que se evalúa la palabra está bien (igual que en el análisis de grabaciones).
            for h_ in hallazgos:
                if h_.get("fonema") and str(h_.get("estado", "")).startswith("posible") and not any(e_.get("objetivo") for e_ in h_.get("errores", [])):
                    h_["estado"], h_["etiqueta"] = "correcta", ev.ETIQUETA_ESTADO["correcta"]
            hallo_obj = bool(hallazgos)          # lo que usa el planificador: ¿dijo alguna palabra de las que se esperaban?
            # Alerta por PUNTAJE (calibrada con el dataset de niños de Mendeley): con voces de niños el reconocimiento de texto falla mucho y las reglas dejaban sin resultado
            # a 2 de cada 3 audios. Si se sabe la palabra pedida, se mide su peor sonido contra el audio: por debajo de -4 se marca «posible dificultad, a revisar»
            # (NO es un error confirmado: es una alerta para que un profesional escuche la grabación).
            if calidad["ok"] and len(objs) == 1 and voz_s >= 0.4:
                try:
                    pg = deps["puntuar"](ruta_tmp, objs[0]["palabra"])
                    sc_todo = [(x, k) for k, x in enumerate((pg or {}).get("scores") or []) if x is not None]
                    objetivos_f = ev.objetivos_de(objs[0].get("fonema"))
                    sc_sonido = [(x, k) for x, k in sc_todo if k < len((pg or {}).get("fonemas") or []) and ev.norm(pg["fonemas"][k]) in objetivos_f]
                    # Se mira el peor puntaje del SONIDO que se evalúa (con el dataset de Mendeley: 77 % de los errores y solo 18 % de falsas alarmas, umbral estable
                    # en -4,25 en todos los pliegues de la validación). Si la palabra no tiene ese sonido, se mira la palabra entera con un umbral más estricto (-4,0).
                    sc = sc_sonido or sc_todo
                    umbral_g = -4.25 if sc_sonido else -4.0
                    if sc:
                        peor, k_peor = min(sc)
                        sosp = {"gop_min": round(float(peor), 2), "fonema": ev.norm(pg["fonemas"][k_peor]) if k_peor < len(pg["fonemas"]) else None,
                                "umbral": umbral_g, "alerta": bool(peor < umbral_g), "del_sonido_evaluado": bool(sc_sonido)}
                        # Cada sonido de la palabra con su tiempo en el audio (cuadros de 20 ms) y su puntaje: sirve para dibujarlos sobre la onda, como en Praat.
                        alin = []
                        for k_f, (f_, sc_, tr_) in enumerate(zip(pg.get("fonemas") or [], pg.get("scores") or [], pg.get("tramos") or [])):
                            alin.append({"f": ev.norm(f_), "t0": round((pg.get("desfase_s") or 0.0) + tr_[0] * 0.02, 3), "t1": round((pg.get("desfase_s") or 0.0) + (tr_[1] + 1) * 0.02, 3),
                                         "gop": None if sc_ is None else round(float(sc_), 2), "objetivo": ev.norm(f_) in objetivos_f})
                        sosp["alineacion"] = alin
                        propios = [h for h in hallazgos if cv._sin_tildes(h.get("objetivo") or h.get("palabra") or "") == cv._sin_tildes(objs[0]["palabra"])]
                        if propios:
                            for h in propios:
                                h["sospecha"] = sosp
                        else:
                            est = "requiere_revision" if sosp["alerta"] else "correcta"
                            hallazgos.append({"frase": texto, "objetivo": objs[0]["palabra"], "palabra": objs[0]["palabra"], "fonema": objs[0].get("fonema"), "estado": est,
                                              "etiqueta": ev.ETIQUETA_ESTADO[est], "errores": [], "esperado_ipa": " ".join(ev.norm(f) for f in pg["fonemas"]),
                                              "producido_ipa": pg.get("reconocido_libre", ""), "via": "puntaje", "confiable": True, "sospecha": sosp})
                except Exception as e:
                    print(f"[AVISO] No se pudo medir el puntaje de la palabra pedida ({e}).", flush=True)
            # Además de las palabras esperadas, se analizan TODAS las palabras que dijo el niño (como en el análisis de una grabación):
            # si dijo mal una palabra que no era la pedida, también cuenta.
            # Solo se califican las palabras de la adivinanza (la pedida y su versión mal dicha); el resto de la frase («eso es un…») solo sirve para entender el contexto.
            if ANALIZAR_TODO_EL_CONTEXTO and calidad["ok"] and pregunta_id != "c0":          # (la respuesta al nombre no se evalúa)
                try:
                    import archivo as _ar
                    ya = {cv._sin_tildes(h["palabra"]) for h in hallazgos}
                    ini_ya = {x[:2] for x in ya}      # una palabra mal escrita que empieza igual que la esperada («cado» por «carro») ya está explicada
                    extra = _ar.analizar_voz(onda.numpy() if hasattr(onda, "numpy") else onda, deps, ev, guardar=None, ruta_video=ruta_video)
                    for h in extra.get("hallazgos", []):
                        pw = cv._sin_tildes(h["palabra"])
                        if pw in ya or (hallo_obj and pw[:2] in ini_ya):
                            continue
                        hallazgos.append({**h, "via": "conversacion"})
                except Exception as e:
                    print(f"[AVISO] No se pudo analizar el resto de las palabras de la respuesta ({e}).", flush=True)
            # FUSIÓN de opiniones (audio): el reconocedor libre de sonidos a veces «ve» un error que el puntaje del sonido contradice (la R fuerte dicha como vibrante suave, la /k/ inicial
            # cortada en la grabación). Si el reconocedor de texto entendió EXACTAMENTE la palabra pedida y el puntaje del sonido evaluado es bueno (o el clasificador entrenado con tus
            # audios dice «correcta» con seguridad), la palabra se da por bien dicha. Nunca se cambia una sustitución ni una adición, ni una palabra que no se entendió.
            try:
                if calidad["ok"] and len(objs) == 1:
                    esp_n = cv._sin_tildes(objs[0]["palabra"])
                    pal_texto = [w2 for w2 in re.findall(r"[a-záéíóúüñ]+", (texto or "").lower()) if cv._sin_tildes(w2) == esp_n]
                    exacto = bool(pal_texto) and conf_pal.get(pal_texto[0], 0.0) >= FUSION_CONF_TEXTO
                    import archivo as _arf
                    for h_ in hallazgos:
                        if cv._sin_tildes(h_.get("objetivo") or h_.get("palabra") or "") != esp_n or h_.get("estado") not in ("requiere_revision", "posible_omision", "posible_distorsion"):
                            continue
                        errs = [e_ for e_ in (h_.get("errores") or []) if e_.get("objetivo") is not False]
                        if any(e_.get("tipo") in ("sustitucion", "adicion") for e_ in errs):
                            continue
                        mod = h_.get("modelo_entrenado") or _arf.clasificar_palabra(onda, 0.0, len(onda) / 16000.0, objs[0]["palabra"], deps)
                        if mod and not h_.get("modelo_entrenado"):
                            h_["modelo_entrenado"] = mod
                        gop = (h_.get("sospecha") or {}).get("gop_min")
                        gop_ok = gop is not None and gop >= FUSION_GOP_OK
                        con_clasif = bool(mod and not mod.get("generico") and mod.get("es_correcto") and mod.get("prob", 0) >= FUSION_PROB_CLASIF)
                        motivo = None
                        if exacto and gop_ok:
                            motivo = "el reconocedor entendió la palabra y el puntaje del sonido evaluado es bueno"
                        elif exacto and not errs and gop_ok:
                            motivo = "el puntaje del sonido evaluado es bueno y no se midió ningún error"
                        elif exacto and con_clasif:
                            motivo = "el reconocedor entendió la palabra y el clasificador entrenado la calificó correcta"
                        if motivo:
                            h_["estado"], h_["etiqueta"] = "correcta", ev.ETIQUETA_ESTADO["correcta"]
                            h_["errores"] = []
                            if h_.get("sospecha"):
                                h_["sospecha"] = {**h_["sospecha"], "alerta": False}
                            h_["nota_fusion"] = "Dada por bien dicha: " + motivo + "."
            except Exception as e:
                print(f"[AVISO] Fusión de opiniones: {e}", flush=True)
            # CONTEXTO: se sabe de qué trata la pregunta («comida»). Una palabra que el reconocedor escribió y que NO es del tema pero está a un sonido de una que sí lo es
            # («tota» por «torta») es esa palabra dicha mal; salvo que sea un nombre («mi tía Tota»), que no se evalúa.
            tema = cv.palabras_del_tema(pregunta_id, objs)
            try:
                quiso_llm = {}
                if calidad["ok"] and texto and pregunta_id != "c0":
                    try:
                        import llm as _llm
                        quiso_llm = {cv._sin_tildes(x["dicha"]): x["quiso"] for x in _llm.palabras_mal_dichas(texto)}      # el modelo de lenguaje lee la frase; los sonidos lo confirman
                    except Exception:
                        quiso_llm = {}
                if calidad["ok"] and texto and pregunta_id != "c0" and (tema or quiso_llm):
                    import archivo as _arc
                    tema_n = {cv._sin_tildes(w) for w in (tema or [])}
                    ya_h = {cv._sin_tildes(h.get("palabra") or "") for h in hallazgos} | {cv._sin_tildes(h.get("dicha") or "") for h in hallazgos}
                    previa = ""
                    for k_t, tk in enumerate(re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+", texto)):
                        s_t = cv._sin_tildes(tk)
                        nombre = (tk[:1].isupper() and k_t > 0) or previa in cv._ANTES_DE_NOMBRE
                        previa = s_t
                        if nombre or len(s_t) < 4 or s_t in tema_n or s_t in ya_h or s_t in cv._COMUNES:
                            continue
                        pf_c = deps["puntuar_en_frase"](ruta_tmp, texto, tk.lower()) if deps.get("puntuar_en_frase") else None
                        resc_c = None
                        for lista_c in ([[quiso_llm[s_t]]] if s_t in quiso_llm else []) + ([tema] if tema else []):
                            rc_c = _arc.rescatar_en_contexto(tk.lower(), lista_c, deps, ev)
                            if not rc_c or not any(e_["objetivo"] for e_ in rc_c["errores"]):
                                continue
                            if pf_c and not _arc._corrobora(rc_c, list(pf_c.get("ventana_reconocida") or [])):
                                continue
                            resc_c = rc_c
                            break
                        if resc_c is None:
                            continue
                        err_c = [e_ for e_ in resc_c["errores"] if e_["objetivo"]]
                        est_c = f"posible_{err_c[0]['tipo']}"
                        fon_c = _arc.a_clave(err_c[0]["esperado"] or err_c[0]["producido"] or "")
                        hallazgos.append({"frase": texto, "objetivo": resc_c["palabra"], "palabra": resc_c["palabra"], "dicha": resc_c["dicha"], "fonema": fon_c, "estado": est_c,
                                          "etiqueta": ev.ETIQUETA_ESTADO.get(est_c, est_c), "errores": err_c, "esperado_ipa": " ".join(resc_c["esperados"]),
                                          "producido_ipa": " ".join(resc_c["producidos"]), "via": "contexto", "confiable": True,
                                          "nota_confianza": f"Por el tema de la pregunta, «{resc_c['dicha']}» es «{resc_c['palabra']}» dicha distinto.",
                                          "t_inicio": round(pf_c.get("t_inicio") or 0.0, 2) if pf_c else None, "t_fin": round(pf_c.get("t_fin") or 0.0, 2) if pf_c else None,
                                          "modelo_entrenado": _arc.clasificar_palabra(onda, (pf_c or {}).get("t_inicio") or 0.0, (pf_c or {}).get("t_fin") or 0.0, resc_c["palabra"], deps)})
                        ya_h.add(s_t)
            except Exception as e:
                print(f"[AVISO] Análisis por contexto: {e}", flush=True)
            # SEÑALES de cómo habló (para el informe y para que Foni reaccione con cariño): voz bajita, repeticiones o tartamudeo, y si contestó la adivinanza.
            senales = {"voz_baja": False, "repeticiones": [], "otra_cosa": False}
            try:
                if calidad["ok"] and texto and pregunta_id != "c0":
                    senales["voz_baja"] = bool((calidad.get("nivel") or 1.0) < 0.004)      # solo si casi no se oye ni subiendo el volumen
                    reps = cv.detectar_repeticiones(texto)
                    ya_r = {r_["palabra"] for r_ in reps}
                    for h_ in hallazgos:
                        if h_.get("palabra") not in ya_r and cv.repeticion_en_sonidos((h_.get("producido_ipa") or "").split(), (h_.get("esperado_ipa") or "").split()):
                            reps.append({"palabra": h_["palabra"], "veces": 2, "tipo": "tartamudea"})
                            ya_r.add(h_["palabra"])
                    senales["repeticiones"] = reps
                    senales["otra_cosa"] = bool(objs and not cv.dijo_no(texto) and not cv.respondio_la_pregunta(objs, hallazgos, texto))
            except Exception as e:
                print(f"[AVISO] Señales de la respuesta: {e}", flush=True)
            return {"senales": senales, "transcripcion": texto, "calidad_ok": bool(calidad["ok"]), "hallo_palabra": hallo_obj,
                    "dijo_no": cv.dijo_no(texto) if texto else False, "hallazgos": hallazgos,
                    "frase_palabras": cv.clasificar_frase(texto, hallazgos, tema) if (texto and pregunta_id != "c0") else [],
                    "menciono": cv.palabras_mencionadas(texto, tema) if (texto and pregunta_id != "c0") else [],
                    "comentario": _comentario_foni(texto) if (texto and calidad["ok"] and pregunta_id not in ("c0",)) else None}
        finally:
            for _f in (ruta_tmp, ruta_video):
                try:
                    if _f:
                        os.remove(_f)
                except OSError:
                    pass

    @r.post("/conversacion/analisis")
    def conv_analisis(datos: dict):
        """Análisis para el profesional, redactado por un modelo de lenguaje a partir de los datos medidos (ver analisis_ia.py)."""
        import analisis_ia
        resumen = (datos or {}).get("resumen") or {}
        texto, quien, seg = analisis_ia.redactar(resumen)
        return {"texto": texto, "generado_por": quien, "segundos": seg}

    @r.post("/archivo")
    def analizar_archivo(archivo: UploadFile = File(...), nombre: str = Form(...), sesion_id: int = Form(None), esperado: str = Form("")):
        """Analiza una grabación (video o audio) de un niño hablando: ver archivo.py."""
        import archivo as ar
        if not deps["modelo_listo"]():
            raise HTTPException(status_code=503, detail="El servidor todavía está cargando el modelo de audio.")
        clave = ev.clave_nombre(nombre)
        if not con_base(lambda: ev.tiene_consentimiento(clave)):
            raise HTTPException(status_code=403, detail="Falta la autorización del padre, madre o tutor: no se analiza ni se guarda nada.")
        sufijo = os.path.splitext(archivo.filename or "")[1] or ".mp4"
        with tempfile.NamedTemporaryFile(delete=False, suffix=sufijo) as t:
            shutil.copyfileobj(archivo.file, t)
            ruta_tmp = t.name
        try:
            try:
                x = ar.extraer_audio_16k(ruta_tmp)
            except ar.SinAudio as e:
                raise HTTPException(status_code=400, detail=str(e))
            if len(x) / ar.SR > ar.MAX_SEGUNDOS_ARCHIVO:
                raise HTTPException(status_code=400, detail=f"El archivo dura más de {ar.MAX_SEGUNDOS_ARCHIVO // 60} minutos. Usa un trozo más corto.")
            if len(x) / ar.SR < 0.4:
                raise HTTPException(status_code=400, detail="El archivo es muy corto (menos de medio segundo).")
            rutas = {}

            def guardar(palabra, fonema, an, cal, wav_bytes):
                k = id(wav_bytes)
                if k not in rutas:
                    rutas[k] = ev.guardar_audio(clave, wav_bytes) if cal["ok"] else None
                con_base(lambda: ev.guardar_produccion(clave, sesion_id, "espontanea", palabra, fonema or None, None, an, cal, rutas[k]))

            return ar.analizar_voz(x, deps, ev, guardar, esperado=esperado,
                                  ruta_video=ruta_tmp if sufijo.lower() in (".mp4", ".webm", ".mov", ".mkv", ".avi", ".m4v") else None)
        finally:
            try:
                os.remove(ruta_tmp)
            except OSError:
                pass

    # ---- panel profesional
    @r.post("/profesional/entrar")
    def entrar(p: PinEntrada):
        if not _pin_ok(p.pin):
            raise HTTPException(status_code=401, detail="PIN profesional incorrecto.")
        return {"ok": True}

    @r.get("/profesional/ninos")
    def ninos(x_pin_profesional: str = Header(None)):
        exigir(x_pin_profesional)
        return con_base(ev.listar_ninos)

    @r.get("/profesional/perfil/{clave}")
    def perfil(clave: str, x_pin_profesional: str = Header(None)):
        exigir(x_pin_profesional)
        return con_base(lambda: ev.perfil(clave))

    @r.get("/profesional/audio/{pid}")
    def audio_de(pid: int, x_pin_profesional: str = Header(None), pin: str = Query(None)):
        exigir(x_pin_profesional, pin)
        p = con_base(lambda: ev.una_produccion(pid))
        if not p or not p.get("audio_path") or not os.path.exists(p["audio_path"]):
            raise HTTPException(status_code=404, detail="No hay audio guardado para esta producción.")
        return Response(content=ev.leer_audio(p["audio_path"]), media_type="audio/wav")

    @r.put("/profesional/revision/{pid}")
    def revision(pid: int, rev: Revision, x_pin_profesional: str = Header(None)):
        exigir(x_pin_profesional)
        try:
            return con_base(lambda: ev.revisar(pid, rev.estado, rev.observacion))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

    @r.delete("/profesional/audios/{clave}")
    def borrar_audios(clave: str, x_pin_profesional: str = Header(None)):
        exigir(x_pin_profesional)
        return {"audios_eliminados": con_base(lambda: ev.eliminar_audios(clave))}

    @r.delete("/profesional/nino/{clave}")
    def borrar_nino(clave: str, x_pin_profesional: str = Header(None)):
        exigir(x_pin_profesional)
        con_base(lambda: ev.eliminar_nino(clave))
        return {"ok": True}

    @r.get("/profesional/informe/{clave}.pdf")
    def informe_pdf(clave: str, x_pin_profesional: str = Header(None), pin: str = Query(None)):
        exigir(x_pin_profesional, pin)
        from evaluacion_pdf import generar_pdf
        datos = con_base(lambda: ev.perfil(clave))
        return Response(content=generar_pdf(datos), media_type="application/pdf",
                        headers={"Content-Disposition": f'inline; filename="informe_{clave}.pdf"'})

    app.include_router(r)
