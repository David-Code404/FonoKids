"""Demostración con GRABACIONES REALES del proyecto (data/sesiones_continuas): en cada una la persona dice una palabra frente a la cámara, así que el audio y el video de cada
fila son de la MISMA grabación. Se extrae el audio del video, se pasa por el análisis de la conversación (audio) y por el análisis de video (labios y TCN + Conformer),
y se guarda en web/public/demo/resultado.json (la página #/demo lo lee al instante).

Uso (con el servidor encendido):  .venv-fonokids\\Scripts\\python.exe scripts\\generar_demo_real.py
"""
import glob
import json
import os
import shutil
import sys
import time
import unicodedata
import wave

import numpy as np
import requests

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "server"))
DEMO = os.path.join(RAIZ, "web", "public", "demo")
B = "http://localhost:8000"
# (palabra que dice la persona, sonido a evaluar, carpeta de la grabación). Lo que dice cada grabación se comprobó escuchándola con el reconocedor.
ITEMS = [("gato", "g", "gato_correcto"), ("perro", "r", "blanco_correcto"), ("blanco", "l", "platano_incorrecto"), ("carro", "r", "silla_incorrecto"),
         # respuestas reales guardadas de una sesión (solo audio, sin video): la persona dijo «opa» por «sopa» y «gobo» por «globo»
         ("sopa", "s", "AUDIO:4"), ("globo", "l", "AUDIO:5")]


def sin_tildes(t):
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def main():
    import archivo as ar
    clave = f"demo-{int(time.time())}"
    requests.post(B + "/evaluacion/consentimiento", data={"nombre": clave, "tutor": "Demostración con grabaciones del proyecto", "acepta": "true"})
    sesion = requests.post(B + "/evaluacion/sesion", data={"nombre": clave}).json().get("sesion_id")
    for viejo in glob.glob(os.path.join(DEMO, "*")):
        if os.path.basename(viejo) != "resultado.json":
            os.remove(viejo)
    salida = []
    for palabra, fon, carpeta in ITEMS:
        t0 = time.time()
        audio = os.path.join(DEMO, f"{palabra}.wav")
        video = None
        if carpeta.startswith("AUDIO:"):
            origen = sorted(glob.glob(os.path.join(RAIZ, "data", "evaluacion_audio", "nino-20261129191239", "*.wav")))[int(carpeta.split(":")[1])]
            shutil.copy(origen, audio)
        else:
            clip = glob.glob(os.path.join(RAIZ, "data", "sesiones_continuas", carpeta, "clips", "*.webm"))[0]
            video = os.path.join(DEMO, f"{palabra}.webm")
            shutil.copy(clip, video)
            x = ar.extraer_audio_16k(clip)
            with wave.open(audio, "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
                w.writeframes((np.clip(x, -1, 1) * 32767).astype("int16").tobytes())
        r = requests.post(B + "/evaluacion/conversacion/turno", data={"nombre": clave, "sesion_id": sesion, "pregunta_id": f"img_{palabra}", "fonema": fon,
                          "objetivos": json.dumps([{"palabra": palabra, "fonema": fon, "posicion": "medial"}])}, files={"audio": open(audio, "rb")}, timeout=300).json()
        camara = None
        if video:
            v = requests.post(B + "/predict_video", data={"palabra": sin_tildes(palabra)}, files={"file": open(video, "rb")}, timeout=600).json()
            camara = {"labios": v.get("labios")} if v.get("valid") else None
            if camara and v.get("en_modelo"):
                camara.update({"prob_correcto": v["prob_correcto"], "prob_incorrecto": v["prob_incorrecto"], "clase": v["clase"], "prob": v["prob"]})
        hs = [{**h, "camara": None if h.get("via") == "conversacion" else camara} for h in r.get("hallazgos", [])]
        salida.append({"palabra": palabra, "texto": r.get("transcripcion"), "hallazgos": hs})
        print(f"{palabra}: texto {r.get('transcripcion')!r} | {len(hs)} hallazgos | {time.time() - t0:.0f} s", flush=True)
    json.dump({"generado": time.strftime("%Y-%m-%d %H:%M"), "items": salida}, open(os.path.join(DEMO, "resultado.json"), "w", encoding="utf-8"), ensure_ascii=False)
    print("listo: web/public/demo/resultado.json")


if __name__ == "__main__":
    main()
