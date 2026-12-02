"""Entrena y EVALÚA un clasificador de errores de pronunciación con el dataset público de Mendeley (niños preescolares de Lima, Perú; CC BY 4.0;
«Spanish audios classified according to phonetic-phonological speech disorders», DOI 10.17632/z7dznk98t8.1).

Cada audio trae la etiqueta de un terapeuta: logrado (correcto), omisión, sustitución o distorsión. El dataset incluye copias alteradas artificialmente
(«augmented»); para no engañarnos con los resultados, la evaluación es por GRUPOS: todas las copias de una misma grabación original van juntas al entrenamiento
o a la prueba, y se mide SOLO con grabaciones originales. Además se compara con lo que acertaría un modelo que siempre dice la clase más común.

Pasos: embeddings de wav2vec2 (el mismo modelo del proyecto) -> regresión logística -> validación cruzada por grupos -> modelo final guardado.

Uso:  .venv-fonokids\\Scripts\\python.exe scripts\\entrenar_mendeley.py
"""
import collections
import json
import os
import re
import sys
import unicodedata

import numpy as np

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
CARPETA = os.path.join(RAIZ, "data", "externo_mendeley_zip")
CACHE = os.path.join(RAIZ, "data", "externo_mendeley_emb.npz")
SALIDA_MODELO = os.path.join(RAIZ, "models", "errores_mendeley.joblib")
SALIDA_METRICAS = os.path.join(RAIZ, "scripts", "_tmp", "metricas_mendeley.json")


def sin_tildes(t):
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")


def listar():
    filas = []
    for dp, _, fs in os.walk(CARPETA):
        for f in fs:
            if not f.lower().endswith(".wav"):
                continue
            partes = os.path.relpath(os.path.join(dp, f), CARPETA).replace("\\", "/").split("/")
            if len(partes) < 5:
                continue
            tipo = sin_tildes(partes[-2])
            tipo = {"logrado": "correcta", "omision": "omision", "sustitucion": "sustitucion", "distorsion": "distorsion"}.get(tipo)
            if not tipo:
                continue
            aumentada = "_augmented" in f
            grupo = re.sub(r"(_augmented_\d+)+\.wav$", "", f, flags=re.I)
            grupo = re.sub(r"\.wav$", "", grupo, flags=re.I)
            filas.append({"ruta": os.path.join(dp, f), "tipo": tipo, "sonido": partes[-3], "grupo": grupo, "aumentada": aumentada})
    return filas


def embeddings(filas):
    if os.path.exists(CACHE):
        d = np.load(CACHE, allow_pickle=True)
        if list(d["rutas"]) == [f["ruta"] for f in filas]:
            return d["X"]
    import torch
    from audio_pronunciation import extract_embedding, load_model
    dispositivo = "cuda" if torch.cuda.is_available() else "cpu"
    try:
        modelo, fe, vocab = load_model(dispositivo)[:3]
    except Exception as e:
        print("GPU sin memoria o error, se usa la CPU:", e, flush=True)
        dispositivo = "cpu"
        modelo, fe, vocab = load_model(dispositivo)[:3]
    X = []
    for i, f in enumerate(filas):
        X.append(np.asarray(extract_embedding(f["ruta"], modelo, fe, dispositivo)).reshape(-1))
        if i % 50 == 0:
            print(f"  embeddings {i}/{len(filas)}", flush=True)
    X = np.stack(X)
    np.savez(CACHE, X=X, rutas=np.array([f["ruta"] for f in filas]))
    return X


def main():
    filas = listar()
    print(f"{len(filas)} audios; originales: {sum(1 for f in filas if not f['aumentada'])}; clases (originales):",
          dict(collections.Counter(f["tipo"] for f in filas if not f["aumentada"])), flush=True)
    X = embeddings(filas)
    y = np.array([f["tipo"] for f in filas])
    g = np.array([f["grupo"] for f in filas])
    orig = np.array([not f["aumentada"] for f in filas])
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import classification_report, confusion_matrix, f1_score
    from sklearn.model_selection import GroupKFold
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    def modelo():
        return make_pipeline(StandardScaler(), LogisticRegression(C=0.05, max_iter=2000, class_weight="balanced"))

    def validar(binario):
        yy = np.where(y == "correcta", "correcta", "error") if binario else y
        pred = np.full(len(y), "", dtype=object)
        for tr, te in GroupKFold(n_splits=5).split(X, yy, g):
            m = modelo().fit(X[tr], yy[tr])
            pred[te] = m.predict(X[te])
        ev = orig                       # se mide solo con grabaciones originales
        mayoritaria = collections.Counter(yy[ev]).most_common(1)[0]
        acc = float(np.mean(pred[ev] == yy[ev]))
        base = mayoritaria[1] / int(ev.sum())
        clases = sorted(set(yy))
        return {"exactitud": round(acc, 3), "base_clase_mas_comun": round(base, 3), "f1_macro": round(float(f1_score(yy[ev], pred[ev], average="macro")), 3),
                "clases": clases, "matriz": confusion_matrix(yy[ev], pred[ev], labels=clases).tolist(),
                "informe": classification_report(yy[ev], pred[ev], zero_division=0, output_dict=True)}

    res = {"n_audios": len(filas), "n_originales": int(orig.sum()), "binario": validar(True), "cuatro_clases": validar(False)}
    for k in ("binario", "cuatro_clases"):
        r = res[k]
        print(f"\n== {k}: exactitud {r['exactitud']} (si dijera siempre la clase más común: {r['base_clase_mas_comun']}) · F1 macro {r['f1_macro']}", flush=True)
        print("   clases:", r["clases"])
        for fila in r["matriz"]:
            print("   ", fila)
    os.makedirs(os.path.dirname(SALIDA_METRICAS), exist_ok=True)
    json.dump(res, open(SALIDA_METRICAS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    # modelo final (binario correcta/error y cuatro clases) con TODOS los datos
    import joblib
    os.makedirs(os.path.dirname(SALIDA_MODELO), exist_ok=True)
    joblib.dump({"binario": modelo().fit(X, np.where(y == "correcta", "correcta", "error")), "cuatro_clases": modelo().fit(X, y),
                 "metricas": {"binario": res["binario"]["exactitud"], "cuatro_clases": res["cuatro_clases"]["exactitud"]}}, SALIDA_MODELO)
    print("\nmodelo guardado en", SALIDA_MODELO)


if __name__ == "__main__":
    main()
