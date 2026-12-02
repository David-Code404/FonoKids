"""Calibra la ALERTA POR PUNTAJE con el dataset de Mendeley: ¿mirar el peor sonido de TODA la palabra o solo el sonido que se evalúa? ¿qué umbral?
Se evalúa con validación cruzada por grupos (el umbral se elige con una parte de las grabaciones y se mide en las otras), solo con originales.

Uso:  .venv-fonokids\\Scripts\\python.exe scripts\\calibrar_gop_mendeley.py
"""
import collections
import json
import os
import sys

import numpy as np

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "scripts"))
sys.path.insert(0, os.path.join(RAIZ, "server"))
CACHE = os.path.join(RAIZ, "data", "externo_mendeley_gop.json")
# carpeta del dataset -> sonidos del alfabeto fonético que se evalúan en esa carpeta
SONIDO = {"ch": ["tʃ"], "f": ["f"], "s": ["s"], "l": ["l"], "ll": ["ʝ", "ʎ"], "m": ["m"], "n": ["n"], "~n": ["ɲ"], "b": ["b", "β"], "d": ["d", "ð"], "g": ["ɡ", "g", "ɣ"],
          "k": ["k"], "p": ["p"], "r": ["ɾ"], "rr": ["r"], "j": ["x"], "t": ["t"], "y": ["ʝ"]}


def calcular():
    import entrenar_mendeley as em
    import probar_mendeley as pm
    import audio_pronunciation as ap
    import evaluacion as ev
    import torch
    filas = [f for f in em.listar() if not f["aumentada"]]
    modelo, fe, vocab, dev = ap.load_model("cuda" if torch.cuda.is_available() else "cpu")
    datos = []
    for f in filas:
        meta = pm.parsear(os.path.basename(f["ruta"]))
        if not meta or not meta["objetivo"].isalpha():
            continue
        try:
            r = ap.score_pronunciation(f["ruta"], meta["objetivo"], modelo, fe, vocab, dev)
        except Exception:
            continue
        datos.append({"ruta": f["ruta"], "tipo": f["tipo"], "carpeta": f["sonido"], "grupo": f["grupo"], "palabra": meta["objetivo"],
                      "fonemas": [ev.norm(x) for x in r["fonemas"]], "scores": [None if s is None else float(s) for s in r["scores"]],
                      "dist": float(r["distancia_normalizada"])})
    json.dump(datos, open(CACHE, "w", encoding="utf-8"), ensure_ascii=False)
    return datos


def main():
    datos = json.load(open(CACHE, encoding="utf-8")) if os.path.exists(CACHE) else calcular()
    y = np.array([0 if d["tipo"] == "correcta" else 1 for d in datos])
    g = np.array([d["grupo"] for d in datos])

    def peor_todo(d):
        s = [x for x in d["scores"] if x is not None]
        return min(s) if s else 0.0

    def peor_sonido(d):                      # peor puntaje de los sonidos que se evalúan (si la palabra no los tiene, el peor de toda la palabra)
        objetivos = set(SONIDO.get(d["carpeta"], []))
        s = [x for f, x in zip(d["fonemas"], d["scores"]) if x is not None and f in objetivos]
        return min(s) if s else peor_todo(d)

    def peor_interior(d):                    # sin el primer y el último sonido (el borde de la alineación suele salir flojo por el silencio)
        s = [x for x in d["scores"][1:-1] if x is not None]
        return min(s) if s else peor_todo(d)

    def medio(d):
        s = [x for x in d["scores"] if x is not None]
        return float(np.mean(s)) if s else 0.0

    reglas = {"peor_de_toda_la_palabra": peor_todo, "peor_del_sonido_evaluado": peor_sonido, "peor_sin_los_bordes": peor_interior, "promedio_de_la_palabra": medio}
    print(f"{len(datos)} grabaciones originales ({int((y == 0).sum())} correctas, {int((y == 1).sum())} con error)\n")
    from sklearn.metrics import roc_auc_score
    res = {}
    for nombre, f in reglas.items():
        v = np.array([f(d) for d in datos])
        auc = roc_auc_score(y, -v)
        # umbral elegido en el entrenamiento de cada pliegue y medido en el resto (validación cruzada por grupos)
        from sklearn.model_selection import GroupKFold
        pred = np.zeros(len(y), dtype=int)
        umbrales = []
        for tr, te in GroupKFold(n_splits=5).split(v, y, g):
            mejor, mt = -1, -4.0
            for t in np.arange(-9.0, 0.5, 0.25):
                p = (v[tr] < t).astype(int)
                sens = ((p == 1) & (y[tr] == 1)).sum() / max((y[tr] == 1).sum(), 1)
                esp = ((p == 0) & (y[tr] == 0)).sum() / max((y[tr] == 0).sum(), 1)
                sc = 0.5 * (sens + esp)             # exactitud equilibrada
                if sc > mejor:
                    mejor, mt = sc, t
            umbrales.append(mt)
            pred[te] = (v[te] < mt).astype(int)
        tp = int(((pred == 1) & (y == 1)).sum()); fn = int(((pred == 0) & (y == 1)).sum()); fp = int(((pred == 1) & (y == 0)).sum()); tn = int(((pred == 0) & (y == 0)).sum())
        print(f"{nombre:28} AUC {auc:.2f} | umbrales por pliegue {np.round(umbrales, 2).tolist()} | errores detectados {tp}/{tp + fn} | falsas alarmas {fp}/{fp + tn} | exactitud {(tp + tn) / len(y):.2f}")
        res[nombre] = {"auc": round(float(auc), 3), "umbrales": [float(u) for u in umbrales], "tp": tp, "fn": fn, "fp": fp, "tn": tn}
    json.dump(res, open(os.path.join(RAIZ, "scripts", "_tmp", "calibracion_gop.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
