"""Entrena el juez final de la palabra: une la opinión de los embeddings de wav2vec2 con los puntajes por fonema (GOP) y la distancia del
reconocimiento libre. Usa probabilidades 'fuera de muestra' de los embeddings para no sobreestimar. Guarda models/combinado.joblib.
Uso: .venv-fonokids\Scripts\python.exe -X utf8 scripts\entrenar_combinado.py"""
import json, os, sys
import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "scripts"))
import entrenar_mendeley as em

filas = em.listar(); X = np.load(em.CACHE, allow_pickle=True)["X"]
y = np.array([0 if f["tipo"] == "correcta" else 1 for f in filas]); g = np.array([f["grupo"] for f in filas])
oof = np.zeros(len(y))
for tr, te in GroupKFold(n_splits=5).split(X, y, g):
    oof[te] = make_pipeline(StandardScaler(), LogisticRegression(C=0.05, max_iter=3000, class_weight="balanced")).fit(X[tr], y[tr]).predict_proba(X[te])[:, 1]
res = {r["n"][:-4]: r for r in json.load(open(os.path.join(RAIZ, "scripts", "_tmp", "resultado_mendeley_esperado.json"), encoding="utf-8"))}
R, ys = [], []
for i, f in enumerate(filas):
    r = res.get(os.path.basename(f["ruta"])[:-4])
    if f["aumentada"] or not r:
        continue
    h = [h for h in r["hall"] if h.get("diag")]
    sc = [s for s in (h[0]["diag"]["scores"] if h else []) if s is not None]
    if not sc:
        continue
    d = h[0]["diag"].get("distancia")
    R.append([min(sc), float(np.mean(sc)), sum(s < -4 for s in sc) / len(sc), 1.0 if d is None else d, oof[i]]); ys.append(y[i])
R, ys = np.array(R), np.array(ys)
m = make_pipeline(StandardScaler(), LogisticRegression(C=0.5, class_weight="balanced", max_iter=2000)).fit(R, ys)
joblib.dump({"modelo": m, "columnas": ["gop_min", "gop_media", "frac_gop_bajo", "distancia", "prob_embeddings"], "n": len(ys)}, os.path.join(RAIZ, "models", "combinado.joblib"))
print("entrenado con", len(ys), "audios;", int(ys.sum()), "con error")
