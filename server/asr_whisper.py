"""Reconocedor de texto con Whisper (OpenAI) para la conversación y el análisis de grabaciones.

¿Por qué? El transcriptor anterior (wav2vec2 español) escribe lo que SUENA, y con voz de niño o ruido inventa palabras («aboapultaeuorea»).
Whisper conoce el idioma: entiende la palabra que el niño quiso decir aunque la pronuncie distinto, y aguanta mucho mejor el ruido y las voces
agudas. Eso es justo lo que se necesita aquí: Whisper dice QUÉ PALABRA quiso decir y el modelo de fonemas (wav2vec2) dice CÓMO la dijo.

El modelo va en models/asr/whisper-small (o el que indique FONOKIDS_WHISPER=nombre-de-carpeta; por ejemplo whisper-medium). Si no está, el
módulo no hace nada y la app sigue con el transcriptor de siempre. Se desactiva con FONOKIDS_WHISPER=0.
"""
import os
import re
import threading

import numpy as np
import torch

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_estado = {"modelo": None, "proc": None, "dispositivo": None, "dtype": None, "fallo": None, "nombre": None}
_candado = threading.Lock()

# Frases que Whisper inventa cuando casi no hay voz (alucinaciones conocidas): se descartan.
_ALUCINACIONES = re.compile(r"amara\.org|subt[ií]tulos|suscr[ií]b|gracias por (ver|mirar)|no olvides|hasta la pr[oó]xima|www\.|\.com\b|♪", re.I)


def _carpeta():
    """Carpeta del modelo: la que indique FONOKIDS_WHISPER; si no, whisper-medium si está, y si no whisper-small.
    large-v3-turbo queda opcional (FONOKIDS_WHISPER=whisper-large-v3-turbo): en las pruebas empata con small en total (9.1 % vs 9.5 %), aguanta mejor el ruido
    pero a veces escribe sílabas sin sentido en voz limpia, y gasta más memoria."""
    nombre = os.environ.get("FONOKIDS_WHISPER")
    if not nombre:
        nombre = next((n for n in ("whisper-medium", "whisper-small")
                       if os.path.exists(os.path.join(BASE_DIR, "models", "asr", n, "model.safetensors"))), "whisper-small")
    return nombre, os.path.join(BASE_DIR, "models", "asr", nombre)


def disponible():
    nombre, ruta = _carpeta()
    return nombre != "0" and _estado["fallo"] is None and os.path.exists(os.path.join(ruta, "model.safetensors"))


def nombre():
    return _estado["nombre"] or _carpeta()[0]


def _cargar():
    from transformers import WhisperForConditionalGeneration, WhisperProcessor
    nombre_, ruta = _carpeta()
    proc = WhisperProcessor.from_pretrained(ruta)
    usa_gpu = False
    if torch.cuda.is_available():
        libre, _ = torch.cuda.mem_get_info()
        peso = os.path.getsize(os.path.join(ruta, "model.safetensors"))
        usa_gpu = libre > peso * 1.35 + 0.4 * 1024 ** 3      # el modelo en media precisión + margen para trabajar
    dtype = torch.float16 if usa_gpu else torch.float32
    modelo = WhisperForConditionalGeneration.from_pretrained(ruta, dtype=dtype).to("cuda" if usa_gpu else "cpu").eval()
    _estado.update(modelo=modelo, proc=proc, dispositivo="cuda" if usa_gpu else "cpu", dtype=dtype, nombre=nombre_)
    print(f"[whisper] {nombre_} listo ({'GPU' if usa_gpu else 'CPU'}).", flush=True)


def _limpiar(texto):
    t = (texto or "").strip()
    if not t or _ALUCINACIONES.search(t):
        return ""
    palabras = t.lower().split()
    # bucle de repetición («sí sí sí sí sí…»): señal clara de alucinación
    if len(palabras) >= 8 and max(palabras.count(w) for w in set(palabras)) / len(palabras) > 0.6:
        return ""
    return t.lower()


def _confianza_palabras(ids, feats):
    """Qué tan seguro estuvo Whisper de cada palabra que escribió: {palabra_sin_signos_en_minúsculas: probabilidad_mínima_de_sus_piezas}.
    Se vuelve a pasar el texto ya decidido por el modelo y se lee la probabilidad que le daba a cada pieza."""
    m, proc = _estado["modelo"], _estado["proc"]
    gen = ids[0]
    tk = proc.tokenizer
    pref = torch.tensor(tk.convert_tokens_to_ids(["<|startoftranscript|>", "<|es|>", "<|transcribe|>", "<|notimestamps|>"]), device=gen.device)
    if gen[0].item() == pref[0].item():            # algunas versiones ya devuelven el prefijo
        gen = gen[len(pref):] if gen[1].item() == pref[1].item() else gen[1:]
    seq = torch.cat([pref, gen])
    with torch.inference_mode():
        lg = m(input_features=feats, decoder_input_ids=seq[:-1].unsqueeze(0)).logits[0].float().softmax(-1)
    pr = lg[torch.arange(len(pref) - 1, len(seq) - 1), gen].cpu().numpy()
    palabras, actual, ps = {}, "", []

    def cerrar():
        nonlocal actual, ps
        w = re.sub(r"[^a-záéíóúüñ]", "", actual.lower())
        if w and ps:
            palabras[w] = min(palabras.get(w, 1.0), float(min(ps)))
        actual, ps = "", []

    for t, p in zip(gen.tolist(), pr):
        pieza = proc.tokenizer.decode([t])
        if pieza.startswith("<|") or t >= proc.tokenizer.eos_token_id:
            continue
        if pieza.startswith(" ") and actual:
            cerrar()
        actual += pieza.strip()
        if re.search(r"[a-záéíóúüñ]", pieza.lower()):      # los signos (¡ ! ¿ ? .) no cuentan: dudar de la puntuación no es dudar de la palabra
            ps.append(p)
    cerrar()
    return palabras


def transcribir_con_confianza(onda_16k):
    """Como `transcribir`, pero devuelve (texto, {palabra: probabilidad mínima}). (None, {}) si Whisper no está disponible."""
    if not disponible():
        return None, {}
    try:
        with _candado:
            if _estado["modelo"] is None:
                _cargar()
            x = onda_16k.numpy() if hasattr(onda_16k, "numpy") else np.asarray(onda_16k)
            x = x.astype(np.float32).reshape(-1)
            trozos = [x[i:i + 28 * 16000] for i in range(0, len(x), 28 * 16000)] or [x]
            salida, conf = [], {}
            for t in trozos:
                if len(t) < 1600:
                    continue
                f = _estado["proc"](t, sampling_rate=16000, return_tensors="pt").input_features.to(_estado["dispositivo"], dtype=_estado["dtype"])
                with torch.inference_mode():
                    ids = _estado["modelo"].generate(f, language="es", task="transcribe", num_beams=4, max_new_tokens=220, do_sample=False)
                texto = _limpiar(_estado["proc"].batch_decode(ids, skip_special_tokens=True)[0])
                salida.append(texto)
                if texto:
                    try:
                        for w, v in _confianza_palabras(ids, f).items():
                            conf[w] = min(conf.get(w, 1.0), v)
                    except Exception as e:
                        print(f"[AVISO] No se pudo medir la confianza de Whisper ({e}).", flush=True)
            return " ".join(x for x in salida if x).strip(), conf
    except Exception as e:
        print(f"[AVISO] Whisper no está disponible ({e}); se usa el transcriptor de siempre.", flush=True)
        _estado["fallo"] = str(e)
        return None, {}


def transcribir(onda_16k):
    """`onda_16k`: señal mono a 16 kHz (tensor o arreglo). Devuelve el texto en minúsculas ('' si no hay voz), o None si Whisper no está disponible."""
    if not disponible():
        return None
    try:
        with _candado:
            if _estado["modelo"] is None:
                _cargar()
            x = onda_16k.numpy() if hasattr(onda_16k, "numpy") else np.asarray(onda_16k)
            x = x.astype(np.float32).reshape(-1)
            trozos = [x[i:i + 28 * 16000] for i in range(0, len(x), 28 * 16000)] or [x]      # Whisper trabaja de a 30 s
            salida = []
            for t in trozos:
                if len(t) < 1600:
                    continue
                f = _estado["proc"](t, sampling_rate=16000, return_tensors="pt").input_features
                f = f.to(_estado["dispositivo"], dtype=_estado["dtype"])
                with torch.inference_mode():
                    ids = _estado["modelo"].generate(f, language="es", task="transcribe", num_beams=4, max_new_tokens=220, do_sample=False)
                salida.append(_limpiar(_estado["proc"].batch_decode(ids, skip_special_tokens=True)[0]))
            return " ".join(s for s in salida if s).strip()
    except Exception as e:
        print(f"[AVISO] Whisper no está disponible ({e}); se usa el transcriptor de siempre.", flush=True)
        _estado["fallo"] = str(e)
        return None
