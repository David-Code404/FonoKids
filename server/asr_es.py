"""Segunda opinión para la evaluación de la pronunciación: un transcriptor de español que escribe LETRAS
(jonatasgrosman/wav2vec2-large-xlsr-53-spanish, licencia Apache-2.0).

¿Por qué? El modelo de fonemas que ya usa la app (wav2vec2-xlsr-53-espeak) oye lo mismo en «plato» bien dicho que en «palato»: no sirve
para confirmar omisiones ni adiciones. Un transcriptor entrenado con texto en español escribe «folor» cuando se dice «folor» y «libo» cuando se
dice «libo». Es una señal independiente que se compara con la palabra pedida; nunca decide sola (ver evaluacion.integrar_transcripcion).

Se carga la primera vez que se usa (en media precisión para no pasarse de memoria de la GPU). Si el modelo no está o falla, devuelve None y el
módulo sigue funcionando solo con el modelo de fonemas. Se desactiva con FONOKIDS_ASR_ES=0.
"""
import os
import threading

import torch

NOMBRE = "jonatasgrosman/wav2vec2-large-xlsr-53-spanish"
_estado = {"modelo": None, "proc": None, "fallo": False, "dispositivo": None, "media": False}
_candado = threading.Lock()


def disponible():
    return os.environ.get("FONOKIDS_ASR_ES", "1") != "0" and not _estado["fallo"]


def _cargar():
    from huggingface_hub import hf_hub_download
    from transformers import Wav2Vec2Config, Wav2Vec2ForCTC, Wav2Vec2Processor
    dispositivo = "cuda" if torch.cuda.is_available() else "cpu"
    proc = Wav2Vec2Processor.from_pretrained(NOMBRE)
    modelo = Wav2Vec2ForCTC(Wav2Vec2Config.from_pretrained(NOMBRE))
    # carga manual y segura (transformers pide torch >= 2.6 para abrir .bin; así no hace falta actualizar nada)
    modelo.load_state_dict(torch.load(hf_hub_download(NOMBRE, "pytorch_model.bin"), map_location="cpu", weights_only=True))
    media = False
    try:
        modelo = modelo.to(dispositivo).eval()                 # precisión completa: la media (fp16) dejaba transcripciones vacías
    except RuntimeError:                                        # sin memoria de GPU: se pasa a media precisión como último recurso
        torch.cuda.empty_cache()
        modelo = modelo.to(dispositivo).half().eval()
        media = True
    _estado.update(modelo=modelo, proc=proc, dispositivo=dispositivo, media=media)
    print(f"[asr_es] Transcriptor de español listo ({dispositivo}{', media precisión' if media else ''}).", flush=True)


def transcribir(onda_16k):
    """`onda_16k`: señal mono a 16 kHz (tensor o arreglo). Devuelve el texto en minúsculas, o None si el modelo no está disponible."""
    if not disponible():
        return None
    try:
        with _candado:
            if _estado["modelo"] is None:
                _cargar()
            x = onda_16k.numpy() if hasattr(onda_16k, "numpy") else onda_16k
            entrada = _estado["proc"](x, sampling_rate=16000, return_tensors="pt")
            valores = entrada.input_values.to(_estado["dispositivo"])
            if _estado["media"]:
                valores = valores.half()
            with torch.inference_mode():
                logits = _estado["modelo"](valores).logits
            return _estado["proc"].batch_decode(torch.argmax(logits, dim=-1))[0].strip().lower()
    except Exception as e:  # sin el modelo, el módulo sigue con el de fonemas
        print(f"[AVISO] El transcriptor de español no está disponible ({e}).", flush=True)
        _estado["fallo"] = True
        return None
