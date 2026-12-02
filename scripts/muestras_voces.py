"""Genera las mismas frases con Piper (la voz actual) y con Kokoro para escucharlas y elegir.
Uso:  .venv-fonokids\\Scripts\\python.exe scripts\\muestras_voces.py
Salida: scripts/_tmp/voces/<voz>__<n>.wav   (no toca el servidor)
"""
import os, sys, wave
import numpy as np
import soundfile as sf

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SALIDA = os.path.join(BASE, "scripts", "_tmp", "voces")
os.makedirs(SALIDA, exist_ok=True)

FRASES = [
    "¡Hola! Soy Fofo, te doy la bienvenida a FonoKids. Toca el botón naranja que dice jugar.",
    "Escribe tu nombre aquí.",
    "Di: delfín.",
    "¡Muy bien dicho! ¡Eres un campeón!",
    "¡Casi! Vamos a intentarlo otra vez, con calma.",
]
KOKORO_VOCES = ["ef_dora", "em_alex", "em_santa"]


def con_piper():
    from piper import PiperVoice
    voz = PiperVoice.load(os.path.join(BASE, "models", "piper", "es_MX-voz-foni-high.onnx"))
    for i, t in enumerate(FRASES, 1):
        with wave.open(os.path.join(SALIDA, f"piper_foni__{i}.wav"), "wb") as w:
            voz.synthesize_wav(t, w)
    print("Piper listo")


def con_kokoro():
    from kokoro import KPipeline
    pipe = KPipeline(lang_code="e")  # español
    for v in KOKORO_VOCES:
        for i, t in enumerate(FRASES, 1):
            partes = [np.asarray(a, dtype=np.float32) for _, _, a in pipe(t, voice=v, speed=0.92)]
            sf.write(os.path.join(SALIDA, f"kokoro_{v}__{i}.wav"), np.concatenate(partes), 24000)
        print("Kokoro", v, "listo")


if __name__ == "__main__":
    for f in (con_piper, con_kokoro):
        try:
            f()
        except Exception as e:  # una voz que falla no corta a la otra
            print("FALLÓ", f.__name__, "->", repr(e)[:300])
    print("Carpeta:", SALIDA)
