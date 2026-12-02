"""Prepara la DEMOSTRACIÓN (#/demo) con datos sintéticos: pasa cada audio y video de web/public/demo por el servidor real (el mismo análisis de la conversación) y guarda
el resultado en web/public/demo/resultado.json, para que la demostración abra al instante en vez de tardar minutos cada vez.

Uso (con el servidor encendido):  .venv-fonokids\\Scripts\\python.exe scripts\\generar_demo.py
"""
import json
import os
import time
import unicodedata

import requests

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMO = os.path.join(RAIZ, "web", "public", "demo")
B = "http://localhost:8000"
ITEMS = [("carro", "r", "carro.wav", "v1.webm"), ("flor", "ɾ", "flor.wav", "v2.webm"), ("sopa", "s", "sopa.wav", "v3.webm"),
         ("globo", "l", "globo.wav", "v1.webm"), ("serpiente", "p", "serpiente.wav", "v2.webm"), ("torre", "r", "torre.wav", "v3.webm")]


def sin_tildes(t):
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def main():
    clave = f"demo-{int(time.time())}"
    requests.post(B + "/evaluacion/consentimiento", data={"nombre": clave, "tutor": "Demostración con datos sintéticos", "acepta": "true"})
    sesion = requests.post(B + "/evaluacion/sesion", data={"nombre": clave}).json().get("sesion_id")
    salida = []
    for palabra, fon, audio, video in ITEMS:
        t0 = time.time()
        r = requests.post(B + "/evaluacion/conversacion/turno", data={"nombre": clave, "sesion_id": sesion, "pregunta_id": f"img_{palabra}", "fonema": fon,
                          "objetivos": json.dumps([{"palabra": palabra, "fonema": fon, "posicion": "medial"}])},
                          files={"audio": open(os.path.join(DEMO, audio), "rb")}, timeout=300).json()
        v = requests.post(B + "/predict_video", data={"palabra": sin_tildes(palabra)}, files={"file": open(os.path.join(DEMO, video), "rb")}, timeout=600).json()
        camara = {"labios": v.get("labios")} if v.get("valid") else None
        if camara and v.get("en_modelo"):
            camara.update({"prob_correcto": v["prob_correcto"], "prob_incorrecto": v["prob_incorrecto"], "clase": v["clase"], "prob": v["prob"]})
        hs = [{**h, "camara": None if h.get("via") == "conversacion" else camara} for h in r.get("hallazgos", [])]
        salida.append({"palabra": palabra, "hallazgos": hs})
        print(f"{palabra}: {len(hs)} hallazgos en {time.time() - t0:.0f} s", flush=True)
    json.dump({"generado": time.strftime("%Y-%m-%d %H:%M"), "items": salida}, open(os.path.join(DEMO, "resultado.json"), "w", encoding="utf-8"), ensure_ascii=False)
    print("listo: web/public/demo/resultado.json")


if __name__ == "__main__":
    main()
